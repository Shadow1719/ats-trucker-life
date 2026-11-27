// 0.74.25.29: the Dev Tools window - only the debug cards (the app sends their schema for ?dev=1). Same cards, same
// buttons as Settings used to show; the app runs them.
(() => {
const {$, t} = TL;
let shown = 0;
function toast(s) {
  const m = (s.messages || []).filter(x => x.at > shown).pop(); if (!m) return;
  shown = m.at; const el = $("#toast"); el.textContent = m.text; el.style.borderColor = m.style === "bad" ? "var(--hot)" : m.style === "good" ? "var(--go)" : "";
  el.classList.add("on"); clearTimeout(el._t); el._t = setTimeout(() => el.classList.remove("on"), 4500);
}
TL.start(s => {
  document.documentElement.lang = s.lang;
  $("#offline").textContent = t("offline");
  const L = $("#live"); L.className = "live" + (s.game.connected ? (s.game.mp ? " mp" : " on") : "");
  L.lastChild.textContent = s.game.connected ? (s.game.mp ? t("mp") : `${t("live")} · ${t("single")}`) : t("nogame");
  toast(s);
  TLSet.render($("#s_main"), s, {title: "Dev Tools"});
});
})();
