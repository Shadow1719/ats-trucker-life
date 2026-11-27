// The radar map window. WEB-06: a file, not an inline <script>, so the page runs under the server's
// Content-Security-Policy (script-src 'self').
let savedWindow = "";
function rememberWindow() {
  const bounds = {x: window.screenX, y: window.screenY, width: window.outerWidth, height: window.outerHeight};
  if (bounds.width < 500 || bounds.height < 400) return;
  const key = JSON.stringify(bounds);
  if (key !== savedWindow) { savedWindow = key; TL.send({a: "map_window", bounds}); }
}
addEventListener("pagehide", rememberWindow);
TL.start(s => {
  rememberWindow();
  const ro = TL.lang() === "ro", m = s.map || {};
  document.getElementById("h").textContent = (ro ? "VREMEA LIVE" : "LIVE WEATHER");
  document.getElementById("live").textContent = TL.liveText(s);
  document.getElementById("would").innerHTML = TL.esc(TL.gameWx(s)) + "<br>" + ["app", "live", "off"].map(x =>
    `<button data-src="${x}" style="display:inline-block;width:auto;margin:8px 6px 0 0;${m.source === x ? "background:#f2ae2e;color:#0d1014" : ""}">${TL.esc(TL.CHOICE[TL.lang()][x])}</button>`).join("");
  document.querySelectorAll("[data-src]").forEach(b => b.onclick = () => TL.send({a: "set", key: "wx_source", value: b.dataset.src}));
  document.getElementById("real").textContent = TL.t("real");
  document.getElementById("hint").textContent = ro ? "Setări: Setări → Mod economie → Vremea live și harta radar." : "Settings: Settings → Economy mod → Live weather & radar map.";
  const mp = TL.mapMount(document.getElementById("m"), s);
  if (!mp) { document.getElementById("live").textContent = TL.mapOnly(); return; }
  const b = (id, txt, fn) => { const e = document.getElementById(id); e.textContent = txt; e.onclick = fn; };
  b("c", TL.t("center"), () => m.truck?.ll && mp.center(m.truck.ll[0], m.truck.ll[1], 7));

  b("zi", "＋", () => mp.zoom(1)); b("zo", "－", () => mp.zoom(-1));
});
