"""A static preview of the web Settings page (v6 look) with the real schema and sample values - to look at the card
levels (0.74.23.24) without starting the app. Writes <out>/settings_preview.html (+ json); open it in a browser.

    py -3 tools/preview/settings_preview.py <out dir> [category] [custom card id]
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from companion import feature_levels as fl  # noqa: E402
from companion import i18n, ui_state  # noqa: E402
from companion.test_feature_levels import Settings, Store  # noqa: E402

WEB = ROOT / "companion" / "web"


class App:
    def __init__(self):
        self.settings = Settings({"debug_menu": False, "scope_lab": True})   # the lab cards shown too

    def t(self, name, **kw):
        return i18n.tr(name, "en", **kw)


def main(argv: list[str]) -> None:
    out = Path(argv[0])
    out.mkdir(parents=True, exist_ok=True)
    cat = argv[1] if len(argv) > 1 else "cb"
    custom = argv[2] if len(argv) > 2 else "cb_rage"
    app, store = App(), Store()
    schema = ui_state.schema(app)
    fl.first_run(app.settings, store)
    if custom:
        f = next(f for f in fl.cards() if f.id == custom)
        fl.set_level(app.settings, store, f, "custom")
    flv = {f.id: fl.level_of(app.settings, store, f) for f in fl.cards()}
    seen = set(flv.values())
    state = {"set": {"v": dict(store.values), "status": {}, "open": [], "levels": {}, "panels": {},
                     "flv": flv, "flast": {f.id: fl.last_of(app.settings, f) for f in fl.cards()},
                     "glv": seen.pop() if len(seen) == 1 else None}}
    shim = """
const TL = (() => {
  const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
  const $ = (q, r) => (r || document).querySelector(q), $$ = (q, r) => [...(r || document).querySelectorAll(q)];
  return {esc, $, $$, send: o => console.log("send", JSON.stringify(o)), schemaData: () => SCHEMA, schemaRev: () => "1",
          lastState: () => STATE, schemaText: k => (SCHEMA.text || {})[k] || k};
})();"""
    css = (WEB / "v6" / "v6.css").read_text(encoding="utf-8") + (WEB / "common" / "settings.css").read_text(encoding="utf-8")
    js = (WEB / "common" / "settings.js").read_text(encoding="utf-8")
    html = f"""<!doctype html><html><head><meta charset="utf-8"><title>Settings preview</title>
<style>{css}</style><style>body{{margin:0;padding:24px}}</style></head><body>
<section data-page="settings" class="page on" style="display:block"><div id="s_main" class="sfwrap"></div></section>
<script>const SCHEMA = {json.dumps(schema)}; const STATE = {json.dumps(state)};</script>
<script>{shim}</script><script>{js}</script>
<script>TLSet.setPage({json.dumps(cat)}); TLSet.render(document.getElementById("s_main"), STATE, {{title: "Settings"}});</script>
</body></html>"""
    (out / "settings_preview.html").write_text(html, encoding="utf-8")
    print((out / "settings_preview.html").as_uri())


if __name__ == "__main__":
    main(sys.argv[1:])
