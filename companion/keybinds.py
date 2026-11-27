"""0.54: the in-game keys of Trucker Life Core (SPFProbe before 0.74.24), read from and written to SPF's own settings
file (<ATS>/bin/win_x64/plugins/spfPlugins/TruckerLifeCore/config/settings.json, "keybinds"). The game must be closed when writing:
SPF reads the file at start and writes it back on exit. Same file the SPF menu > Keybinds edits."""
from __future__ import annotations

import json
from pathlib import Path

# (SPF group, action, default key, i18n label); the order is the order shown
ACTIONS = (
    ("CB", "report_police", "KEY_4", "kb_police"),
    ("CB", "report_accident", "KEY_5", "kb_accident"),
    ("CB", "report_roadwork", "KEY_6", "kb_roadwork"),
    ("CB", "report_traffic", "KEY_7", "kb_traffic"),
    ("CB", "report_debris", "KEY_8", "kb_debris"),
    ("CB", "report_weather", "KEY_9", "kb_weather"),
    ("Phone", "toggle", "KEY_TAB", "kb_phone"),           # 0.63.5 (probe 0.6.3): Tab, "<" back, ">" next
    ("Phone", "prev", "KEY_COMMA", "kb_phone_prev"),
    ("Phone", "next", "KEY_PERIOD", "kb_phone_next"),
    ("Scale", "weigh", "KEY_BACKSLASH", "kb_weigh"),     # 0.73.34: backslash (the maintainer: = is the radio volume up)
)
PLUGIN = "TruckerLifeCore"            # 0.74.24 (core_names.CORE); the old "SPFProbe.<group>" keys are still read
LEGACY_PLUGIN = "SPFProbe"
_SPECIAL = {"KEY_TAB": "Tab", "KEY_HYPHEN": "-", "KEY_EQUAL": "=", "KEY_COMMA": ",", "KEY_PERIOD": ".", "KEY_SLASH": "/",
            "KEY_SEMICOLON": ";", "KEY_APOSTROPHE": "'", "KEY_LBRACKET": "[", "KEY_RBRACKET": "]", "KEY_BACKSLASH": "\\",
            "KEY_GRAVE": "`", "KEY_INSERT": "Ins", "KEY_DELETE": "Del", "KEY_HOME": "Home", "KEY_END": "End",
            "KEY_PAGEUP": "PgUp", "KEY_PAGEDOWN": "PgDn"}
# keys offered in the app (the SPF menu knows more, e.g. wheel buttons - a key set there is shown as it is)
CHOICES = ([f"KEY_{i}" for i in range(10)] + [f"KEY_{c}" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"]
           + [f"KEY_F{i}" for i in range(1, 13)] + [f"KEY_NUMPAD{i}" for i in range(10)] + list(_SPECIAL))


def label(key: str | None) -> str:
    """KEY_HYPHEN -> '-', KEY_NUMPAD4 -> 'Num 4', KEY_F5 -> 'F5', a wheel button -> its own name."""
    if not key:
        return "-"
    if key in _SPECIAL:
        return _SPECIAL[key]
    if key.startswith("KEY_NUMPAD"):
        return "Num " + key[10:]
    return key[4:] if key.startswith("KEY_") else key


def settings_path(probe_dir: Path | None) -> Path | None:
    return Path(probe_dir) / "config" / "settings.json" if probe_dir else None


def read(path: Path | None) -> dict[tuple[str, str], str]:
    """Current key of every action (the default when the file has none)."""
    keys = {(g, a): k for g, a, k, _ in ACTIONS}
    try:
        kb = json.loads(Path(path).read_text(encoding="utf-8")).get("keybinds") or {}
    except (OSError, ValueError, TypeError):
        return keys
    for g, a, _k, _l in ACTIONS:
        binds = ((kb.get(f"{PLUGIN}.{g}") or kb.get(f"{LEGACY_PLUGIN}.{g}") or {}).get(a) or {}).get("bindings") or []
        if binds:
            keys[(g, a)] = binds[0].get("key") or ""         # 0.74.20: "" = deleted on purpose (no key)
    return keys


def conflicts(keys: dict) -> set[str]:
    seen, dup = {}, set()
    for k in keys.values():
        if not k:
            continue                                         # no key is never a clash
        dup.add(k) if k in seen else seen.setdefault(k, 1)
    return dup


def write(path: Path, keys: dict) -> None:
    """Put the keys into SPF's settings (other settings and extra bindings kept). ATS must be closed."""
    p = Path(path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    kb = data.setdefault("keybinds", {})
    for k in [k for k in kb if k.startswith(LEGACY_PLUGIN + ".")]:   # 0.74.24: old groups renamed, bindings kept
        kb.setdefault(PLUGIN + k[len(LEGACY_PLUGIN):], kb[k])
        del kb[k]
    for (g, a), key in keys.items():
        act = kb.setdefault(f"{PLUGIN}.{g}", {}).setdefault(a, {})
        binds = act.setdefault("bindings", [])
        if binds:
            binds[0]["key"] = key
            binds[0]["consume"] = "manual"          # 0.73.91: blocked from the game only while driving (the probe)
        else:
            binds.append({"type": "keyboard", "key": key, "consume": "manual", "behavior": "toggle",
                          "press_type": "short", "press_threshold_ms": 500})
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=4), encoding="utf-8")
    tmp.replace(p)
