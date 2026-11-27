"""0.74.23.18: the Mods menu (the maintainer 2026-10-29: "a menu with all the keys and options of the mods - one key that
controls everything"; "every interaction with the 3rd-party mods / DLLs from our app, with our radials - except what
floats in the world, press F to ..."). One key, held (Settings > Mods menu; default Home): a ring with a category per
installed mod and its actions inside, each with the key it presses written under it.

The keys are read from THEIR own files when the ring opens, so a key they change in their own menus follows by itself:
the Zeemods framework's <Hotkeys> (ZeemodsAudioFramework.xml), MotionCab's SPF keybind. A pick = the app presses that
key for the game (hotkey.send_key) - nothing of theirs is read or changed beyond those files."""
from __future__ import annotations

import re

from . import zaf_cfg

_FKEY = re.compile(r"^0x(7[0-9a-f]|8[0-7])$")


def key_text(combo: str) -> str:
    """'ctrl+shift+0x78' -> 'Ctrl+Shift+F9' for the line under a wedge."""
    out = []
    for p in (combo or "").split("+"):
        if p in ("ctrl", "shift", "alt"):
            out.append(p.capitalize())
        elif _FKEY.match(p):
            out.append(f"F{int(p, 16) - 0x6F}")
        elif p.startswith("0x"):
            v = int(p, 16)
            out.append(chr(v) if 0x30 <= v <= 0x5A else {0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".", 0xBF: "/",
                                                        0xC0: "`", 0x60: "Num 0"}.get(v, p))
        elif p.startswith("numpad"):
            out.append("Num " + p[6:])
        else:
            out.append(p.upper() if len(p) == 1 else p.capitalize())
    return "+".join(out)


def _combo(mods, vk: int) -> str:
    return "+".join([m for m in ("ctrl", "shift", "alt") if m in mods] + [f"0x{vk:02x}"])


def zaf_entries(xml_text: str) -> list:
    """[(id, combo)] from the Zeemods framework's <Hotkeys>."""
    out = []
    for action, key in zaf_cfg.hotkeys(xml_text or "").items():
        c = zaf_cfg.combo(key)
        if c:
            out.append((f"zaf_{action}", _combo(*c)))
    return out


class ModsMenuMixin:
    """Rows for the ring (radial_ui._radial_key with menu "mods") and what a pick does."""

    def _mm_entries(self) -> list:
        """[(category, id, combo)] for what is installed now."""
        plugins = self._mods_plugins() if hasattr(self, "_mods_plugins") else None
        out = []
        xml = zaf_cfg.find(plugins)
        if xml is not None:
            try:
                out += [("zaf", i, k) for i, k in zaf_entries(xml.read_text(encoding="utf-8", errors="replace"))]
            except OSError:
                pass
        mc = self._motioncab_seat_key() if hasattr(self, "_motioncab_seat_key") else None
        if mc:
            out.append(("mc", "mc_seat", mc))
        return out

    def _mods_menu_rows(self) -> list:
        """[(id, label, sub, ok, parent, flags)]: a category row per installed mod, its actions inside (two levels);
        one mod only = its actions flat."""
        entries = self._mm_entries()
        cats = list(dict.fromkeys(c for c, _, _ in entries))
        out = []
        for c in cats:
            items = [(i, k) for cc, i, k in entries if cc == c]
            parent = f"cat:mm_{c}" if len(cats) > 1 else ""
            if parent:
                out.append((parent, self.t("mm_cat_" + c), self.t("rcat_n", n=len(items)), True, "", "c"))
            for i, k in items:
                label = self.t("mm_" + i)
                if label == "mm_" + i:                       # a key we have no name for yet: its own name
                    label = i.split("_", 1)[1].replace("_", " ").capitalize()
                out.append((i, label, key_text(k), True, parent, ""))
        if out:                                              # option 3: the rest of their settings is in the app
            out.append(("mm_all_settings", self.t("mm_all_settings"), self.t("mm_all_settings_sub"), True, "", ""))
        return out

    def _mods_menu_act(self, pick: str) -> bool:
        from .hotkey import send_key
        if pick == "mm_all_settings":                        # Trucker Life's window in front: Settings > Mods
            from .instance import focus_running
            self._log("Mods menu: all mod settings -> the app's window")
            return bool(focus_running())
        rows = {r[0]: r for r in self._mods_menu_rows()}
        row = rows.get(pick)
        if not row or not row[3]:
            return False
        combo = next((k for _, i, k in self._mm_entries() if i == pick), "")
        if not combo:
            return False
        self._log(f"Mods menu: {pick} ({key_text(combo)})")
        return send_key(combo)
