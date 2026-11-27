// Audit 2026-11-03: the real core.js / v6.js / settings.js in a vm with a stub DOM (no network, no browser).
//   WEB-07: the page token comes from the fragment, is kept for the tab and taken out of the address.
//   FW-01:  the v6 Dashboard renders a Base snapshot (needs / money / duty / map / radio null) without an error.
//   FW-09:  with the weather addon off the Map link is hidden and the Dashboard says the addon is off.
//   WEB-08: a number field never writes a non-number value into its markup.
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');

const WEB = process.env.TL_WEB_ROOT || path.join(__dirname, '../../companion/web');   // TL_WEB_ROOT: check an older copy
const read = f => fs.readFileSync(path.join(WEB, f), 'utf8');

function el(sel) {
  const classes = new Set();
  return {sel, innerHTML: '', textContent: '', value: '', style: {}, dataset: {}, title: '', isConnected: true,
    scrollHeight: 0, clientHeight: 0, lastChild: {textContent: ''},
    classList: {add: c => classes.add(c), remove: c => classes.delete(c), contains: c => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); }},
    setAttribute(k, v) { this['@' + k] = String(v); }, getAttribute(k) { return this['@' + k] ?? null; },
    querySelector: s => el(s), querySelectorAll: () => [], addEventListener() {}, appendChild() {}, focus() {}};
}

function page({hash = '', search = '', store = {}, nav = ['shift', 'wallet', 'driver', 'truck', 'map', 'calendar', 'fleet', 'addons', 'settings']} = {}) {
  const els = {}, replaced = [];
  const anchors = nav.map(p => Object.assign(el('#nav a'), {dataset: {p}}));
  const document = {
    querySelector: s => els[s] || (els[s] = el(s)),
    querySelectorAll: s => s === '#nav a' ? anchors : [],
    getElementById: id => els['#' + id] || (els['#' + id] = el('#' + id)),
    addEventListener() {}, body: el('body'), documentElement: el('html'),
    createElement: t => el(t), createElementNS: (n, t) => el(t)};
  const location = {hash, search, pathname: '/v6/', protocol: 'http:'};
  const history = {state: null, replaceState(st, title, url) {
    replaced.push(url); const u = new URL(url, 'http://127.0.0.1:37661');
    location.search = u.search; location.hash = u.hash; }};
  const sessionStorage = {getItem: k => store[k] ?? null, setItem: (k, v) => { store[k] = String(v); }};
  const ctx = {console, URLSearchParams, URL, Math, JSON, Number, String, Set, Object, Date, Promise, Array,
    location, history, sessionStorage, localStorage: {getItem: () => null, setItem() {}}, document,
    fetch: async () => ({ok: false, json: async () => ({})}), setTimeout: () => 0, clearTimeout() {},
    requestAnimationFrame() {}, addEventListener() {}, getComputedStyle: () => ({paddingTop: '0', paddingBottom: '0'})};
  ctx.window = ctx; ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(read('common/core.js') + '\n;globalThis.TL = TL;', ctx);
  return {ctx, els, anchors, store, replaced, location};
}

test('WEB-07: the token is read from the fragment, kept for the tab and taken out of the address', () => {
  const p = page({hash: '#k=s3cr%3At'});
  assert.equal(p.ctx.TL.token, 's3cr:t');
  assert.equal(p.store.tl_k, 's3cr:t');
  assert.deepEqual(p.replaced, ['/v6/']);
  assert.ok(!p.location.hash.includes('k='));
  const again = page({search: '?k=old&dev=1', hash: '#map'});        // the Dev Tools window: ?k= still works
  assert.equal(again.ctx.TL.token, 'old');
  assert.deepEqual(again.replaced, ['/v6/?dev=1#map']);
  const reload = page({store: p.store});                             // a reload of that tab: no token in the address
  assert.equal(reload.ctx.TL.token, 's3cr:t');
  assert.deepEqual(reload.replaced, []);
  assert.equal(page({store: p.store, hash: '#k=new&ingame=1'}).ctx.TL.token, 'new');   // a new run's window wins
});

