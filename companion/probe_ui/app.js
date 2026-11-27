"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (cents) => "$" + (cents / 100).toFixed(2);
let TOKEN = "", RULES = null, TRUCK = null;

const TRIGGERS = { sleep: "Somn", refuel: "Alimentare", time_skip: "Salt de timp", "job.delivered": "Livrare",
  "job.cancelled": "Cursă anulată", "player.fined": "Amendă", "player.tollgate.paid": "Taxă de drum",
  "player.use.ferry": "Feribot", "player.use.train": "Tren" };
const VARS = { "truck.cab": "cabina", "event.delivery.time": "durata cursei (minute)", "sleep.minutes": "durata somnului (minute)",
  "refuel.liters": "litri alimentați", "event.revenue": "venitul cursei", "event.pay.amount": "suma plătită" };
const CABS = { daycab: "Daycab (fără pat)", small_sleeper: "Cabină cu pat mică/medie", big_sleeper: "Cabină cu pat mare", unknown: "Necunoscută" };
const OPS = { eq: "este", ne: "nu este", gt: "peste", gte: "cel puțin", lt: "sub", lte: "cel mult", in: "este una din", exists: "există" };

async function api(path, body) {
  const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json", "X-ADE-Token": TOKEN }, body: JSON.stringify(body) };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({ error: "Răspuns invalid de la program." }));
  if (!r.ok) throw new Error(data.error || ("Eroare " + r.status));
  return data;
}
function note(el, kind, html) { $(el).innerHTML = `<div class="note ${kind}">${html}</div>`; }

/* ---------- tabs ---------- */
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
  document.querySelectorAll("main section").forEach((s) => (s.hidden = s.id !== "tab-" + b.dataset.tab));
  if (b.dataset.tab === "prices") loadRules();
  if (b.dataset.tab === "pending") loadPending();
  if (b.dataset.tab === "apply") loadSaves();
}));

