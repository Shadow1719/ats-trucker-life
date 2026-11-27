// 0.69: every setting of the app (settings_schema) for v6 / v7. The page is built once per schema / page and then only
// patched every second, so a slider, a typed number or an open select are never overwritten while you use them.
// Each skin styles it with its own CSS (classes sf-*); v7 passes {checklist: true} for the paper look.
const TLSet = (() => {
  const {esc, $, $$} = TL;
  let page = "", built = "", query = "", root = null, opts = {};
  const SLIDER = new Set(["%", "x", "°", "cm"]);
  const CODE = {Tab: "KEY_TAB", Minus: "KEY_HYPHEN", Equal: "KEY_EQUAL", Comma: "KEY_COMMA", Period: "KEY_PERIOD",
    Slash: "KEY_SLASH", Semicolon: "KEY_SEMICOLON", Quote: "KEY_APOSTROPHE", BracketLeft: "KEY_LBRACKET",
    BracketRight: "KEY_RBRACKET", Backslash: "KEY_BACKSLASH", Backquote: "KEY_GRAVE", Insert: "KEY_INSERT",
    Delete: "KEY_DELETE", Home: "KEY_HOME", End: "KEY_END", PageUp: "KEY_PAGEUP", PageDown: "KEY_PAGEDOWN"};
  function spfKey(e) {
    const c = e.code || "";
    if (/^Key[A-Z]$/.test(c)) return "KEY_" + c.slice(3);
    if (/^Digit\d$/.test(c)) return "KEY_" + c.slice(5);
    if (/^Numpad\d$/.test(c)) return "KEY_NUMPAD" + c.slice(6);
    if (/^F([1-9]|1[0-2])$/.test(c)) return "KEY_" + c;
    return CODE[c] || null;
  }
  // 0.74.20: an empty key = deleted (the maintainer: "a key may have no key - you use the function from the ring")
  const keyLabel = v => v ? String(v).replace(/^KEY_/, "").replace("NUMPAD", "Num ") : "—";
  const delBtn = id => `<button class="sf-btn sf-kdel" data-kx="${esc(id)}" title="No key" aria-label="No key">✕</button>`;
  // 0.73.70: the v5 card titles are in capitals; v6 shows them as a sentence, keeping the short names that are acronyms
  const ACR = new Set(["CB", "ATS", "GDC", "HOS", "ELD", "GPS", "AI", "MP", "UI", "NAS", "SPF", "US", "EU", "WX", "DEF", "NWS",
    "EIA", "OK", "PC", "LCD", "RO", "EN", "3D", "TV", "FMOD", "CVSA", "MVR", "CDL", "XP"]);
  const nice = t => t !== t.toUpperCase() || opts.checklist ? t : t.toLowerCase().replace(/[a-z0-9]+/gi, w =>
    ACR.has(w.toUpperCase()) ? w.toUpperCase() : w).replace(/^[a-z]/, c => c.toUpperCase());
  const pct = (v, x) => typeof v === "number" && x.hi > x.lo ? Math.max(0, Math.min(100, (v - x.lo) / (x.hi - x.lo) * 100)).toFixed(1) : 0;
  const fmt = (v, x) => typeof v === "number" ? (x.kind === "int" ? String(Math.round(v)) : String(+v.toFixed(3))) : (v ?? "");

  function send(obj) { TL.send(obj); }
  // 0.76.0: an action that sends something off the PC asks first (Send to Trucker Life support); texts = the schema's
  // <key>_t / _b (lines) / _go / _no
  const ASK = {diag_send: "diag_send"};
  function ask(k, go) {
    const t = x => TL.schemaText(`${k}_${x}`);
    const el = document.createElement("div");
    el.className = "sf-ask";
    el.style.cssText = "position:fixed;inset:0;z-index:80;background:rgba(0,0,0,.55);display:flex;align-items:center;justify-content:center";
    el.innerHTML = `<div role="alertdialog" style="max-width:min(480px,92vw);background:#12161c;color:#eef0f4;border:1px solid rgba(255,255,255,.12);border-radius:14px;padding:16px 18px;box-shadow:0 18px 50px rgba(0,0,0,.5)">
      <div style="font-weight:700;font-size:14px;margin-bottom:8px">${esc(t("t"))}</div>
      ${t("b").split("\n").map(x => `<div style="color:#b7becb;line-height:1.5;font-size:12.5px">${esc(x)}</div>`).join("")}
      <div style="display:flex;gap:8px;justify-content:flex-end;margin-top:14px">
        <button class="sf-btn" data-k="no">${esc(t("no"))}</button><button class="sf-btn go" data-k="go">${esc(t("go"))}</button></div></div>`;
    document.body.appendChild(el);
    el.querySelector('[data-k="no"]').onclick = () => el.remove();
    el.querySelector('[data-k="go"]').onclick = () => { el.remove(); go(); };
  }

  // 0.73.57: a live preview of the ring (as radial.hpp draws it: clockwise from the top, the first one lit)
  function ringSvg(x, ids) {
    const n = ids.length || 1, c = 115, ro = 110, ri = 40, step = 2 * Math.PI / n, name = w =>
      ((n2 => n2.charAt(0).toUpperCase() + n2.slice(1))(((x.choices.find(q => q[0] === w) || [w, w])[1]).split(": ").pop()));
    const pt = (r, a) => `${(c + r * Math.cos(a)).toFixed(1)},${(c + r * Math.sin(a)).toFixed(1)}`;
    let g = `<circle cx="${c}" cy="${c}" r="${ro + 4}" fill="#000"/>`;
    ids.forEach((w, i) => {
      const a0 = i * step - step / 2 - Math.PI / 2 + 0.012, a1 = a0 + step - 0.024, big = step > Math.PI ? 1 : 0, am = (a0 + a1) / 2;
      g += `<path d="M${pt(ri, a0)} L${pt(ro, a0)} A${ro},${ro} 0 ${big} 1 ${pt(ro, a1)} L${pt(ri, a1)} A${ri},${ri} 0 ${big} 0 ${pt(ri, a0)} Z"
              fill="${i ? "#1c1f24" : "#c8901f"}"/>`;
      const [tx, ty] = pt((ri + ro) / 2, am).split(",");
      g += `<text x="${tx}" y="${ty}" fill="#e8e8e8" font-size="${n > 8 ? 8 : 9}" text-anchor="middle" dominant-baseline="middle">${esc(name(w))}</text>`;
    });
    g += `<circle cx="${c}" cy="${c}" r="${ri - 2}" fill="#0e0e10"/>`;
    if (ids.length) g += `<text x="${c}" y="${c}" fill="#f2ad2e" font-size="10" font-weight="bold" text-anchor="middle" dominant-baseline="middle">${esc(name(ids[0]))}</text>`;
    return `<svg width="230" height="230" viewBox="0 0 230 230" style="flex:none">${g}</svg>`;
  }

  // 0.73.56: [[id, shown]] in the player's order (same rules as radial_ui.ring_order)
  function orderRows(x, v) {
    const ids = x.choices.map(c => c[0]);
    if (!Array.isArray(v) || !v.length) return ids.map(w => [w, true]);
    const out = [], seen = new Set();
    v.forEach(s => { s = String(s); const w = s.replace(/^-+/, "");
      if (ids.includes(w) && !seen.has(w)) { seen.add(w); out.push([w, !s.startsWith("-")]); } });
    ids.forEach(w => { if (!seen.has(w)) out.push([w, false]); });
    return out;
  }

  function fieldHtml(f, x, v) {
    const id = `${f.id}|${x.key}`;
    if (x.kind === "bool")
      return `<label class="sf-row sf-bool"><span class="tg ${v ? "on" : ""}" data-b="${esc(id)}"></span><span>${esc(x.label)}</span></label>`;
    let ctl;
    if (x.kind === "choice") {
      ctl = `<select class="sf-sel" data-c="${esc(id)}">${x.choices.map(([cv, cl]) =>
        `<option value='${esc(JSON.stringify(cv))}' ${JSON.stringify(cv) === JSON.stringify(v) ? "selected" : ""}>${esc(cl)}</option>`).join("")}</select>`;
    } else if (x.kind === "int" || x.kind === "num") {
      const rng = SLIDER.has(x.unit) && x.lo !== null && x.hi !== null
        ? `<input type="range" class="sf-rng" data-r="${esc(id)}" min="${x.lo}" max="${x.hi}" step="${x.step}" value="${Number.isFinite(v) ? v : ""}" style="--p:${pct(v, x)}%">` : "";
      ctl = `${rng}<input type="number" class="sf-num" data-n="${esc(id)}" ${x.lo !== null ? `min="${x.lo}"` : ""} ${x.hi !== null ? `max="${x.hi}"` : ""} step="${x.step}" value="${esc(fmt(v, x))}"><span class="sf-unit">${esc(x.unit || "")}</span>`;
    } else if (x.kind === "order") {                 // 0.73.56: the radial rings - tick + up / down per row
      ctl = orderRows(x, v).map(([w, on], i, all) =>
        `<div class="sf-ord"><span class="tg ${on ? "on" : ""}" data-od="${esc(id)}|${i}|t"></span>
         <span>${i + 1}. ${esc(((n => n.charAt(0).toUpperCase() + n.slice(1))(((x.choices.find(c => c[0] === w) || [w, w])[1]).split(": ").pop())))}</span>
         <button class="sf-btn" data-od="${esc(id)}|${i}|u" ${i ? "" : "disabled"}>▲</button>
         <button class="sf-btn" data-od="${esc(id)}|${i}|d" ${i < all.length - 1 ? "" : "disabled"}>▼</button></div>`).join("");
      const shown = orderRows(x, v).filter(r => r[1]).map(r => r[0]);
      return `<div class="sf-row"><span class="sf-lab">${esc(x.label)}</span></div>
        <div style="display:flex;gap:16px;align-items:flex-start"><div class="sf-ordl">${ctl}</div>${ringSvg(x, shown)}</div>`;
    } else if (x.kind === "multi") {                 // 0.74.26: tags to pick (the radio's genres)
      const got = Array.isArray(v) ? v.map(String) : [];
      ctl = x.choices.map(([cv, cl]) => { const n = got.indexOf(String(cv));
        return `<button class="sf-chip ${n >= 0 ? "on" : ""}" data-mu="${esc(id)}|${esc(cv)}">${n >= 0 ? `<b>${n + 1}</b>` : ""}${esc(cl)}</button>`; }).join("");
      return `<div class="sf-row"><span class="sf-lab">${esc(x.label)}</span></div><div class="sf-chips">${ctl}</div>`;
    } else if (x.kind === "spfkey") {
      ctl = `<button class="sf-key" data-k="${esc(id)}">${esc(keyLabel(v))}</button>${delBtn(id)}`;
    } else if (x.kind === "key") {
      ctl = `<input type="text" class="sf-txt" data-t="${esc(id)}" value="${esc(v ?? "")}" placeholder="—">${delBtn(id)}`;
    } else {
      ctl = `<input type="text" class="sf-txt ${x.wide ? "wide" : ""}" data-t="${esc(id)}" value="${esc(v ?? "")}">`;
    }
    return `<div class="sf-row"><span class="sf-lab">${esc(x.label)}</span><span class="sf-ctl">${ctl}</span></div>`;
  }

  function panelHtml(f, sv) {
    const P = (sv.panels || {});
    if (f.panel === "maint") {
      const m = P.maint;
      if (!m) return `<div class="sf-note">${esc(TL.schemaText("maint_unknown"))}</div>`;
      return `<div class="sf-note">${esc(m.truck)}</div>` + m.items.map(it =>
        `<div class="sf-row"><span class="sf-lab">${esc(it.name)} · ${it.since} / ${it.every} mi · ${esc(it.state_text)}</span>
         <button class="sf-btn" data-a="${f.id}|maint_done|${esc(it.item)}">✓${it.cost ? " $" + it.cost : ""}</button></div>`).join("");
    }
    if (f.panel === "loyalty") {
      const l = P.loyalty;
      if (!l) return "";
      return l.rows.map(r => `<div class="sf-row"><span class="sf-lab"><b>${esc(r.chain)}</b>${r.card ? ` · ${esc(r.card.tier)} · ${esc(r.card.text)}` : ""}<br><span class="sf-note">${esc(r.perks)}</span></span>
        ${r.trucks ? `<button class="sf-btn" data-a="${f.id}|${r.card ? "loy_remove" : "loy_join"}|${esc(r.chain)}">${esc(r.card ? l.remove : l.join)}</button>` : ""}</div>`).join("");
    }
    if (f.panel === "modcfg") {                    // 0.74.23.18: every mod's settings in one place (mods_settings.py)
      const M = P.modcfg;
      if (!M || !M.mods) return "";
      if (!M.mods.length) return `<div class="sf-note">${esc(M.t.ms_none)}</div>`;
      const clashes = M.keys.filter(k => k.clash.length).length;
      const ctl = (m, r) => {
        const d = esc(JSON.stringify([f.id, m.id, r.sec, r.key]));
        if (r.kind === "bool") return `<span class="tg ${r.value === "1" ? "on" : ""}" data-mcb="${d}"></span>`;
        if (r.kind === "yesno") return `<select class="sf-sel" data-mcv="${d}">${["yes", "no"].map(o =>
          `<option ${o === r.value ? "selected" : ""}>${o}</option>`).join("")}</select>`;
        return `<input type="${r.kind === "num" ? "number" : "text"}" ${r.kind === "num" ? 'step="any"' : ""} class="${r.kind === "num" ? "sf-num" : "sf-txt"}" data-mcv="${d}" value="${esc(r.value)}">`;
      };
      let h = `<label class="sf-qw"><span class="sf-qi">⌕</span><input class="sf-q" data-mcq placeholder="${esc(M.t.ms_filter)}"></label>`;
      h += `<details class="mc-mod" data-mcd="keys" ${mcOpen.has("keys") ? "open" : ""}><summary><b>${esc(M.t.ms_keys)}</b> · ${M.keys.length}${clashes ? ` · ⚠ ${clashes}` : ""}</summary>`
        + M.keys.map(k => `<div class="sf-row" data-mcs="${esc((k.mod + " " + k.action + " " + k.text).toLowerCase())}"><span class="sf-lab">${esc(k.mod)} · ${esc(k.action)}${k.clash.length ? `<br><span class="sf-note">⚠ ${esc(M.t.ms_clash)} ${esc(k.clash.join(", "))}</span>` : ""}</span><span class="sf-ctl"><b>${esc(k.text)}</b></span></div>`).join("") + `</details>`;
      for (const m of M.mods) {
        let sec = null, body = "";
        for (const r of m.rows) {
          if (r.sec !== sec) { sec = r.sec; if (sec) body += `<div class="sf-row"><b>[${esc(sec)}]</b></div>`; }
          body += `<div class="sf-row" data-mcs="${esc((m.name + " " + r.sec + " " + r.key + " " + r.note).toLowerCase())}"><span class="sf-lab">${esc(r.key)}${r.note ? `<br><span class="sf-note">${esc(r.note)}</span>` : ""}</span><span class="sf-ctl">${ctl(m, r)}</span></div>`;
        }
        h += `<details class="mc-mod" data-mcd="${esc(m.id)}" ${mcOpen.has(m.id) ? "open" : ""}><summary><b>${esc(m.name)}</b> · ${esc(m.file)} · ${esc(M.t.ms_settings_n.replace("{n}", m.rows.length))} · ${esc(m.when)}</summary>`
          + (m.backup ? `<button class="sf-btn" data-a="${f.id}|ms_restore|${esc(m.id)}">${esc(M.t.ms_restore)}</button>` : "") + body + `</details>`;
      }
      return h;
    }
    if (f.panel === "versions") {                  // 0.74.20: pick any version - a downgrade after a broken update
      const vr = P.versions;
      if (!vr) return "";
      return vr.rows.map(r => `<div class="sf-row"><span class="sf-lab"><b>${esc(r.version)}</b> · ${esc(r.date)}${r.current ? " · ✓" : ""}<br>
        <span class="sf-note">${esc(r.notes)}</span></span>
        ${r.current ? "" : `<button class="sf-btn" data-a="${f.id}|upd_pick|${esc(r.version)}">${esc(vr.install)}</button>`}</div>`).join("");
    }
    return `<button class="sf-btn" data-a="${f.id}|classic_panel|">${esc(TL.schemaText("set_classic"))} ↗</button>`;
  }

  const mcOpen = new Set();                        // 0.74.23.18: the Mods settings' open sections, kept across rebuilds
  let mcQuery = "";
  function mcFilter() {
    const w = mcQuery.toLowerCase().split(/\s+/).filter(Boolean);
    $$("[data-mcs]", root).forEach(r => { r.style.display = w.every(x => r.dataset.mcs.includes(x)) ? "" : "none"; });
    if (w.length) $$("[data-mcd]", root).forEach(d => { d.open = true; });
  }

  function featureHtml(f, sv) {
    // 0.73.70: a card per feature - the master switch in its corner, every value at sight (no Advanced folds)
    // 0.74.23.24 (the maintainer: "too cluttered - easy, medium, real and custom"): a gameplay card on Easy / Medium / Real shows
    // no values (only its keys, paths, sounds); Custom shows them all, with "Back to <the last level>"
    const S = TL.schemaData(), vals = sv.v, off = f.on && !vals[f.on];
    const lv = f.lv ? ((sv.flv || {})[f.id] || "real") : null;
    const shown = lv && lv !== "custom" ? f.fields.filter(x => (f.free || []).includes(x.key)) : f.fields;
    const lvBar = lv ? `<span class="sf-level sm">${[...S.levels, ["custom", S.text.lv_custom]].map(([n, l]) =>
      `<button class="sf-lv ${lv === n ? "on" : ""}" data-flv="${esc(f.id + "|" + n)}">${esc(l)}</button>`).join("")}</span>` : "";
    let h = `<div class="sf ${off ? "off" : ""}" data-f="${f.id}">
      <div class="sf-h"><div class="sf-hl"><div class="sf-t">${esc(nice(f.title))}${f.mod ? `<span class="sf-mod">${esc(S.text.set_mod)}</span>` : ""}</div>
      ${f.hint ? `<div class="sf-hint">${esc(f.hint)}</div>` : ""}</div>
      <div class="sf-r">${lvBar}${!lv && (f.on || f.fields.length) ? `<button class="sf-rst" data-rs="${f.id}" title="${esc(S.text.set_restore)}" aria-label="${esc(S.text.set_restore)}">↺</button>` : ""}
      ${f.on ? `<span class="tg sf-sw ${vals[f.on] ? "on" : ""}" data-b="${esc(f.id + "|" + f.on)}" title="${esc(f.on_label)}" role="switch" aria-checked="${vals[f.on] ? "true" : "false"}"></span>` : ""}</div></div>`;
    if (shown.length || f.panel || lv === "custom") {
      h += `<div class="sf-b">` + shown.map(x => fieldHtml(f, x, vals[x.key])).join("");
      if (f.panel) h += `<div class="sf-panel">${panelHtml(f, sv)}</div>`;
      if (lv === "custom") {
        const last = (sv.flast || {})[f.id] || "real", name = (S.levels.find(q => q[0] === last) || [last, last])[1];
        h += `<div class="sf-acts sf-back"><button class="sf-btn" data-flv="${esc(f.id + "|" + last)}">↺ ${esc(S.text.lv_back.replace("{lv}", name))}</button></div>`;
      }
      h += `</div>`;
    }
    if (f.actions.length) h += `<div class="sf-acts">${f.actions.map(([a, l], i) =>
      `<button class="sf-btn ${i === 0 && f.mod ? "go" : ""}" data-a="${f.id}|${a}|">${esc(l)}</button>`).join("")}</div>`;
    if (f.status) h += `<div class="sf-st" data-st="${f.id}">${esc(sv.status[f.id] || "")}</div>`;
    return h + `</div>`;
  }

  function matches(f, q) {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const hay = [f.title, f.hint, f.on_label, f.page, ...(f.tags || []), ...f.fields.map(x => x.label)].join(" ").toLowerCase();
    return words.every(w => hay.includes(w));
  }

  function build(sv) {
    const S = TL.schemaData();
    // 0.73.66: the categories of the v5 window (a list on the left), the old pages only for an old schema
    const cats = S.cats && S.cats.length, pages = cats ? S.cats : S.pages, key = cats ? "cat" : "page";
    const cur = pages.find(p => p.id === page) || pages[0], ord = S.order || {};
    const feats = (query ? S.features.filter(f => matches(f, query)) : S.features.filter(f => f[key] === cur.id))
      .sort((a, b) => (ord[a.id] ?? 999) - (ord[b.id] ?? 999));
    const count = id => S.features.filter(f => f[key] === id).length;
    let h = `<div class="${cats ? "sf-split" : ""}"><nav class="sf-pages ${cats ? "sf-cats" : ""}">
      <div class="sf-navh">${esc(opts.title || "Settings")}</div>${pages.map(p => `<a data-pg="${p.id}" class="${!query && p.id === cur.id ? "on" : ""}" title="${esc(p.desc || "")}"><span>${esc(p.name)}</span><b>${count(p.id)}</b></a>`).join("")}</nav><div class="sf-main-col">
      <div class="sf-top"><label class="sf-qw"><span class="sf-qi">⌕</span><input class="sf-q" placeholder="${esc(S.text.set_search)}" value="${esc(query)}"></label>
      ${query ? `<span class="sf-found">${esc(S.text.set_found.replace("{n}", feats.length))}</span>` : ""}</div>`;
    if (S.features.filter(f => f.lv).length > 1) {   // 0.74.23.24: every gameplay card at once (0.74.26: not for one card)
      // 2026-11-05 (the maintainer: Default + Custom): one button - every card back to Default - or a note when they all are
      const g = sv.glv;
      h += `<div class="sf-level sf-glv" title="${esc(S.text.lv_all_hint)}">${g === "real"
        ? `<span class="sf-note">${esc(S.text.lv_all_default)}</span>`
        : `<button class="sf-lv" data-glv="real">↺ ${esc(S.text.lv_reset_all)}</button>`}</div>`;
    }
    if (!query) {
      h += `<div class="sf-ph"><h2>${esc(cur.name)}</h2>${cur.desc ? `<div class="sf-hint">${esc(cur.desc)}</div>` : ""}</div>`;
    }
    h += feats.length ? feats.map(f => (query ? `<div class="sf-where">${esc((pages.find(p => p.id === f[key]) || {}).name || "")}</div>` : "") + featureHtml(f, sv)).join("")
      : `<div class="sf-note">${esc(S.text.set_nothing)}</div>`;
    h += `</div></div>`;
    root.innerHTML = h;
    wire(sv);
  }

  function wire(sv) {
    const q = $(".sf-q", root);
    q.oninput = () => { query = q.value; built = ""; render(root, TL.lastState(), opts); setTimeout(() => { const n = $(".sf-q", root); n.focus(); n.setSelectionRange(n.value.length, n.value.length); }, 0); };
    $$("[data-pg]", root).forEach(a => a.onclick = () => { page = a.dataset.pg; query = ""; built = ""; render(root, TL.lastState(), opts); });
    $$("[data-lv]", root).forEach(b => b.onclick = () => send({a: "level", page: page || ((TL.schemaData().cats || TL.schemaData().pages)[0] || {}).id, level: b.dataset.lv}));
    $$("[data-flv]", root).forEach(b => b.onclick = () => { const [f, level] = b.dataset.flv.split("|");   // 0.74.24
      send({a: "flevel", f, level}); });
    $$("[data-glv]", root).forEach(b => b.onclick = () => send({a: "glevel", level: b.dataset.glv}));
    $$("[data-b]", root).forEach(e => e.onclick = ev => { ev.preventDefault(); const [f, k] = e.dataset.b.split("|");
      e.classList.toggle("on"); if (e.classList.contains("sf-sw")) e.closest(".sf").classList.toggle("off", !e.classList.contains("on"));
      send({a: "setv", f, key: k, value: e.classList.contains("on")}); });
    $$("[data-c]", root).forEach(e => e.onchange = () => { const [f, k] = e.dataset.c.split("|"); send({a: "setv", f, key: k, value: JSON.parse(e.value)}); });
    $$("[data-r]", root).forEach(e => { const [f, k] = e.dataset.r.split("|");
      e.oninput = () => { const n = e.parentElement.querySelector(".sf-num"); if (n) n.value = e.value;
        e.style.setProperty("--p", pct(Number(e.value), {lo: Number(e.min), hi: Number(e.max)}) + "%");
        clearTimeout(e._t); e._t = setTimeout(() => send({a: "setv", f, key: k, value: Number(e.value)}), 300); }; });
    $$("[data-n]", root).forEach(e => { const [f, k] = e.dataset.n.split("|");
      e.onchange = () => send({a: "setv", f, key: k, value: e.value}); });
    $$("[data-t]", root).forEach(e => { const [f, k] = e.dataset.t.split("|");
      e.onchange = () => send({a: "setv", f, key: k, value: e.value}); });
    $$("[data-od]", root).forEach(e => e.onclick = ev => { ev.preventDefault();
      const [f, k, i, op] = e.dataset.od.split("|"), n = Number(i);
      const feat = TL.schemaData().features.find(x => x.id === f), x = feat && feat.fields.find(y => y.key === k);
      if (!x) return;
      const rows = orderRows(x, TL.lastState().set.v[k]);
      if (op === "t") rows[n][1] = !rows[n][1];
      else { const j = op === "u" ? n - 1 : n + 1; if (j < 0 || j >= rows.length) return; [rows[n], rows[j]] = [rows[j], rows[n]]; }
      const value = rows.map(([w, on]) => on ? w : "-" + w);
      TL.lastState().set.v[k] = value; send({a: "setv", f, key: k, value}); built = ""; render(root, TL.lastState(), opts); });
    $$("[data-mu]", root).forEach(e => e.onclick = ev => { ev.preventDefault();      // 0.74.26: a tag picked / dropped
      const [f, k, ...rest] = e.dataset.mu.split("|"), w = rest.join("|");
      const cur = TL.lastState().set.v[k], got = Array.isArray(cur) ? cur.map(String) : [];
      const value = got.includes(w) ? got.filter(g => g !== w) : got.concat([w]);
      TL.lastState().set.v[k] = value; send({a: "setv", f, key: k, value}); built = ""; render(root, TL.lastState(), opts); });
    $$("[data-k]", root).forEach(e => e.onclick = () => {
      const [f, k] = e.dataset.k.split("|"); e.textContent = "…"; e.classList.add("wait");
      const got = ev => { ev.preventDefault(); document.removeEventListener("keydown", got, true); e.classList.remove("wait");
        if (ev.key === "Escape") { built = ""; return render(root, TL.lastState(), opts); }
        const name = spfKey(ev); if (name) { e.textContent = keyLabel(name); send({a: "setv", f, key: k, value: name}); } };
      document.addEventListener("keydown", got, true); });
    $$("[data-kx]", root).forEach(b => b.onclick = () => {      // 0.74.20: delete the key
      const [f, k] = b.dataset.kx.split("|");
      TL.lastState().set.v[k] = ""; send({a: "setv", f, key: k, value: ""}); built = ""; render(root, TL.lastState(), opts); });
    $$("[data-o]", root).forEach(b => b.onclick = () => { const f = b.dataset.o, open = !TL.lastState().set.open.includes(f);
      TL.lastState().set.open = open ? [...TL.lastState().set.open, f] : TL.lastState().set.open.filter(x => x !== f);
      send({a: "open", f, on: open}); built = ""; render(root, TL.lastState(), opts); });
    $$("[data-rs]", root).forEach(b => b.onclick = () => { send({a: "restore", f: b.dataset.rs}); built = ""; });
    $$("[data-a]", root).forEach(b => b.onclick = () => { const [f, id, arg] = b.dataset.a.split("|");
      if (ASK[id]) ask(ASK[id], () => send({a: "action", f, id, arg: "confirmed"}));
      else send({a: "action", f, id, arg: arg || undefined}); });
    $$("[data-mcb]", root).forEach(e => e.onclick = ev => { ev.preventDefault(); e.classList.toggle("on");
      const [f, m, s, k] = JSON.parse(e.dataset.mcb);
      send({a: "action", f, id: "ms_set", arg: JSON.stringify([m, s, k, e.classList.contains("on") ? "1" : "0"])}); });
    $$("[data-mcv]", root).forEach(e => e.onchange = () => { const [f, m, s, k] = JSON.parse(e.dataset.mcv);
      send({a: "action", f, id: "ms_set", arg: JSON.stringify([m, s, k, e.value])}); });
    $$("[data-mcd]", root).forEach(d => d.ontoggle = () => { if (d.open) mcOpen.add(d.dataset.mcd); else mcOpen.delete(d.dataset.mcd); });
    const mq = $("[data-mcq]", root);
    if (mq) { mq.value = mcQuery; mq.oninput = () => { mcQuery = mq.value; mcFilter(); }; mcFilter(); }
  }

  // every second: only the values that changed, never the element you are using
  function patch(sv) {
    const active = document.activeElement;
    $$("[data-b]", root).forEach(e => { const k = e.dataset.b.split("|")[1]; e.classList.toggle("on", !!sv.v[k]);
      if (e.classList.contains("sf-sw")) { e.setAttribute("aria-checked", sv.v[k] ? "true" : "false"); e.closest(".sf").classList.toggle("off", !sv.v[k]); } });
    $$("[data-c]", root).forEach(e => { if (e === active) return; const k = e.dataset.c.split("|")[1], want = JSON.stringify(sv.v[k]);
      if (e.value !== want) e.value = want; });
    $$("[data-n]", root).forEach(e => { if (e === active) return; const k = e.dataset.n.split("|")[1]; const v = sv.v[k];
      if (typeof v === "number" && Number(e.value) !== v) e.value = String(+v.toFixed(3)); });
    $$("[data-r]", root).forEach(e => { if (e === active || e._t) return; const k = e.dataset.r.split("|")[1]; const v = sv.v[k];
      if (typeof v === "number" && Number(e.value) !== v) { e.value = v; e.style.setProperty("--p", pct(v, {lo: Number(e.min), hi: Number(e.max)}) + "%"); } });
    $$("[data-t]", root).forEach(e => { if (e === active) return; const k = e.dataset.t.split("|")[1];
      if ((sv.v[k] ?? "") !== e.value) e.value = sv.v[k] ?? ""; });
    $$("[data-k]", root).forEach(e => { if (e.classList.contains("wait")) return; const k = e.dataset.k.split("|")[1]; e.textContent = keyLabel(sv.v[k]); });
    $$("[data-st]", root).forEach(e => { const t = sv.status[e.dataset.st] || ""; if (e.textContent !== t) e.textContent = t; });
    $$("[data-lv]", root).forEach(b => b.classList.toggle("on", (sv.levels || {})[page || ((TL.schemaData().cats || [])[0] || {}).id] === b.dataset.lv));
  }

  function render(el, s, o) {
    if (!el || !s || !s.set || !TL.schemaData()) return;
    root = el; opts = o || {};
    // 0.74.23.24: a card's level shows / hides its values - drawn again when a level changes
    const sv = s.set, sig = JSON.stringify([TL.schemaRev(), page, query, sv.open, JSON.stringify(sv.panels || {}),
      JSON.stringify(sv.flv || {}), sv.glv || ""]);
    if (sig !== built || !root.firstChild) { built = sig; build(sv); } else patch(sv);
  }
  function open(fid) {
    const f = (TL.schemaData()?.features || []).find(x => x.id === fid); if (!f) return;
    page = (TL.schemaData().cats || []).length ? f.cat : f.page; query = ""; built = "";
    const st = TL.lastState(); if (st && !st.set.open.includes(fid)) { st.set.open.push(fid); send({a: "open", f: fid, on: true}); }
  }
  return {render, open, setPage: p => { page = p; built = ""; }, _fieldHtml: fieldHtml};   // _fieldHtml: the tests
})();
