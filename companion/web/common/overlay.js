// 0.73.80: in-window overlays for the hosted WebView2 build. A panel / the map that used to open as a separate Edge
// window is shown here as an iframe over a blurred backdrop - one window, consistent on every skin. The app drives it
// through state.overlay ({kind, name?, url}); closing it tells the app (overlay_close), and the iframe's own unload tells
// the panel it was closed. On the old (separate-window) build state.overlay is never set, so nothing here runs.
(() => {
  let shown = "";                                   // the url currently in the iframe ("" = nothing open)
  function css() {
    if (document.getElementById("tlov-css")) return;
    const s = document.createElement("style");
    s.id = "tlov-css";
    s.textContent = `
      #tlov{position:fixed;inset:0;z-index:50;display:none;align-items:center;justify-content:center;
        background:rgba(6,8,12,.55);backdrop-filter:blur(7px) saturate(.9);-webkit-backdrop-filter:blur(7px) saturate(.9);
        opacity:0;transition:opacity .14s ease}
      #tlov.on{display:flex;opacity:1}
      #tlov .tlov-box{position:relative;width:min(960px,94vw);height:min(840px,92vh);border-radius:16px;overflow:hidden;
        box-shadow:0 24px 80px rgba(0,0,0,.55);background:#0d1014;transform:translateY(6px);transition:transform .16s ease}
      #tlov.on .tlov-box{transform:none}
      #tlov iframe{width:100%;height:100%;border:0;display:block;background:#0d1014}
      #tlov .tlov-x{position:absolute;top:10px;right:12px;z-index:2;width:34px;height:34px;border-radius:9px;cursor:pointer;
        border:0;font:300 22px/1 system-ui,sans-serif;color:#e8ecf1;background:rgba(20,26,34,.72);
        backdrop-filter:blur(4px);transition:background .12s}
      #tlov .tlov-x:hover{background:rgba(40,50,64,.92)}`;
    document.head.appendChild(s);
  }
  function close() {
    const o = document.getElementById("tlov");
    if (o) { o.classList.remove("on"); o.querySelector("iframe")?.remove(); }  // removing the iframe fires its unload
    shown = "";
    TL.send({a: "overlay_close"});
  }
  function open(ov) {
    css();
    let o = document.getElementById("tlov");
    if (!o) {
      o = document.createElement("div");
      o.id = "tlov";
      o.innerHTML = `<div class="tlov-box"><button class="tlov-x" aria-label="Close">×</button></div>`;
      o.addEventListener("mousedown", e => { if (e.target === o) close(); });   // click the backdrop
      o.querySelector(".tlov-x").onclick = close;
      document.body.appendChild(o);
    }
    const box = o.querySelector(".tlov-box");
    box.querySelector("iframe")?.remove();
    const f = document.createElement("iframe");
    f.src = ov.url;                                   // same origin; the panel / map page carries ?k=token
    box.appendChild(f);
    o.classList.add("on");
    shown = ov.url;
  }
  document.addEventListener("keydown", e => { if (e.key === "Escape" && shown) close(); });
  TL.start(s => {
    const ov = s && s.overlay;
    if (ov && ov.url) { if (ov.url !== shown) open(ov); }
    else if (shown) { const o = document.getElementById("tlov"); if (o) { o.classList.remove("on"); o.querySelector("iframe")?.remove(); } shown = ""; }
  });
})();
