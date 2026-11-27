// Regression checks for the real map renderer, using a minimal DOM (no network).
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const context = vm.createContext({console, Date, Math, Promise, setTimeout, clearTimeout,
  document: {createElement: () => ({style: {}, children: []})}});
vm.runInContext(fs.readFileSync(path.join(__dirname, '../../companion/web/common/map.js'), 'utf8'), context);
const MapClass = vm.runInContext('TLMap.Map', context);

test('saved viewport restores zoom and prevents telemetry from replacing the chosen position', async () => {
  const map = Object.assign(Object.create(MapClass.prototype), {
    o: {radar: 'rainviewer', route: false, alerts: false}, frames: [],
    draw() {}, center() { throw new Error('Restored viewport must not auto-centre'); }});
  map.restoreView({lat: 44, lon: -85, zoom: 7});
  await map.update({truck: {ll: [39, -96]}});
  assert.equal(map.lat, 44); assert.equal(map.lon, -85); assert.equal(map.z, 7);
});

test('view changes are persisted once and corrupted saved positions are ignored', () => {
  const saved = [];
  const map = Object.assign(Object.create(MapClass.prototype), {
    lat: 39, lon: 264, z: 6, o: {onView: view => saved.push(JSON.parse(JSON.stringify(view)))}});
  map.saveView(); map.saveView();
  assert.deepEqual(saved, [{lat: 39, lon: -96, zoom: 6}]);
  for (const view of [null, {}, {lat: 90, lon: 0, zoom: 5}, {lat: 40, lon: -96, zoom: 11},
                      {lat: 40, lon: NaN, zoom: 5}]) map.restoreView(view);
  assert.equal(map.lat, 39); assert.equal(map.lon, 264); assert.equal(map.z, 6);
});

test('wheel zoom preserves the geographic point under the mouse, including scaled layouts', () => {
  for (const scale of [1, .65, 1.5]) {
    const map = {lat: 39, lon: -96, z: 5, saveView() {}, draw() {},
      el: {clientWidth: 800, clientHeight: 600,
        getBoundingClientRect: () => ({left: 70, top: 40, width: 800*scale, height: 600*scale})}};
    const target = [42, -88];
    const before = MapClass.prototype.pt.call(map, ...target);
    const mx = 70+before[0]*scale, my = 40+before[1]*scale;
    for (const direction of [1, 1, -1, -1]) {
      MapClass.prototype.zoom.call(map, direction, mx, my);
      const after = MapClass.prototype.pt.call(map, ...target);
      assert.ok(Math.abs(after[0]-before[0]) < 1e-8);
      assert.ok(Math.abs(after[1]-before[1]) < 1e-8);
    }
    assert.equal(map.follow, false);
    assert.ok(Math.abs(map.lat-39) < 1e-8);
    assert.ok(Math.abs(map.lon+96) < 1e-8);
  }
});

test('button zoom retains the map centre and bounds do not shift or redraw', () => {
  let paints = 0;
  const map = {lat: 39, lon: -96, z: 5, saveView() {}, draw: () => paints++};
  MapClass.prototype.zoom.call(map, 1);
  assert.equal(map.z, 6); assert.equal(map.lat, 39); assert.equal(map.lon, -96);
  map.z = 10;
  MapClass.prototype.zoom.call(map, 1, 300, 300);
  map.z = 3;
  MapClass.prototype.zoom.call(map, -1, 300, 300);
  assert.equal(paints, 1); assert.equal(map.lat, 39); assert.equal(map.lon, -96);
});

test('radar mounts only in LIVE and removes an existing map when LIVE ends', () => {
  let opened = 0;
  const page = vm.createContext({URLSearchParams, location: {search: ''}, window: {addEventListener() {}},
    TLMap: {Map: class { constructor() { opened++; } update() {} }}});
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../../companion/web/common/core.js'), 'utf8'), page);
  const tl = vm.runInContext('TL', page), el = {};
  for (const source of ['app', 'off', undefined]) {
    assert.equal(tl.mapMount(el, {map: {source}}), null);
    assert.equal(opened, 0);
    assert.match(el.innerHTML, /only with LIVE/);
  }
  assert.ok(tl.mapMount(el, {map: {source: 'live'}}));
  assert.equal(opened, 1);
  assert.equal(tl.mapMount(el, {map: {source: 'app'}}), null);
  assert.equal(el._map, null);
});

test('unchanged observations do not redraw and history is never selected', async () => {
  let paints = 0;
  const map = {o: {radar: 'rainviewer', alerts: false, route: false}, frames: [], frame: 0, draw: () => paints++};
  const state = {radar: {frame: {time: 123, host: 'https://tilecache.rainviewer.com', path: '/v2/radar/abc'}}};
  await MapClass.prototype.update.call(map, state);
  await MapClass.prototype.update.call(map, state);
  assert.equal(paints, 1);
  assert.equal(map.frames.length, 1);
  assert.equal(map.frames[0].time, 123);
});

