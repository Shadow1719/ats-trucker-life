// 0.59: a small map without libraries - free tiles, the live radar on top, the truck, the job and NWS alerts.
// Everything shown is REAL weather now (labelled so): the game's weather follows only once the probe can set it.
const TLMap = (() => {
  const BASES = {
    satellite: {url: "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_NextGeneration/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg",
      sub: "", attr: "Earth imagery: NASA Blue Marble / GIBS (static)", maxZ: 8},
    // 2026-11-06 (the maintainer: "change the map"; OSM's tile servers are not for an app with many users): our own tiles,
    // drawn by the app from OpenFreeMap's vector tiles (ofm_tiles.py, through /api/tile) - the dark one is its own style
    dark: {url: "https://tiles.openfreemap.org/tl/dark/{z}/{x}/{y}.png", sub: "", attr: "OpenFreeMap © OpenMapTiles Data from OpenStreetMap"},
    light: {url: "https://tiles.openfreemap.org/tl/light/{z}/{x}/{y}.png", sub: "", attr: "OpenFreeMap © OpenMapTiles Data from OpenStreetMap"},
    osm: {url: "https://tiles.openfreemap.org/tl/light/{z}/{x}/{y}.png", sub: "", attr: "OpenFreeMap © OpenMapTiles Data from OpenStreetMap"},
  };
  // NEXRAD composite reflectivity (NOAA data, Iowa Environmental Mesonet tiles): the last 50 minutes in 5-minute frames
  const IEM = "https://mesonet.agron.iastate.edu/cache/tile.py/1.0.0/nexrad-n0q-900913/{z}/{x}/{y}.png";
  const T = 256;
  const REFERENCE = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/{layer}/default/GoogleMapsCompatible_Level9/{z}/{y}/{x}.png";
  // 2026-11-03 (the maintainer, the MSN Weather look: "it lets details through"): the terrain's shaded relief under the
  // temperature colours (NASA GIBS, ASTER GDEM - public)
  const RELIEF = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/ASTER_GDEM_Greyscale_Shaded_Relief/default/GoogleMapsCompatible_Level12/{z}/{y}/{x}.jpg";
  // NWS alert colours by kind (close to the NWS map): thunderstorm, tornado, winter, flood, wind / fire, the rest
  function alertColor(ev = "", sev = "") {
    const e = ev.toLowerCase();
    if (e.includes("tornado")) return "#e000e0";
    if (e.includes("thunderstorm")) return "#ff8c00";
    if (e.includes("blizzard") || e.includes("winter") || e.includes("snow") || e.includes("ice") || e.includes("freez")) return "#4aa3ff";
    if (e.includes("flood")) return "#00c060";
    if (e.includes("wind") || e.includes("fire") || e.includes("red flag")) return "#ffd23f";
    return sev === "Extreme" ? "#ff3b30" : sev === "Severe" ? "#ff6b57" : "#b0b8c8";
  }
  // 2026-11-06 (the maintainer: "a manual day / night switch + auto"): automatic (the game's sun, the dark map fading in) ->
  // day -> night -> automatic
  const DAYNIGHT = {auto: ["◐", "Day / night: automatic, with the game's sun (click: day)", "Zi / noapte: automat, după soarele din joc (clic: zi)"],
    day: ["☀", "Day map (click: night)", "Harta de zi (clic: noapte)"],
    night: ["☾", "Night map (click: automatic)", "Harta de noapte (clic: automat)"]};
  const DAYNIGHT_NEXT = {auto: "day", day: "night", night: "auto"};
  const LAYERS = [["precip", "💧", "Precipitation", "Precipitații"], ["clouds", "☁", "Clouds", "Nori"],
    ["alerts", "⚠", "Storm & weather alerts", "Furtuni și alerte"], ["route", "⟿", "Route", "Traseu"],
    // 2026-11-06 (the maintainer: "I took the tick off and the roads I drove are still drawn" - he had switched off the Route;
    // the green line's own switch was in a card Base hides): its own button
    ["trail", "〰", "The roads I drove (green line)", "Drumurile parcurse (linia verde)"],
    ["wind", "🌬", "Real wind (NOAA GFS) - not felt in the game yet, still in testing",
     "Vântul real (NOAA GFS) - încă nu se simte în joc, e în teste"],
    ["temp", "🌡", "Temperature (NOAA GFS)", "Temperatură (NOAA GFS)"]];
  // 0.74.26: the temperature colours (deg C stops; the weather sites' look: violet cold, green mild, orange / red hot)
  const TSTOPS = [[-40, [150, 90, 210]], [-28, [118, 104, 230]], [-18, [96, 140, 240]], [-8, [110, 190, 235]],
    [0, [120, 220, 210]], [6, [80, 190, 140]], [12, [60, 165, 95]], [18, [150, 200, 70]], [24, [240, 205, 50]],
    [30, [245, 145, 40]], [37, [225, 70, 50]], [45, [150, 25, 70]]];
  function tcolor(c) {
    if (c <= TSTOPS[0][0]) return TSTOPS[0][1];
    for (let i = 1; i < TSTOPS.length; i++) {
      const [b, cb] = TSTOPS[i];
      if (c <= b) { const [a, ca] = TSTOPS[i - 1], f = (c - a) / (b - a); return [0, 1, 2].map(k => ca[k] + (cb[k] - ca[k]) * f); }
    }
    return TSTOPS[TSTOPS.length - 1][1];
  }
  // the wind / temperature grids (wind_grid.py web()): u / v m/s, t deg C at [iy * nx + ix], lat ascending; the fine
  // North America one first, then the whole world (wrap = round the globe across 180 deg)
  function gsample(g, lat, lon) {
    if (lat < g.lat0 || lat > g.lat1) return null;
    const step = (g.lon1 - g.lon0) / (g.nx - 1);
    let x0, x1, dx;
    if (g.wrap) { const fx = (((lon - g.lon0) % 360) + 360) % 360 / step; x0 = Math.floor(fx) % g.nx; x1 = (x0 + 1) % g.nx; dx = fx - Math.floor(fx); }
    else { if (lon < g.lon0 || lon > g.lon1) return null; const fx = (lon - g.lon0) / step; x0 = Math.min(Math.floor(fx), g.nx - 2); x1 = x0 + 1; dx = fx - x0; }
    const fy = (lat - g.lat0) / (g.lat1 - g.lat0) * (g.ny - 1), y0 = Math.min(Math.floor(fy), g.ny - 2), dy = fy - y0;
    const r0 = y0 * g.nx, r1 = r0 + g.nx;
    const bil = a => a[r0 + x0] * (1 - dx) * (1 - dy) + a[r0 + x1] * dx * (1 - dy) + a[r1 + x0] * (1 - dx) * dy + a[r1 + x1] * dx * dy;
    return [bil(g.u), bil(g.v), bil(g.t)];
  }
  // the temperature picture's fast path (a zoom redraws thousands of points): where a column / a row falls in a grid
  // (worked out once per column and once per row, not per point) and the colours as a table every 0.25 deg
  function gcol(g, lon) {
    lon = ((lon + 180) % 360 + 360) % 360 - 180;
    const step = (g.lon1 - g.lon0) / (g.nx - 1);
    if (g.wrap) { const fx = (((lon - g.lon0) % 360) + 360) % 360 / step, x0 = Math.floor(fx) % g.nx; return [x0, (x0 + 1) % g.nx, fx - Math.floor(fx)]; }
    if (lon < g.lon0 || lon > g.lon1) return null;
    const fx = (lon - g.lon0) / step, x0 = Math.min(Math.floor(fx), g.nx - 2);
    return [x0, x0 + 1, fx - x0];
  }
  function grow(g, lat) {
    if (lat < g.lat0 || lat > g.lat1) return null;
    const fy = (lat - g.lat0) / (g.lat1 - g.lat0) * (g.ny - 1), y0 = Math.min(Math.floor(fy), g.ny - 2);
    return [y0 * g.nx, (y0 + 1) * g.nx, fy - y0];
  }
  const TLUT = (() => { const n = 381, a = new Uint8ClampedArray(n * 3);       // -45 .. +50 deg C
    for (let i = 0; i < n; i++) { const rgb = tcolor(-45 + i / 4); a[i * 3] = rgb[0]; a[i * 3 + 1] = rgb[1]; a[i * 3 + 2] = rgb[2]; }
    return a; })();
  function wsample(w, lat, lon) {
    if (!w || !w.grids) return null;
    lon = ((lon + 180) % 360 + 360) % 360 - 180;
    for (const g of w.grids) { const s = gsample(g, lat, lon); if (s) return s; }
    return null;
  }
  // text from outside (a map mod's city name, an NWS headline) goes into innerHTML only through this
  const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  const lon2x = (lon, z) => (lon + 180) / 360 * T * 2 ** z;
  const lat2y = (lat, z) => { const r = lat * Math.PI / 180; return (1 - Math.log(Math.tan(r) + 1 / Math.cos(r)) / Math.PI) / 2 * T * 2 ** z; };
  const x2lon = (x, z) => x / (T * 2 ** z) * 360 - 180;
  const y2lat = (y, z) => { const n = Math.PI - 2 * Math.PI * y / (T * 2 ** z); return 180 / Math.PI * Math.atan(0.5 * (Math.exp(n) - Math.exp(-n))); };

  // 0.74.26 (the maintainer: "save the cache locally"): the providers' tiles through the app (tile_cache.py) - fetched once
  // and kept on this PC, fetched again only when the data behind them is new
  const VIA = /^https:\/\/(mesonet\.agron\.iastate\.edu|tile\.openstreetmap\.org|tiles\.openfreemap\.org|gibs\.earthdata\.nasa\.gov|view\.eumetsat\.int|([a-z0-9-]+\.)*rainviewer\.com)\//;   // host anchored: never evilrainviewer.com
  // WEB-07: the page token is core.js' (TL.token: from the fragment or ?k=); ?k= alone where core.js is not loaded
  const token = () => (typeof TL !== "undefined" && TL.token) || new URLSearchParams(location.search).get("k") || "";
  const via = url => location.protocol === "http:" && VIA.test(url)
    ? `/api/tile?k=${encodeURIComponent(token())}&u=${encodeURIComponent(url)}` : url;

  class Map {
    constructor(el, opts = {}) {
      this.el = el; this.o = Object.assign({base: "dark", radar: "iem", anim: true, opacity: 0.7, route: true, alerts: true,
        clouds: true, precip: true, onToggle: null}, opts);
      el.classList.add("tlmap"); el.innerHTML = "";
      this.baseL = this.layer();
      // 2026-11-05: the dark map fading in over the light one with the game's dusk (o.dusk 0..1, live_ui.map_state)
      this.duskL = this.layer();
      this.cloudL = this.layer(); this.cloudL.classList.add("tlm-clouds");
      this.radarL = this.layer(); this.radarL.style.opacity = this.o.opacity;
      // 0.74.26: the temperature colours and the wind's moving lines (NOAA GFS through the app)
      this.tempL = document.createElement("canvas"); this.tempL.className = "tlm-canvas tlm-temp";
      el.insertBefore(this.tempL, this.cloudL);           // under the clouds and the rain: the radar shows over the colours
      this.reliefL = this.layer(); el.insertBefore(this.reliefL, this.tempL);   // the terrain under the colours
      this.windL = document.createElement("canvas"); this.windL.className = "tlm-canvas"; el.appendChild(this.windL);
      this.tip = document.createElement("div"); this.tip.className = "tlm-tip";
      this.wgrid = null; this.parts = []; this._windOn = false;
      this.svg = document.createElementNS("http://www.w3.org/2000/svg", "svg"); this.svg.setAttribute("class", "tlm-svg"); el.appendChild(this.svg);
      // Reference names/boundaries sit ABOVE weather, so clouds cannot wash them out.
      this.featuresL = this.layer(); this.roadsL = this.layer(); this.labelsL = this.layer();
      this.pins = this.layer();
      this.info = document.createElement("div"); this.info.className = "tlm-info"; el.appendChild(this.info);
      this.attr = document.createElement("div"); this.attr.className = "tlm-attr"; el.appendChild(this.attr);
      this.bar = document.createElement("div"); this.bar.className = "tlm-bar"; el.appendChild(this.bar);
      this.bar.addEventListener("mousedown", e => e.stopPropagation());
      this.legend = document.createElement("div"); this.legend.className = "tlm-legend"; el.appendChild(this.legend);
      // the credits wrap to two lines on a narrow window: the legend always sits just above them (the maintainer: they overlapped)
      const lift = () => { this.legend.style.bottom = (this.attr.offsetHeight + 8) + "px"; };
      if (window.ResizeObserver) new ResizeObserver(lift).observe(this.attr);
      el.appendChild(this.tip);
      this.lat = 39.5; this.lon = -105; this.z = 5; this.frames = []; this.frame = 0;
      this.restoreView(this.o.view);
      this.points = {}; this.route = null; this.alerts = []; this.cloudTimes = {};
      this.waterNames = [];
      fetch("../common/water_names.json").then(r => r.ok ? r.json() : []).then(rows => {
        this.waterNames = rows; if (this.el.isConnected) this.draw();
      }).catch(() => {});
      this.bind(); this.loadRadar();
      // Live only. RainViewer metadata is polled once/minute by the app, not every page.
      this.timer = setInterval(() => { if (!this.el.isConnected || !this.info.isConnected) { clearInterval(this.timer); return; } this.loadRadar(); }, 60000);
      new ResizeObserver(() => this.draw()).observe(el);
    }
    layer() { const d = document.createElement("div"); d.className = "tlm-layer"; this.el.appendChild(d); return d; }
    restoreView(view) {
      if (!view || ![view.lat, view.lon, view.zoom].every(Number.isFinite) ||
          Math.abs(view.lat) > 85.051129 || Math.abs(view.lon) > 180 ||
          !Number.isInteger(view.zoom) || view.zoom < 3 || view.zoom > 10) return;
      this.lat = view.lat; this.lon = view.lon; this.z = view.zoom;
      this.follow = false; this._centered = true;
      this._savedView = JSON.stringify(view);
    }
    saveView() {
      const view = {lat: Math.max(-85.051129, Math.min(85.051129, this.lat)),
        lon: ((this.lon+180)%360+360)%360-180, zoom: this.z};
      const key = JSON.stringify(view);
      if (key !== this._savedView) { this._savedView = key; this.o.onView?.(view); }
    }
    set(opts) { if (typeof opts.dusk === "number") this._dusk0 = opts.dusk; const before = JSON.stringify(this.o); const r = opts.radar !== undefined && opts.radar !== this.o.radar; Object.assign(this.o, opts); this.radarL.style.opacity = this.o.opacity; if (r) { this.frames = []; this.loadRadar(); } if (before !== JSON.stringify(this.o)) this.draw(); }
    bind() {
      let drag = null;
      this.el.addEventListener("mousedown", e => { drag = [e.clientX, e.clientY, lon2x(this.lon, this.z), lat2y(this.lat, this.z)]; this.follow = false; });
      addEventListener("mouseup", () => { if (drag) { this.saveView(); if (drag[4]) this.draw(); } drag = null; });
      addEventListener("pagehide", () => { if (this.el.isConnected && this.el._map === this) this.saveView(); });
      // the maintainer: "it moves jerkily" - a drag moves the map once per screen frame (light: the tiles follow, the
      // colours / lines / pins slide); the full redraw comes when the button is let go
      addEventListener("mousemove", e => { if (!drag) return; drag[4] = true;
        this.lon = x2lon(drag[2] - (e.clientX - drag[0]), this.z); this.lat = y2lat(drag[3] - (e.clientY - drag[1]), this.z);
        this.clampLat(); const y = lat2y(this.lat, this.z), want = drag[3] - (e.clientY - drag[1]);
        if (Math.abs(y - want) > 0.5) drag[3] += y - want;                 // held at the edge: the way back starts there
        this.schedulePan(); });
      this.el.addEventListener("mousemove", e => this.hover(e));
      this.el.addEventListener("mouseleave", () => { this.tip.style.display = "none"; });
      this.el.addEventListener("wheel", e => { e.preventDefault(); if (e.deltaY) this.zoom(e.deltaY < 0 ? 1 : -1, e.clientX, e.clientY); }, {passive: false});
    }
    zoom(d, clientX, clientY) {
      const next = Math.max(3, Math.min(10, this.z + d));
      if (next === this.z) return;
      let dx = 0, dy = 0;
      if (Number.isFinite(clientX) && Number.isFinite(clientY)) {
        const rect = this.el.getBoundingClientRect();
        if (rect.width > 0 && rect.height > 0) {
          // client coordinates include the v7 CSS scale; projection uses layout pixels.
          dx = (clientX-rect.left)*this.el.clientWidth/rect.width-this.el.clientWidth/2;
          dy = (clientY-rect.top)*this.el.clientHeight/rect.height-this.el.clientHeight/2;
          const scale = 2 ** (next-this.z);
          this.lon = x2lon((lon2x(this.lon, this.z)+dx)*scale-dx, next);
          this.lat = y2lat((lat2y(this.lat, this.z)+dy)*scale-dy, next);
          this.follow = false;
        }
      }
      this.ghost(2 ** (next - this.z), this.el.clientWidth / 2 + dx, this.el.clientHeight / 2 + dy);
      this.z = next; this.saveView(); this.draw();
      this.unghost();
    }
    // the maintainer: "zoom takes longer" - the picture we have, scaled at once round the mouse, stays under the new tiles
    // until they are in (no blank map while a zoom level loads)
    ghost(k, px, py) {
      this.el.querySelectorAll(".tlm-ghost").forEach(g => g.remove());
      // 2026-11-03 (the maintainer: "on every zoom the new and the old pictures overlap for a second"): only the OPAQUE ground
      // keeps its scaled old picture under the new tiles - a see-through layer (names, borders, clouds, radar) would
      // show its old copy through the new one, so it simply comes in new
      for (const L of [this.baseL, this.duskL, this.reliefL]) {
        if (!L || !L.children.length) continue;
        const g = L.cloneNode(true); g.classList.add("tlm-ghost");
        g.style.transformOrigin = `${px}px ${py}px`; g.style.transform = `scale(${k})`;
        L.before(g);
      }
    }
    unghost() {
      const ghosts = [...this.el.querySelectorAll(".tlm-ghost")];
      if (!ghosts.length) return;
      const imgs = [this.baseL, this.duskL, this.reliefL, this.cloudL, this.radarL, this.featuresL, this.labelsL].flatMap(L => L ? [...L.children] : []);
      const ready = imgs.filter(i => !i.complete).map(i => new Promise(r => { i.addEventListener("load", r, {once: true}); i.addEventListener("error", r, {once: true}); }));
      const gone = () => ghosts.forEach(g => g.remove());
      Promise.race([Promise.all(ready), new Promise(r => setTimeout(r, 3000))]).then(gone);
    }
    center(lat, lon, z) { this.lat = lat; this.lon = lon; if (z) this.z = z; this.saveView(); this.draw(); }
    async loadRadar() {
      if (this.o.radar !== "rainviewer") {
        const time = Math.floor(Date.now() / 300000) * 300;
        if (this.frames[0]?.time !== time) { this.frames = [{time, observed: false, label: "NOAA latest (observation time unavailable)", url: IEM, maxZ: 19}]; this.drawRadar(); }
      } else if (this.frames.length) this.drawRadar(); // Refresh the age label once/minute; cached tiles stay put.
    }
    // tmpl: a URL template or a function (z, x, y) -> URL; maxZ: tiles above it are the maxZ tile scaled up
    tiles(layer, tmpl, sub, key, maxZ = 19) {
      const zt = Math.min(this.z, maxZ), S = T * 2 ** (this.z - zt);
      const w = this.el.clientWidth, h = this.el.clientHeight, cx = lon2x(this.lon, this.z), cy = lat2y(this.lat, this.z), n = 2 ** zt;
      // one ring of tiles past the edges, already loaded when a drag brings them in (no grey edge filling in late)
      const x0 = Math.floor((cx - w / 2) / S) - 1, x1 = Math.floor((cx + w / 2) / S) + 1, y0 = Math.max(0, Math.floor((cy - h / 2) / S) - 1), y1 = Math.min(n - 1, Math.floor((cy + h / 2) / S) + 1);
      const want = new Set();
      // Keys can contain JSON (satellite timestamps). Never interpolate them into CSS selectors.
      const existing = new globalThis.Map([...layer.children].map(img => [img.dataset.id, img]));
      for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) {
        // 0.75.1 (the maintainer: "a band on the left stays drawn, only maximized"): wider than the world (zoom 3 = 2 048 px)
        // the same wrapped column is needed twice - one picture per SCREEN column (x), the address the wrapped one (xx);
        // with xx in the id the second copy took the first's picture away and left a blank band
        const xx = ((x % n) + n) % n, id = `${key}/${zt}/${x}/${y}`; want.add(id);
        let img = existing.get(id);
        if (!img) {
          img = document.createElement("img"); img.dataset.id = id; img.draggable = false; img.alt = "";
          img.onerror = () => { img.style.visibility = "hidden"; };
          const src = typeof tmpl === "function" ? tmpl(zt, xx, y) :
            tmpl.replace("{s}", sub ? sub[(xx + y) % sub.length] : "").replace("{z}", zt).replace("{x}", xx).replace("{y}", y);
          img.src = via(src);
          if (src.startsWith("https://view.eumetsat.int/")) img.classList.add("tlm-eum");   // Meteosat's own greys
          layer.appendChild(img);
        }
        img.style.width = img.style.height = `${S}px`;
        img.style.left = `${Math.round(x * S - cx + w / 2)}px`; img.style.top = `${Math.round(y * S - cy + h / 2)}px`;
      }
      [...layer.children].forEach(c => { if (!want.has(c.dataset.id)) c.remove(); });
    }
    // clouds: infrared from the geostationary satellite over each part of the globe (free, no key; 0.74.25.36):
    // GOES-West / GOES-East / Himawari through NASA GIBS, Meteosat (Europe, Africa) through EUMETSAT's EUMETView;
    // white = cold cloud tops, drawn with "screen" so only the clouds show over the map
    cloudSat(lon) {
      const t = this.cloudTimes;
      if (lon >= -30 && lon < 75 && t.Meteosat) return "Meteosat";
      if (lon >= 75 && lon < 165 && t.Himawari) return "Himawari";
      return lon >= 165 || lon < -105 ? "GOES-West" : "GOES-East";
    }
    cloudURL() {
      const GIBS = {"GOES-East": "GOES-East_ABI_Band13_Clean_Infrared", "GOES-West": "GOES-West_ABI_Band13_Clean_Infrared",
                    "Himawari": "Himawari_AHI_Band13_Clean_Infrared"};
      return (z, x, y) => {
        const n = 2 ** z, sat = this.cloudSat((x + 0.5) / n * 360 - 180), ts = this.cloudTimes[sat];
        if (sat === "Meteosat") {                              // a WMS picture of exactly this tile (EPSG:3857 metres)
          const R = 20037508.342789, size = 2 * R / n, x0 = -R + x * size, y1 = R - y * size;
          return "https://view.eumetsat.int/geoserver/wms?service=WMS&version=1.3.0&request=GetMap&styles=&format=image/png" +
            `&layers=${encodeURIComponent(this.cloudTimes.Meteosat_layer)}&crs=EPSG:3857&width=256&height=256` +
            `&bbox=${x0},${y1 - size},${x0 + size},${y1}&time=${ts}&transparent=true`;   // off the disc: see-through
        }
        return `https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/${GIBS[sat]}/default/${ts}/GoogleMapsCompatible_Level6/${z}/${y}/${x}.png`;
      };
    }
    drawRadar() {
      if (!this.el.clientWidth || !this.el.clientHeight) return;
      const f = this.frames[Math.min(this.frame, this.frames.length - 1)];
      if (this.o.precip === false) { this.radarL.innerHTML = ""; this._radarKey = null; this._radarPending = null; this._radarFrame = null; return; }
      if (!f) { this.info.textContent = this.o.lang === "ro" ? "Radar · aștept ultima observație" : "Radar · waiting for latest observation"; return; }
      const key = `${f.url}/${f.time}`, paint = () => {
        const age = Math.max(0, Math.floor((Date.now()/1000-f.time)/60));
        this.info.textContent = `${this.o.labels?.radar || "Radar"} · ${f.label}${f.observed === false ? "" : ` · ${age} min · ${this.o.lang === "ro" ? "ultima observație" : "latest observation"}${age > 30 ? " · STALE" : ""}`}`;
      };
      const tileZoom = f.tileSize === 512 ? Math.min(f.maxZ, this.z-1) : f.maxZ;
      if (this._radarKey === key) { this._radarPending = null; this.tiles(this.radarL, f.url, "", key, tileZoom); paint(); return; }
      // Keep the displayed observation aligned while a newer observation downloads.
      if (this._radarFrame) {
        const old = this._radarFrame;
        this.tiles(this.radarL, old.url, "", this._radarKey,
          old.tileSize === 512 ? Math.min(old.maxZ, this.z-1) : old.maxZ);
      }
      const viewport = `${key}/${this.lat}/${this.lon}/${this.z}/${this.el.clientWidth}/${this.el.clientHeight}`;
      if (this._radarPending === viewport) return;
      this._radarPending = viewport;
      const stage = document.createElement("div"); stage.className = "tlm-layer"; stage.style.opacity = this.o.opacity;
      this.tiles(stage, f.url, "", key, tileZoom);
      const ready = [...stage.children].map(img => new Promise(resolve => {
        if (img.complete) return resolve(img.naturalWidth > 0);
        const timeout = setTimeout(() => resolve(false), 12000);
        img.onload = () => { clearTimeout(timeout); resolve(true); };
        img.onerror = () => { clearTimeout(timeout); resolve(false); };
      }));
      Promise.all(ready).then(ok => {
        if (this._radarPending !== viewport) return;
        this._radarPending = null;
        if (!ok.length || !ok.every(Boolean) || this.o.precip === false) return; // Retain the last complete image.
        this.radarL.replaceWith(stage); this.radarL = stage; this._radarKey = key; this._radarFrame = f; paint();
      });
    }
    drawBar() {
      const ro = this.o.lang === "ro";
      const dn = DAYNIGHT[this.o.daynight];
      this.bar.innerHTML = LAYERS.map(([k, ic, en, r]) => `<button class="${this.o[k] !== false ? "on" : ""}" data-l="${k}" title="${ro ? r : en}">${ic}</button>`).join("") +
        (dn ? `<span class="tlm-sep"></span><button data-dn="1" title="${ro ? dn[2] : dn[1]}">${dn[0]}</button>` : "") +
        `<span class="tlm-sep"></span><button data-z="1" title="+">＋</button><button data-z="-1" title="-">－</button>`;
      const dnb = this.bar.querySelector("button[data-dn]");
      if (dnb) dnb.onclick = () => {                     // at once on screen; the app's next snapshot confirms it
        const m = DAYNIGHT_NEXT[this.o.daynight] || "auto";
        this.o.daynight = m; this.o.night = false;
        this.o.base = m === "night" ? "dark" : "light";
        this.o.dusk = m === "auto" ? (typeof this._dusk0 === "number" ? this._dusk0 : 0) : null;
        if (this.o.onDayNight) this.o.onDayNight(m);
        this.draw();
      };
      this.bar.querySelectorAll("button[data-l]").forEach(b => b.onclick = () => {
        const k = b.dataset.l, v = this.o[k] === false; this.o[k] = v;
        if (this.o.onToggle) this.o.onToggle(k, v);
        this.draw();
      });
      this.bar.querySelectorAll("button[data-z]").forEach(b => b.onclick = () => this.zoom(+b.dataset.z));
      const cloudButton = this.bar.querySelector('button[data-l="clouds"]');
      if (cloudButton && this.cloudTimes["GOES-East"]) cloudButton.title += " · " +
        new Date(this.cloudTimes["GOES-East"]).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
      const kinds = [["#ff8c00", ro ? "Furtună" : "Thunderstorm"], ["#e000e0", ro ? "Tornadă" : "Tornado"], ["#4aa3ff", ro ? "Iarnă" : "Winter"],
        ["#00c060", ro ? "Inundații" : "Flood"], ["#ffd23f", ro ? "Vânt / foc" : "Wind / fire"]];
      const shown = new Set((this.alerts || []).map(a => a.color));
      this.legend.innerHTML = this.o.alerts !== false && shown.size ? kinds.filter(([c]) => shown.has(c)).map(([c, n]) => `<span><i style="background:${c}"></i>${n}</span>`).join("") : "";
      if (this.o.temp && this.wgrid) {                     // 0.74.26: the temperature scale
        const us = this.o.units === "us", lab = c => us ? Math.round(c * 9 / 5 + 32) + "°" : c + "°";
        const grad = TSTOPS.map(([c, rgb]) => `rgb(${rgb.map(Math.round).join(",")}) ${((c + 40) / 85 * 100).toFixed(1)}%`).join(",");
        this.legend.innerHTML += `<span class="tlm-tscale"><b style="background:linear-gradient(90deg,${grad})"></b>${[-30, -10, 0, 10, 20, 30, 40].map(c => `<em style="left:${((c + 40) / 85 * 100).toFixed(1)}%">${lab(c)}</em>`).join("")}</span>`;
      }
      if (this.o.wind && this.wgrid)                       // the maintainer: say the game does not feel the wind yet
        this.legend.innerHTML += `<span class="tlm-wnote">🌬 ${ro ? "Vântul real - încă nu se simte în joc (în teste)" : "Real wind - not felt in the game yet (in testing)"}</span>`;
    }
    // ---- 0.74.26: wind / temperature ------------------------------------------------------------------------------
    ll(x, y) {                          // a point of the map element -> [lat, lon]
      const W = this.el.clientWidth, H = this.el.clientHeight;
      return [y2lat(lat2y(this.lat, this.z) - H / 2 + y, this.z), x2lon(lon2x(this.lon, this.z) - W / 2 + x, this.z)];
    }
    sizeCanvas(c) {
      const W = this.el.clientWidth, H = this.el.clientHeight;
      if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
      return [W, H];
    }
    // the temperature colours are drawn PAD px past every edge: a drag slides the picture and only redraws it when
    // the edge comes near (the field is the same on a pan: Mercator rows keep their latitude, columns their longitude)
    drawTemp() {
      const c = this.tempL, PAD = 192;
      if (!c) return;
      if (!this.o.temp || !this.wgrid || !this.el.clientWidth) { c.style.display = "none"; return; }
      c.style.display = "block";
      const W = this.el.clientWidth + 2 * PAD, H = this.el.clientHeight + 2 * PAD, S = 6, sw = Math.ceil(W / S), sh = Math.ceil(H / S);
      if (c.width !== W || c.height !== H) { c.width = W; c.height = H; }
      Object.assign(c.style, {left: -PAD + "px", top: -PAD + "px", width: W + "px", height: H + "px", transform: ""});
      this._tX = lon2x(this.lon, this.z); this._tY = lat2y(this.lat, this.z); this._tAt = performance.now();
      const small = this._tsmall || (this._tsmall = document.createElement("canvas"));
      small.width = sw; small.height = sh;
      const sx = small.getContext("2d"), img = sx.createImageData(sw, sh), d = img.data;
      const grids = this.wgrid.grids || [];
      const cols = grids.map(g => Array.from({length: sw}, (_, i) => gcol(g, this.ll(i * S + S / 2 - PAD, 0)[1])));
      for (let j = 0; j < sh; j++) {
        const lat = this.ll(0, j * S + S / 2 - PAD)[0], rows = grids.map(g => grow(g, lat));
        for (let i = 0; i < sw; i++) {
          const o = (j * sw + i) * 4;
          let t = null;
          for (let k = 0; k < grids.length; k++) {
            const R = rows[k], C = R && cols[k][i];
            if (!C) continue;
            const a = grids[k].t, dx = C[2], dy = R[2];
            t = a[R[0] + C[0]] * (1 - dx) * (1 - dy) + a[R[0] + C[1]] * dx * (1 - dy) + a[R[1] + C[0]] * (1 - dx) * dy + a[R[1] + C[1]] * dx * dy;
            break;
          }
          if (t === null) { d[o + 3] = 0; continue; }
          const q = Math.max(0, Math.min(380, Math.round((t + 45) * 4))) * 3;
          d[o] = TLUT[q]; d[o + 1] = TLUT[q + 1]; d[o + 2] = TLUT[q + 2]; d[o + 3] = 255;
        }
      }
      sx.putImageData(img, 0, 0);
      const ctx = c.getContext("2d");
      ctx.clearRect(0, 0, W, H); ctx.imageSmoothingEnabled = true; ctx.drawImage(small, 0, 0, W, H);
    }
    slideTemp() {
      const c = this.tempL;
      if (!c || c.style.display !== "block" || this._tX === undefined) return;
      const ox = this._tX - lon2x(this.lon, this.z), oy = this._tY - lat2y(this.lat, this.z);
      if ((Math.abs(ox) > 140 || Math.abs(oy) > 140) && performance.now() - this._tAt > 120) this.drawTemp();
      else c.style.transform = `translate(${ox}px,${oy}px)`;
    }
    // the wind's lines stay on the map: a pan moves them (and their tails) with it; a new zoom / size / switch restarts them
    windSync() {
      const c = this.windL;
      if (!c) return;
      const on = !!(this.o.wind && this.wgrid), W = this.el.clientWidth, H = this.el.clientHeight;
      const key = `${on}/${this.z}/${W}/${H}`, cx = lon2x(this.lon, this.z), cy = lat2y(this.lat, this.z);
      const dx = this._wX === undefined ? 0 : Math.round(this._wX - cx), dy = this._wY === undefined ? 0 : Math.round(this._wY - cy);
      if (key !== this._wKey || Math.abs(dx) >= W || Math.abs(dy) >= H) { this._wKey = key; this._wX = cx; this._wY = cy; this.windReset(); return; }
      if (!dx && !dy) return;
      this._wX -= dx; this._wY -= dy;
      const ctx = c.getContext("2d");
      ctx.globalCompositeOperation = "copy"; ctx.drawImage(c, dx, dy); ctx.globalCompositeOperation = "source-over";
      for (const p of this.parts) { p.x += dx; p.y += dy; }
    }
    windReset() {
      const c = this.windL;
      if (!c) return;
      const on = !!(this.o.wind && this.wgrid);
      c.style.display = on ? "block" : "none";
      this.sizeCanvas(c); c.getContext("2d").clearRect(0, 0, c.width, c.height);
      this.parts = [];
      if (on && !this._windOn) { this._windOn = true; requestAnimationFrame(() => this.windFrame()); }
    }
    windFrame() {
      if (!this.el.isConnected || !this.o.wind || !this.wgrid) { this._windOn = false; return; }
      requestAnimationFrame(() => this.windFrame());
      const W = this.el.clientWidth, H = this.el.clientHeight;
      if (!W || !H || document.hidden) return;
      const c = this.windL, ctx = c.getContext("2d");
      if (c.width !== W || c.height !== H) { this.windReset(); return; }
      // the maintainer: "zoomed in it gets crowded" - fewer, slower, thinner, shorter lines the closer you look (the grid is
      // 1 deg: zoomed in the field is smooth, so the same density only stacks parallel streaks)
      // the MSN Weather look (the maintainer's reference): many short, soft dashes drifting - no long streaks. The same on the
      // screen at every zoom (the maintainer: "consistent across zoom levels"): density per pixel and speed in pixels fixed
      // 2026-11-03 (the maintainer: "it looks like 500 km/h - much slower, shorter, a bit sparser"): a third of the speed,
      // ~40 % fewer lines, tails that fade sooner
      const n = Math.min(950, Math.round(W * H / 880)), K = 0.075;
      if (this.parts.length > n) this.parts.length = n;
      while (this.parts.length < n) this.parts.push({x: Math.random() * W, y: Math.random() * H, age: Math.random() * 30, max: 18 + Math.random() * 26});
      const fade = 0.78;                                                      // short soft tails
      ctx.globalCompositeOperation = "destination-in"; ctx.fillStyle = `rgba(0,0,0,${fade})`; ctx.fillRect(0, 0, W, H);
      ctx.globalCompositeOperation = "source-over"; ctx.lineWidth = 1.6; ctx.lineCap = "round";
      ctx.beginPath();
      for (const p of this.parts) {
        const [lat, lon] = this.ll(p.x, p.y), s = wsample(this.wgrid, lat, lon);
        if (!s || ++p.age > p.max || p.x < 0 || p.y < 0 || p.x > W || p.y > H) {
          p.x = Math.random() * W; p.y = Math.random() * H; p.age = 0; continue;
        }
        const nx = p.x + s[0] * K, ny = p.y - s[1] * K;
        ctx.moveTo(p.x, p.y); ctx.lineTo(nx, ny); p.x = nx; p.y = ny;
      }
      ctx.strokeStyle = "rgba(255,255,255,0.5)"; ctx.stroke();
    }
    hover(e) {
      if (!this.wgrid || !(this.o.wind || this.o.temp) || e.buttons) { this.tip.style.display = "none"; return; }
      const r = this.el.getBoundingClientRect();
      const x = (e.clientX - r.left) * this.el.clientWidth / r.width, y = (e.clientY - r.top) * this.el.clientHeight / r.height;
      const s = wsample(this.wgrid, ...this.ll(x, y));
      if (!s) { this.tip.style.display = "none"; return; }
      const us = this.o.units === "us", kmh = Math.hypot(s[0], s[1]) * 3.6;
      const from = COMPASS[Math.floor(((Math.atan2(-s[0], -s[1]) * 180 / Math.PI + 360 + 22.5) % 360) / 45) % 8];
      this.tip.textContent = `${us ? Math.round(s[2] * 9 / 5 + 32) + " °F" : Math.round(s[2]) + " °C"} · ${us ? Math.round(kmh / 1.609) + " mph" : Math.round(kmh) + " km/h"} ${from}`;
      this.tip.style.display = "block"; this.tip.style.left = (x + 14) + "px"; this.tip.style.top = (y - 10) + "px";
    }
    pt(lat, lon) { return [lon2x(lon, this.z) - lon2x(this.lon, this.z) + this.el.clientWidth / 2, lat2y(lat, this.z) - lat2y(this.lat, this.z) + this.el.clientHeight / 2]; }
    // the maintainer: "lock the map at the edge" - never past the top of the map or under the end of the weather data
    // (85 N .. 80 S: further south is Antarctica's empty ice); a map taller than the world sits in the middle
    clampLat() {
      const H = this.el.clientHeight, top = lat2y(85, this.z) + H / 2, bottom = lat2y(-80, this.z) - H / 2;
      const y = lat2y(this.lat, this.z), c = top > bottom ? (top + bottom) / 2 : Math.max(top, Math.min(bottom, y));
      if (Math.abs(c - y) > 0.01) this.lat = y2lat(c, this.z);
    }
    schedulePan() {
      if (!this._panQ) this._panQ = requestAnimationFrame(() => { this._panQ = 0; this.pan(); });
    }
    // a drag, once per screen frame: the tiles follow; the colours, the wind and the pins / route slide
    pan() {
      if (!this.el.clientWidth) return;
      this.clampLat();
      this.drawTiles(); this.slideTemp(); this.windSync();
      const ox = this._oX - lon2x(this.lon, this.z), oy = this._oY - lat2y(this.lat, this.z);
      if (Math.abs(ox) > 200 || Math.abs(oy) > 200) this.drawOverlay();      // what was off the screen comes in
      else this.svg.style.transform = this.pins.style.transform = `translate(${ox}px,${oy}px)`;
    }
    drawTiles() {
      const b = BASES[this.o.base] || BASES.dark;
      this.tiles(this.baseL, b.url, b.sub, "b" + this.o.base, b.maxZ || 19);
      // the dark copy stays loaded while day / night is automatic, so the switch at sunset / sunrise is a fade of a few
      // seconds (about 2 game minutes) - never a jump from one frame to the next (the maintainer)
      if (typeof this.o.dusk === "number" && this.o.base === "light") {
        this.tiles(this.duskL, BASES.dark.url, BASES.dark.sub, "bdusk", BASES.dark.maxZ || 19);
        this.duskL.style.filter = BASES.dark.filter;
        this.duskL.style.transition = this._duskSeen ? "opacity 6s ease-in-out" : "none";   // opening at night: dark at once
        this.duskL.style.opacity = String(this.o.dusk);
        this._duskSeen = true;
      } else { this.duskL.innerHTML = ""; this._duskSeen = false; }
      if (this.o.clouds && this.cloudTimes["GOES-East"] && this.cloudTimes["GOES-West"])
        this.tiles(this.cloudL, this.cloudURL(), "", "c"+JSON.stringify(this.cloudTimes), 6);
      else this.cloudL.innerHTML = "";
      this.drawRadar();
      if (this.featuresL && this.labelsL) {
        // 2026-11-03 (the maintainer: "the names, the borders, the streets OVER the temperature, with an outline"): with the
        // temperature on, the colours ARE the ground (the base map hidden under them) and only the transparent layers
        // lie on top - borders, OpenStreetMap's roads, the names once, outlined - like the weather sites
        const overTemp = this.o.temp && this.wgrid;
        this.baseL.style.visibility = this.duskL.style.visibility = overTemp && this.o.base !== "satellite" ? "hidden" : "";
        this.labelsL.classList.toggle("tlm-outlined", !!overTemp);
        // the maintainer: "those roads look bad" - none over the temperature; the colours lie over the terrain's relief
        const ground = overTemp && this.o.base !== "satellite";
        if (ground) this.tiles(this.reliefL, RELIEF, "", "relief", 12); else this.reliefL.innerHTML = "";
        // no relief tile (sea, the edges of ASTER's data): a neutral grey, on which the colours show unchanged
        this.reliefL.style.background = ground ? "#808080" : "";
        this.tempL.style.mixBlendMode = ground ? "overlay" : "";
        if (this.o.base === "satellite" || overTemp) {
          this.tiles(this.featuresL, REFERENCE.replace("{layer}", "Reference_Features"), "", "ref-features", 9);
          // 0.69.10: every road of OpenStreetMap, picked out by the app (the player: "OSM roads on the satellite")
          const k = token();
          if (this.o.base === "satellite") this.tiles(this.roadsL, `/api/roads/{z}/{x}/{y}?k=${encodeURIComponent(k)}`, "", "osm-roads", 16);
          else this.roadsL.innerHTML = "";
          this.tiles(this.labelsL, REFERENCE.replace("{layer}", "Reference_Labels"), "", "ref-labels", 9);
        } else {
          this.featuresL.innerHTML = ""; this.roadsL.innerHTML = ""; this.labelsL.innerHTML = "";
        }
      }
    }
    draw() {
      if (!this.el.clientWidth) return;
      this.clampLat();
      const b = BASES[this.o.base] || BASES.dark;
      this.baseL.style.filter = `${b.filter || ""}${this.o.night ? " brightness(.55)" : ""}`.trim();
      const dk = typeof this.o.dusk === "number" ? this.o.dusk : (this.o.night ? 1 : 0);
      this.cloudL.style.opacity = String(.55 - .15 * dk);
      this.drawTiles();
      this.drawTemp(); this.windSync();
      this.drawBar();
      this.attr.textContent = `${b.attr} · Radar: ${this.o.radar === "rainviewer" ? "RainViewer" : "NOAA NEXRAD / Iowa Env. Mesonet"}${this.o.clouds ? ` · Clouds: NASA GIBS / NOAA GOES / JMA Himawari${this.cloudTimes.Meteosat ? ` · Contains modified EUMETSAT Meteosat data ${this.cloudTimes.Meteosat.slice(0, 4)}` : ""}` : ""}${this.o.alerts ? " · Alerts: NWS" : ""}`;
      if (this.o.base === "satellite" || (this.o.temp && this.wgrid)) this.attr.textContent += " · Reference: NASA GIBS / Esri, TomTom, Garmin, FAO, NOAA, USGS, © OpenStreetMap contributors, GIS User Community";
      if ((this.o.wind || this.o.temp) && this.wgrid) this.attr.textContent += " · " + (this.wgrid.source || "Wind & temperature: NOAA GFS");
      if (this.o.temp && this.wgrid && this.o.base !== "satellite") this.attr.textContent += " · Relief: NASA GIBS / ASTER GDEM";
      if (this.o.radar === "rainviewer") {
        const credit = document.createElement("a"); credit.href = "https://www.rainviewer.com/";
        credit.textContent = " · Weather data by RainViewer"; credit.style.color = "inherit";
        credit.target = "_blank"; credit.rel = "noopener"; this.attr.appendChild(credit);
      }
      // 0.74.25.26: the live weather / forecast is MET Norway's (CC BY 4.0: credited, linked, our changes said)
      const met = document.createElement("a"); met.href = "https://api.met.no/doc/License";
      met.textContent = " · Forecast based on data from MET Norway (CC BY 4.0), turned into game weather";
      met.style.color = "inherit"; met.target = "_blank"; met.rel = "noopener"; this.attr.appendChild(met);
      this.drawOverlay();
    }
    drawOverlay() {                                   // the alerts, the trail, the route, the names, the pins
      this._oX = lon2x(this.lon, this.z); this._oY = lat2y(this.lat, this.z);
      this.svg.style.transform = this.pins.style.transform = "";
      let g = "";
      (this.alerts || []).forEach(a => (a.polys || []).forEach(poly => {
        g += `<polygon points="${poly.map(([lon, lat]) => this.pt(lat, lon).join(",")).join(" ")}" fill="${a.color}" fill-opacity=".18" stroke="${a.color}" stroke-width="1.5"><title>${esc(a.title)}</title></polygon>`; }));
      if (this.o.trail !== false && this.trail && this.trail.length) {   // 0.69: the roads you drove, as a line
        let seg = [];
        const flush = () => { if (seg.length > 1) g += `<polyline points="${seg.join(" ")}" fill="none" stroke="#14181c" stroke-width="7" stroke-linejoin="round" stroke-opacity=".75"/><polyline points="${seg.join(" ")}" fill="none" stroke="#4FE3A6" stroke-width="3.5" stroke-linejoin="round"/>`; seg = []; };
        for (const p of this.trail) { if (!p) { flush(); continue; } seg.push(this.pt(p[0], p[1]).join(",")); }
        flush();
      }
      if (this.route && this.o.route) g += `<polyline points="${this.route.map(([lon, lat]) => this.pt(lat, lon).join(",")).join(" ")}" fill="none" stroke="${this.o.routeColor || "#7AA7FF"}" stroke-width="4" stroke-linejoin="round" stroke-opacity=".9"/>`;
      if (this.o.base === "satellite") {
        const placed = [];
        for (const water of this.waterNames || []) {
          if (this.z < water.zoom) continue;
          const [x, y] = this.pt(...water.ll);
          if (x < 0 || x > this.el.clientWidth || y < 0 || y > this.el.clientHeight ||
              placed.some(([px, py]) => Math.abs(px-x) < 115 && Math.abs(py-y) < 24)) continue;
          placed.push([x, y]);
          g += `<text x="${x}" y="${y}" text-anchor="middle" class="tlm-water">${esc(water.name)}</text>`;
        }
      }
      this.svg.innerHTML = g;
      this.pins.innerHTML = Object.entries(this.points).filter(([, p]) => p && p.ll).map(([k, p]) => {
        const [x, y] = this.pt(p.ll[0], p.ll[1]);
        // 0.68.1: the truck as an arrow along its heading (probe 0.7.3+), a dot when the heading is not known
        const mark = k === "truck" && Number.isFinite(p.bearing)
          ? `<svg class="tlm-arrow" viewBox="-12 -12 24 24" style="transform:rotate(${p.bearing}deg)"><path d="M0,-10 L8,9 L0,4 L-8,9 Z"/></svg>`
          : "<i></i>";
        const area = k === "truck" && p.area ? ` <small style="opacity:.7">· ${String(p.area).replace(/\.(scs|zip)$/i, "").replace(/[&<>"']/g, "")}</small>` : "";
        return `<div class="tlm-pin tlm-${k}" style="left:${x}px;top:${y}px">${mark}<span>${esc(p.label || "")}${area}</span></div>`; }).join("");
    }
    // the app's snapshot: truck / from / to coordinates; the route and the alerts are fetched by the page (free, no key)
    async update(m) {
      if (!m) return;
      const wr = m.wind && m.wind.rev;
      if (wr && wr !== this._windRev && !this._windBusy) {
        this._windBusy = true;
        const k = token();
        fetch(`/api/wind?k=${encodeURIComponent(k)}`).then(r => r.ok ? r.json() : null).then(g => {
          if (g && g.grids && g.grids.length) { this.wgrid = g; this._windRev = wr; this.draw(); }
        }).catch(() => {}).finally(() => { this._windBusy = false; });
      }
      this.cloudTimes = m.radar?.cloud_times || {};
      if (this.o.radar === "rainviewer" && m.radar?.frame) {
        const f = m.radar.frame;
        const sourceId = `${f.host}${f.path}/${f.time}`;
        if (this.frames[0]?.sourceId !== sourceId) this.frames = [{sourceId, time: f.time, maxZ: 7, tileSize: 512,
          label: new Date(f.time*1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"}),
          url: `${f.host}${f.path}/512/{z}/{x}/{y}/2/0_0.png`}];
      }
      this.trail = m.trail || [];
      const visual = JSON.stringify([m.truck, m.from, m.to, m.states, (m.trail || []).length, (m.trail || []).slice(-1), this.frames[0]?.time, this.frames[0]?.url, this.cloudTimes, this.o]);
      const alertsDue = this.o.alerts && (m.states || []).length && Date.now()-(this._alertAt || 0) >= 600000;
      if (visual === this._visualKey && !alertsDue) return;
      this._visualKey = visual;
      const key = JSON.stringify([m.from?.ll, m.to?.ll]);
      this.points = {from: m.from, to: m.to, truck: m.truck};
      if (this.follow !== false && m.truck?.ll && !this._centered) { this.center(m.truck.ll[0], m.truck.ll[1], 6); this._centered = true; }
      if (this.o.route && key !== this._routeKey && m.from?.ll && m.to?.ll) {
        this._routeKey = key;
        try {
          const r = await (await fetch(`https://router.project-osrm.org/route/v1/driving/${m.from.ll[1]},${m.from.ll[0]};${m.to.ll[1]},${m.to.ll[0]}?overview=simplified&geometries=geojson`)).json();
          this.route = r.routes?.[0]?.geometry?.coordinates || null;
        } catch (e) { this.route = null; }
      }
      const states = [...new Set((m.states || []).filter(Boolean))].join(",");
      if (this.o.alerts && states && (states !== this._alertKey || Date.now() - (this._alertAt || 0) > 600000)) {
        this._alertKey = states; this._alertAt = Date.now();
        try {
          const j = await (await fetch(`https://api.weather.gov/alerts/active?area=${states}`, {headers: {Accept: "application/geo+json"}})).json();
          this.alerts = (j.features || []).filter(f => f.geometry).map(f => ({title: f.properties.headline || f.properties.event,
            color: alertColor(f.properties.event, f.properties.severity),
            polys: f.geometry.type === "Polygon" ? [f.geometry.coordinates[0]] : f.geometry.type === "MultiPolygon" ? f.geometry.coordinates.map(p => p[0]) : []}));
        } catch (e) { this.alerts = []; }
      }
      if (!this.o.alerts) this.alerts = [];
      this.draw();
    }
  }
  return {Map, esc, via};
})();