/* ---------- live ---------- */
function gameClock(min) {
  if (typeof min !== "number") return "–";
  const days = ["Luni", "Marți", "Miercuri", "Joi", "Vineri", "Sâmbătă", "Duminică"];
  const d = Math.floor(min / 1440) % 7, h = Math.floor((min % 1440) / 60), m = min % 60;
  return `${days[d]} ${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
}
async function poll() {
  try {
    const s = await api("/api/state");
    const d = s.data || {};
    $("dot").className = "dot" + (s.connected ? " on" : "");
    $("conn").textContent = s.connected ? "Conectat la ATS" : "ATS nu e conectat";
    TRUCK = d["truck.id"] || TRUCK;
    $("headline").textContent = d["truck.brand"] ? `${d["truck.brand"]} ${d["truck.name"] || ""}` : "Pornește ATS ca să vezi camionul.";
    $("f-time").textContent = gameClock(d["game.time"]);
    $("f-fuel").textContent = typeof d["truck.fuel.amount"] === "number" ? Math.round(d["truck.fuel.amount"]) + " l" : "–";
    const rest = d["rest.stop"];
    $("f-rest").textContent = typeof rest === "number" ? `${Math.floor(rest / 60)} h ${rest % 60} min` : "–";
    $("f-intents").textContent = s.intents_added || 0;
    const rows = (s.rules || []).slice().reverse().slice(0, 15).map((r) => {
      const sum = (r.transactions || []).reduce((a, t) => a + t.amount_cents, 0);
      const what = r.transactions && r.transactions.length ? r.transactions.map((t) => t.reason.split(" (")[0]).join(", ")
        : (r.skipped && r.skipped.length ? "nimic (șansa nu a ieșit)" : "nimic");
      return `<tr><td>${esc(TRIGGERS[r.trigger] || r.trigger)}</td><td>${esc(what)}</td><td class="num">${sum ? money(sum) : "–"}</td></tr>`;
    });
    if (rows.length) $("events").innerHTML = rows.join("");
  } catch (e) {
    $("dot").className = "dot"; $("conn").textContent = "Programul nu răspunde";
  }
}

/* ---------- prices ---------- */
function describe(c) {
  if (!c) return "mereu";
  if (c.all) return c.all.map(describe).join(" și ") || "mereu";
  if (c.any) return c.any.map(describe).join(" sau ");
  if (c.not) return "nu (" + describe(c.not) + ")";
  const op = Object.keys(c).find((k) => k !== "var");
  let v = c[op];
  if (c.var === "truck.cab") v = Array.isArray(v) ? v.map((x) => CABS[x] || x).join(", ") : (CABS[v] || v);
  else if (Array.isArray(v)) v = v.join(", ");
  return `${VARS[c.var] || c.var} ${OPS[op] || op} ${v}`;
}
function numericLeaves(c, out = []) {
  if (!c) return out;
  (c.all || c.any || []).forEach((x) => numericLeaves(x, out));
  if (c.not) numericLeaves(c.not, out);
  const op = Object.keys(c).find((k) => ["gt", "gte", "lt", "lte"].includes(k));
  if (op) out.push({ leaf: c, op });
  return out;
}
function chargeEditor(ch, path) {
  const c = ch.charge;
  const range = c.amount === undefined;
  const f = (name, val, step = "1") => `<label>${name}<input type="number" min="0" step="${step}" data-path="${path}" data-key="${name}" value="${esc(val)}"></label>`;
  return `<div class="charge">
    <label>Nume<input data-path="${path}" data-key="label" value="${esc(c.label || c.category)}"></label>
    ${range ? f("min", c.min, "0.5") + f("max", c.max, "0.5") : f("amount", c.amount, "0.5")}
    ${f("chance", Math.round((c.chance ?? 1) * 100))}
  </div>`;
}
function renderRules() {
  const cabs = RULES.cabs = RULES.cabs || {};
  cabs.by_truck_id = cabs.by_truck_id || {};
  const truckIds = new Set(Object.keys(cabs.by_truck_id));
  if (TRUCK) truckIds.add(TRUCK);
  $("cab").innerHTML = truckIds.size
    ? "<h2>Camioanele mele</h2>" + [...truckIds].map((id) => `<label class="wide">${esc(id)}${id === TRUCK ? " (acum)" : ""}
        <select data-truck="${esc(id)}">${Object.entries(CABS).map(([k, v]) =>
          `<option value="${k}" ${(cabs.by_truck_id[id] || "unknown") === k ? "selected" : ""}>${v}</option>`).join("")}</select></label>`).join("")
    : `<p class="hint">Pornește ATS ca să poți seta tipul cabinei pentru camionul tău.</p>`;
  $("rules").innerHTML = RULES.rules.map((r, i) => {
    const on = r.enabled !== false;
    const branch = (b, name) => {
      if (!r[b]) return "";
      const list = Array.isArray(r[b]) ? r[b] : [r[b]];
      return `<div class="branch">${name}</div>` + list.map((ch, j) => chargeEditor(ch, `${i}.${b}.${j}`)).join("");
    };
    const thresholds = numericLeaves(r.if).map((x, k) =>
      `<label>${esc(VARS[x.leaf.var] || x.leaf.var)} ${OPS[x.op]}<input type="number" min="0" data-rule="${i}" data-leaf="${k}" value="${esc(x.leaf[x.op])}"></label>`).join("");
    return `<div class="rule ${on ? "" : "off"}">
      <div class="title">${esc(TRIGGERS[[].concat(r.on)[0]] || r.on)}: ${esc(r.description || r.id)}</div>
      <div class="when">Condiție: ${esc(describe(r.if))}</div>
      <label class="inline"><input type="checkbox" data-enable="${i}" ${on ? "checked" : ""}> Activă</label>
      ${thresholds ? `<div class="charge">${thresholds}</div>` : ""}
      ${branch("then", r.else ? "Dacă da" : "Cost")}${branch("else", "Altfel")}
    </div>`;
  }).join("");
}
async function loadRules() {
  try { RULES = await api("/api/rules"); renderRules(); $("rules-msg").innerHTML = ""; }
  catch (e) { note("rules-msg", "err", esc(e.message)); }
}
function collectRules() {
  const R = JSON.parse(JSON.stringify(RULES));
  document.querySelectorAll("[data-truck]").forEach((s) => {
    if (s.value === "unknown") delete R.cabs.by_truck_id[s.dataset.truck]; else R.cabs.by_truck_id[s.dataset.truck] = s.value;
  });
  document.querySelectorAll("[data-enable]").forEach((c) => { R.rules[+c.dataset.enable].enabled = c.checked; });
  document.querySelectorAll("[data-leaf]").forEach((inp) => {
    const x = numericLeaves(R.rules[+inp.dataset.rule].if)[+inp.dataset.leaf];
    x.leaf[x.op] = Number(inp.value);
  });
  document.querySelectorAll("[data-path]").forEach((inp) => {
    const [i, b, j] = inp.dataset.path.split(".");
    const list = Array.isArray(R.rules[+i][b]) ? R.rules[+i][b] : [R.rules[+i][b]];
    const c = list[+j].charge, k = inp.dataset.key;
    if (k === "label") c.label = inp.value.trim();
    else if (k === "chance") c.chance = Math.min(100, Math.max(0, Number(inp.value))) / 100;
    else c[k] = Number(inp.value);
    if (!Array.isArray(R.rules[+i][b])) R.rules[+i][b] = list[0];
  });
  return R;
}
$("save-rules").addEventListener("click", async () => {
  const btn = $("save-rules"); btn.disabled = true;
  try { await api("/api/rules", { rules: collectRules() }); await loadRules(); note("rules-msg", "ok", "Prețurile au fost salvate și se folosesc de acum."); }
  catch (e) { note("rules-msg", "err", "Nu am salvat: " + esc(e.message)); }
  finally { btn.disabled = false; }
});

/* ---------- pending ---------- */
async function loadPending() {
  try {
    const p = await api("/api/pending");
    $("pending-total").textContent = p.count ? `${money(p.total_cents)} în ${p.count} cheltuieli` : "Nicio cheltuială în așteptare";
    $("pending").innerHTML = p.items.map((t) => `<tr><td>${esc(gameClock(t.game_time))}</td><td>${esc(t.reason.split(" (")[0])}</td><td class="num">${money(t.amount_cents)}</td></tr>`).join("");
  } catch (e) { $("pending-total").textContent = e.message; }
}

/* ---------- apply ---------- */
async function loadSaves() {
  try {
    const s = await api("/api/saves");
    $("saves").innerHTML = s.saves.map((x) => `<option value="${esc(x.save)}">${esc(x.name)}  –  ${esc(x.modified.replace("T", " "))}${x.cloud ? "  (Steam Cloud)" : ""}</option>`).join("");
  } catch (e) { note("apply-msg", "err", esc(e.message)); }
}
async function runApply(dry) {
  const save = $("saves").value;
  if (!save) return note("apply-msg", "err", "Alege un save.");
  if (!dry && !confirm("Aplic cheltuielile pe save-ul ales? ATS trebuie să fie închis.")) return;
  ["simulate", "apply"].forEach((id) => ($(id).disabled = true));
  note("apply-msg", "warn", "Lucrez… (poate dura până la un minut)");
  try {
    const r = await api("/api/apply", { save, dry_run: dry });
    const txt = {
      nothing_pending: `Nu ai cheltuieli de aplicat. Save-ul are $${r.money_before}.`,
      below_one_dollar: "Totul e sub un dolar; aștept să se adune mai mult.",
      dry_run: `Simulare: se scad $${r.amount_dollars}. Bani: $${r.money_before} → $${r.money_after}.`,
      charged: `Gata: s-au scăzut $${r.amount_dollars}. Bani: $${r.money_before} → $${r.money_after}. Încarcă save-ul în ATS.`,
      confirmed_from_journal: "Aplicarea anterioară fusese deja făcută; am actualizat lista.",
    }[r.status] || r.detail;
    note("apply-msg", r.status === "charged" || r.status === "dry_run" ? "ok" : "warn", esc(txt));
    loadPending();
  } catch (e) { note("apply-msg", "err", esc(e.message)); }
  finally { ["simulate", "apply"].forEach((id) => ($(id).disabled = false)); }
}
$("simulate").addEventListener("click", () => runApply(true));
$("apply").addEventListener("click", () => runApply(false));
$("reload-saves").addEventListener("click", loadSaves);

(async () => {
  try { TOKEN = (await api("/api/config")).token; } catch (e) { /* observe-only mode */ }
  poll(); setInterval(poll, 1000);
})();
