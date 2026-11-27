"""2026-11-03 (the maintainer: "no logic in not being able to buy a truck or travel to another city" - the Unlocked Profile idea,
done on the player's own profile): the Open world free addon. One button marks every city of the profile's world as
visited (its garage can be bought, its companies show on the map) and every truck dealer as found. Roads and
viewpoints stay to be discovered (the maintainer: "that is the charm"); skills are not touched (they are being redesigned).

The newest save of the profile played last is edited (save_unlocks.py: backup first, atomic write, re-read check),
only with ATS closed and never with an active delivery. A binary save cannot be edited: the game is switched to text
saves (save_format.py) and the player saves once more."""
from __future__ import annotations

from pathlib import Path

WHICH = ("visited_cities", "unlocked_dealers")


def newest_save(ats_dir: Path) -> tuple[dict, Path] | None:
    """(the profile played last, its newest game.sii) or None."""
    from .game_calendar import active_profile
    prof = active_profile(Path(ats_dir))
    if prof is None:
        return None
    saves = sorted(Path(prof["path"]).glob("save/*/game.sii"), key=lambda p: p.stat().st_mtime, reverse=True)
    return (prof, saves[0]) if saves else None


class OpenWorldMixin:
    def _act_open_world(self, fid, action, arg):
        if action not in ("opow_preview", "opow_apply"):
            return False
        from . import city_table, save_format, save_unlocks, updater
        from .save_editor_functional.parser import SaveEditorError
        status = lambda text: self.feature_status("open_world", text)       # noqa: E731
        if updater.ats_running():
            status(self.t("web_ats_running"))
            return True
        ats = getattr(getattr(self, "api", None), "ats_dir", None)
        found = newest_save(ats) if ats is not None else None
        if found is None:
            status(self.t("opow_nosave"))
            return True
        prof, game = found
        where = self.t("opow_where", profile=prof["name"], slot=game.parent.name)
        cities = city_table.load(self.data_dir) or None
        try:
            if action == "opow_apply":
                r = save_unlocks.write_unlocks(game, WHICH, cities)
                self._log(f"Open world: {prof['name']}/{game.parent.name}: {r['before']} -> {r['after']}")
                status(self.t("opow_done", where=where, c=r["after"]["visited_cities"] - r["before"]["visited_cities"],
                              d=r["after"]["unlocked_dealers"] - r["before"]["unlocked_dealers"]))
            else:
                p = save_unlocks.unlock_preview(game, cities)
                status(self.t("opow_preview_text", where=where,
                              c0=p["visited_cities"]["now"], c1=p["visited_cities"]["available"],
                              d0=p["unlocked_dealers"]["now"], d1=p["unlocked_dealers"]["available"])
                       + (" " + self.t("opow_busy") if p["active_jobs"] else ""))
        except SaveEditorError as e:
            if "g_save_format" in str(e):                # the game's binary save: switch to text saves
                save_format.ensure_text(Path(ats))
                status(self.t("opow_binary"))
            elif "active delivery" in str(e):
                status(self.t("opow_busy"))
            else:
                status(str(e))
            self._log(f"Open world: {type(e).__name__}: {e}")
        except OSError as e:
            status(str(e))
            self._log(f"Open world: {type(e).__name__}: {e}")
        return True

    ACTION_HANDLERS = ((1610, "_act_open_world"),)


def cards() -> list:
    from .settings_schema import B, Feature, N
    return [(6, Feature("open_world", "general", "opow_card", "opow_hint",
                        actions=(("opow_preview", "opow_preview"), ("opow_apply", "opow_apply")), status=True,
                        tags=("unlock", "cities", "dealers", "garages", "open world", "save"))),
            # dev 2026-11-07 (LAB): the ADR classes only through a course at a recruitment agency (adr_course_ui.py)
            (7, Feature("adr_course", "general", "adr_card", "adr_card_hint", on="s.adr_course", on_label="adr_c_on",
                        fields=(B("s.adr_hint", "adr_c_hint"), N("s.adr_fee", "adr_n_fee", 0, 5000, 25, "$"),
                                N("s.adr_hours", "adr_n_hours", 0.5, 24, 0.5, "h")),
                        tags=("adr", "hazmat", "skills", "course", "exam", "agency", "school")))]
