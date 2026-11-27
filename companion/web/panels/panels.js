// The price list / accessory tags / cab type panel (Real Economy's ui_panels.py). WEB-06: a file, not an inline
// <script>, so the page runs under the server's Content-Security-Policy (script-src 'self').
(() => {
const {esc, $, $$} = TL;
const P = new URLSearchParams(location.search).get("p") || "prices", K = TL.token || "";     // WEB-07: core.js' token
let built = "", data = null;
async function load() {
  try { const r = await fetch(`/api/panel?k=${encodeURIComponent(K)}&p=${encodeURIComponent(P)}`, {cache: "no-store"}); if (r.ok) data = await r.json(); } catch (e) {}
  if (!data || !data.name) return;
  document.title = "Trucker Life · " + (data.title || "");
  const sig = JSON.stringify(data, (k, v) => k === "status" ? undefined : v);
  if (sig !== built) { built = sig; draw(); }
  const st = $("#st"); if (st && st.textContent !== (data.status || "")) st.textContent = data.status || "";
}
function bar(buttons) { return `<div class="bar">${buttons}<span class="st" id="st">${esc(data.status || "")}</span></div>`; }
function draw() {
  const m = $("#m"); const active = document.activeElement && document.activeElement.dataset && document.activeElement.dataset.id;
  if (P === "prices") {
    if (data.loading) { m.innerHTML = `<h1>${esc(data.title)}</h1><p class="hint">Loading…</p>`; return; }
    m.innerHTML = `<h1>${esc(data.title)}</h1><div class="hint">${esc(data.hint)}</div>` +
      bar(`<button class="go" id="save">${esc(data.save)}</button><button id="rst">${esc(data.restore)}</button>`) +
      data.rules.map(r => `<div class="card"><div class="ct">${esc(r.title)}</div><div class="cc">${esc(r.cond)}</div><div class="row">` +
        r.rows.map(x => x.kind === "head" ? `<div class="head">${esc(x.label)}</div>`
          : x.kind === "bool" ? `<label class="b"><input type="checkbox" data-id="${x.id}" ${x.value ? "checked" : ""}>${esc(x.label)}</label>`
          : `<label class="f">${esc(x.label)}<input type="${x.kind === "num" ? "number" : "text"}" step="any" class="${x.kind === "text" ? "lab" : ""}" data-id="${x.id}" value="${esc(x.value)}"></label>`).join("") +
        `</div></div>`).join("");
    $("#save").onclick = () => { const values = {};
      $$("[data-id]").forEach(e => values[e.dataset.id] = e.type === "checkbox" ? e.checked : e.value);
      TL.send({a: "panel_save", p: "prices", values}); };
    $("#rst").onclick = () => TL.send({a: "panel_save", p: "prices_restore"});
  } else if (P === "tags") {
    const rows = [...data.rows, ["", ""]];
    m.innerHTML = `<h1>${esc(data.title)}</h1><div class="hint">${esc(data.hint)}</div>` + bar(`<button class="go" id="save">${esc(data.save)}</button>`) +
      `<div class="card tags">${rows.map(([k, v]) => `<div class="row" style="margin-bottom:6px"><input type="text" class="k" value="${esc(k)}"><input type="text" class="v" value="${esc(v)}"></div>`).join("")}</div>`;
    $("#save").onclick = () => TL.send({a: "panel_save", p: "tags", rows: $$(".tags .row").map(r => [r.querySelector(".k").value, r.querySelector(".v").value])});
  } else if (P === "truck") {
    m.innerHTML = `<h1>${esc(data.title)}</h1>` + bar("") + `<div class="card"><div class="row"><span>${esc(data.label)}</span>` +
      (data.key ? `<select id="cab">${data.options.map(([k, l]) => `<option value="${esc(k)}" ${k === data.chosen ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>` : "") + `</div></div>`;
    const c = $("#cab"); if (c) c.onchange = () => TL.send({a: "panel_save", p: "truck", value: c.value});
  }
  if (active) { const e = document.querySelector(`[data-id="${active}"]`); if (e) e.focus(); }
}
window.addEventListener("beforeunload", () => TL.send({a: "panel_closed", p: P}));
TL.start(() => load());
})();