// a Base snapshot as ui_state.build sends it (fw_state.py, FW_BASE=1, compiled Base: money None too)
function baseSnap(extra = {}) {
  return Object.assign({at: 1, lang: 'en', skin: 'v6', version: '0.75', units: 'us', edition: 'base',
    game: {connected: false, mp: null, paused: false, time: null, clock: '--:--', weekday: null, date: null, city: null, state: null},
    verdict: {level: 'idle', text: 'Waiting for ATS', detail: '', more: 0}, hours: {known: false}, cond: null,
    job: {on: false, truck: '', worst: null, fuel: '–', wear: []}, cb: [], feed: [], level: 'real',
    set: {v: {}, levels: {}, panels: {}, flv: {}, flast: {}, glv: null, status: {}, open: []}, schema_rev: 'en|False',
    messages: [], map: null, alert: null, overlay: null, update: null, mods_old: null, promo: null, promo_bar: null,
    radio: null, needs: null, money: null, duty: null, addons: {list: [], catalog: [], combos: []}}, extra);
}

function v6(snap) {
  const p = page({search: '?k=T'});
  let render = null;
  p.ctx.TL.start = f => { render = f; };
  vm.runInContext(read('v6/v6.js'), p.ctx);
  render(snap);                          // throws on a TypeError (core.js' poll would only log it)
  return p;
}

test('FW-01: the Base Dashboard renders with needs, money, duty, map and radio null', () => {
  const p = v6(baseSnap());
  assert.match(p.els['#t_wallet'].innerHTML, /On the road/);
  assert.match(p.els['#t_cb'].innerHTML, /More on the road/);
  assert.equal(p.els['#needs'].innerHTML, '');
});

test('FW-01: the Base Dashboard also renders with every free addon on', () => {
  const p = v6(baseSnap({radio: {on: true, now: null},
    map: {source: 'live', mode: 'live', live: null, opts: {}, control: {}, radar: {}, states: []}}));
  assert.match(p.els['#t_wallet'].innerHTML, /Radio/);
});

test('FW-09: weather off - no Map link, the Dashboard says the addon is off; radio off - no radio row', () => {
  const p = v6(baseSnap());
  const map = p.anchors.find(a => a.dataset.p === 'map');
  assert.equal(map.style.display, 'none');
  assert.match(p.els['#t_wallet'].innerHTML, /addon is off/);
  assert.doesNotMatch(p.els['#t_wallet'].innerHTML, /Radio/);
  const on = v6(baseSnap({map: {source: 'live', opts: {}, control: {}, radar: {}}}));
  assert.equal(on.anchors.find(a => a.dataset.p === 'map').style.display, '');
});

test('WEB-08: a number field writes only a number into its value attribute', () => {
  const p = page({search: '?k=T'});
  vm.runInContext(read('common/settings.js') + '\n;globalThis.TLSet = TLSet;', p.ctx);
  const hostile = '"><img src=x onerror=alert(1)>';
  const f = {id: 'card'};
  const html = p.ctx.TLSet._fieldHtml(f, {key: 's.x', kind: 'int', label: 'X', lo: 0, hi: 10, step: 1, unit: '%', choices: []}, hostile)
    + p.ctx.TLSet._fieldHtml(f, {key: 's.y', kind: 'num', label: 'Y', lo: null, hi: null, step: 0.5, unit: '', choices: []}, hostile);
  assert.ok(html.includes('type="range"'), html);                    // the slider and the number box both drawn
  assert.ok(!html.includes('<img'), html);
  const ok = p.ctx.TLSet._fieldHtml(f, {key: 's.x', kind: 'int', label: 'X', lo: 0, hi: 10, step: 1, unit: '%', choices: []}, 5);
  assert.ok(ok.includes('value="5"'), ok);
});