test('a new published frame changes the map once', async () => {
  let paints = 0;
  const map = {o: {radar: 'rainviewer', alerts: false, route: false}, frames: [], frame: 0, draw: () => paints++};
  for (const time of [123, 123, 456, 456]) {
    await MapClass.prototype.update.call(map, {radar: {frame: {time, host: 'https://tilecache.rainviewer.com', path: `/v2/radar/${time}`}}});
  }
  assert.equal(paints, 2);
  assert.equal(map.frames.length, 1);
});

test('a rebuilt frame with the same time but a new path is new information', async () => {
  let paints = 0;
  const map = {o: {radar: 'rainviewer', alerts: false, route: false}, frames: [], frame: 0, draw: () => paints++};
  for (const path of ['/v2/radar/first', '/v2/radar/rebuilt']) {
    await MapClass.prototype.update.call(map, {radar: {frame: {time: 123, host: 'https://tilecache.rainviewer.com', path}}});
  }
  assert.equal(paints, 2);
});

test('night dims the base and clouds, preserving radar opacity', () => {
  const map = {o: {base: 'light', night: true, clouds: false, radar: 'iem'}, el: {clientWidth: 500},
    baseL: {style: {}}, cloudL: {style: {}}, radarL: {style: {opacity: .7}},
    tiles: () => {}, drawRadar: () => {}, drawBar: () => {},
    attr: {}, svg: {}, pins: {}, points: {}, alerts: []};
  MapClass.prototype.draw.call(map);
  assert.match(map.baseL.style.filter, /brightness\(\.55\)/);
  assert.equal(map.cloudL.style.opacity, '.4');
  assert.equal(map.radarL.style.opacity, .7);
  map.o.night = false;
  MapClass.prototype.draw.call(map);
  assert.equal(map.baseL.style.filter, '');
});

test('GOES clouds request the NASA-advertised Level6 grid, including overzoom', () => {
  const map = {cloudTimes: {'GOES-East': '2026-10-15T08:20:00Z', 'GOES-West': '2026-10-15T08:10:00Z'}};
  const url = MapClass.prototype.cloudURL.call(map);
  assert.match(url(4, 3, 6), /GOES-East.*08:20:00Z\/GoogleMapsCompatible_Level6\/4\/6\/3.png$/);
  assert.match(url(4, 2, 6), /GOES-West.*08:10:00Z\/GoogleMapsCompatible_Level6/);
  const calls = [];
  Object.assign(map, {o: {base: 'light', clouds: true, radar: 'iem'}, el: {clientWidth: 500},
    baseL: {style: {}}, cloudL: {style: {}}, tiles: (...args) => calls.push(args), cloudURL: () => url,
    drawRadar() {}, drawBar() {}, attr: {}, svg: {}, pins: {}, points: {}, alerts: []});
  MapClass.prototype.draw.call(map);
  assert.equal(calls[1][4], 6);
});

test('satellite base uses static NASA imagery with its own maximum zoom and attribution', () => {
  const calls = [];
  const map = {o: {base: 'satellite', clouds: false, radar: 'iem'}, el: {clientWidth: 500},
    baseL: {style: {}}, cloudL: {style: {}}, tiles: (...args) => calls.push(args),
    drawRadar() {}, drawBar() {}, attr: {}, svg: {}, pins: {}, points: {}, alerts: []};
  MapClass.prototype.draw.call(map);
  assert.match(calls[0][1], /BlueMarble_NextGeneration.*Level8/);
  assert.equal(calls[0][4], 8);
  assert.match(map.attr.textContent, /NASA Blue Marble.*static/);
  assert.equal(map.cloudL.style.opacity, '.55');
});

test('satellite reference labels and boundaries remain unfiltered and clear on street maps', () => {
  const calls = [];
  const map = {o: {base: 'satellite', clouds: false, radar: 'iem', night: true}, el: {clientWidth: 500},
    baseL: {style: {}}, cloudL: {style: {}}, featuresL: {style: {}}, labelsL: {style: {}},
    tiles: (...args) => calls.push(args), drawRadar() {}, drawBar() {},
    attr: {}, svg: {}, pins: {}, points: {}, alerts: []};
  MapClass.prototype.draw.call(map);
  assert.match(calls[1][1], /Reference_Features.*Level9/);
  assert.equal(calls[1][0], map.featuresL);
  assert.match(calls[2][1], /Reference_Labels.*Level9/);
  assert.equal(calls[2][0], map.labelsL);
  assert.equal(map.labelsL.style.filter, undefined);
  assert.match(map.attr.textContent, /Reference: NASA GIBS \/ Esri/);
  map.o.base = 'light'; calls.length = 0;
  MapClass.prototype.draw.call(map);
  assert.equal(map.featuresL.innerHTML, '');
  assert.equal(map.labelsL.innerHTML, '');
  assert.equal(calls.length, 1);
});

function stagingMap(valid) {
  let replaced = false;
  const map = {o: {opacity: .7, lang: 'en'}, frame: 0, lat: 39, lon: -96, z: 5,
    el: {clientWidth: 500, clientHeight: 500}, _radarKey: 'old',
    frames: [{url: 'new', time: Math.floor(Date.now()/1000), label: 'latest', maxZ: 7}],
    info: {textContent: 'old observation'}, radarL: {replaceWith: () => replaced = true},
    tiles: stage => stage.children.push({complete: true, naturalWidth: valid ? 256 : 0})};
  return {map, replaced: () => replaced};
}

test('water names respect zoom, viewport and nearby-label suppression', () => {
  const map = {o: {base: 'satellite', clouds: false, radar: 'iem'}, z: 6,
    el: {clientWidth: 500, clientHeight: 500}, baseL: {style: {}}, cloudL: {style: {}},
    tiles() {}, drawRadar() {}, drawBar() {}, attr: {}, svg: {}, pins: {}, points: {}, alerts: [],
    pt: (lat, lon) => [lat, lon], waterNames: [
      {name: 'Michigan Lake', ll: [100, 100], zoom: 5},
      {name: 'Nearby River', ll: [110, 110], zoom: 6},
      {name: 'Mississippi River', ll: [300, 300], zoom: 6},
      {name: 'Later River', ll: [400, 100], zoom: 7},
      {name: 'Offscreen Lake', ll: [900, 900], zoom: 5}]};
  MapClass.prototype.draw.call(map);
  assert.match(map.svg.innerHTML, /Michigan Lake/);
  assert.match(map.svg.innerHTML, /Mississippi River/);
  assert.doesNotMatch(map.svg.innerHTML, /Nearby|Later|Offscreen/);
});

test('failed replacement tiles retain the old image and its timestamp', async () => {
  const s = stagingMap(false);
  MapClass.prototype.drawRadar.call(s.map);
  await new Promise(setImmediate);
  assert.equal(s.replaced(), false);
  assert.equal(s.map._radarKey, 'old');
  assert.equal(s.map.info.textContent, 'old observation');
});

test('complete replacement tiles are swapped together', async () => {
  const s = stagingMap(true);
  MapClass.prototype.drawRadar.call(s.map);
  await new Promise(setImmediate);
  assert.equal(s.replaced(), true);
  assert.match(s.map.info.textContent, /latest observation/);
  assert.notEqual(s.map._radarKey, 'old');
});

test('satellite JSON keys reuse tiles safely and follow pan and zoom immediately', () => {
  const layer = {children: [], appendChild(img) { this.children.push(img); },
    querySelector() { throw new Error('Keys must not be interpolated into selectors'); }};
  const map = {el: {clientWidth: 500, clientHeight: 500}, lat: 39, lon: -96, z: 5};
  const key = 'c'+JSON.stringify({'GOES-East': '2026-10-15T07:30:00Z'});
  const originalCreate = context.document.createElement;
  context.document.createElement = () => ({dataset: {}, style: {}, remove() {
    layer.children.splice(layer.children.indexOf(this), 1);
  }});
  try {
    const paint = () => MapClass.prototype.tiles.call(map, layer, '/{z}/{x}/{y}.png', '', key, 7);
    paint();
    const image = layer.children[0], left = image.style.left;
    map.lon += .1; paint();
    assert.ok(layer.children.includes(image));
    assert.notEqual(image.style.left, left);
    map.z = 8; paint();
    assert.ok(layer.children.every(img => img.style.width === '512px'));
    assert.ok(layer.children.every(img => img.dataset.id.startsWith(key+'/7/')));
  } finally { context.document.createElement = originalCreate; }
});

test('displayed radar follows navigation while the next observation is loading', async () => {
  const s = stagingMap(true), calls = [];
  s.map._radarFrame = {url: 'old-url', maxZ: 7, tileSize: 512};
  s.map.tiles = (layer, url, sub, key, zoom) => {
    calls.push({layer, url, key, zoom});
    if (layer !== s.map.radarL) layer.children.push({complete: true, naturalWidth: 256});
  };
  MapClass.prototype.drawRadar.call(s.map);
  assert.equal(calls[0].layer, s.map.radarL);
  assert.equal(calls[0].url, 'old-url');
  assert.equal(calls[0].zoom, 4);
  await new Promise(setImmediate);
  assert.equal(s.replaced(), true);
  assert.equal(s.map._radarFrame, s.map.frames[0]);
});
