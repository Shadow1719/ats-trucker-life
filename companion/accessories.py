"""Map truck accessories (from the save) to consumable "supply" tags.

The save lists accessories as "<slot>/<name>" (e.g. "cup_holder/coffee_cup").
The default tags use real ATS 1.60 interior item names, taken from the game's
own definitions (``cabin_catalog.json`` -> ``interior_items``). A pattern
matches the item name or the whole "<slot>/<name>"; ``*`` and ``?`` work as
wildcards ("chewing_gum_*", "set_cuphold/*"). The mapping lives in
<data>/accessory_tags.json (written on first run) so it can be edited without
code changes. Each tag becomes a rule variable acc.<tag>.
"""
from __future__ import annotations

import json
from fnmatch import fnmatchcase
from pathlib import Path

from .ui_util import atomic_write_json

DEFAULT_TAGS = {
    "coffee": ["coffee_cup", "cup", "cup_ats", "cup_ats_black", "cup_gy", "cup_scs", "cup_xmas_20", "mug",
               "mug_gy", "owl_mug", "x25_mug", "jcb_mug", "jcb_thermos", "kr_mug", "mich_cup", "set_cuphold/*",
               "*cup_rulf", "hxcup_10avd"],
    # 0.55.5: bottle_sixpack is a case of WATER bottles (playtest); scbeetc_rulf = sandwich + can (RaudUlfur's)
    "water": ["bottle", "mich_bottle", "bottle_sixpack"],
    "soda": ["can", "cans", "can_pack", "can_sixpack", "kw_cancooler", "coolbox",
             "beastrr_rulf", "mezero_rulf", "meausie_rulf", "scbeetc_rulf"],
    "snacks": ["burger", "stack_of_burgers", "chocobox", "x23_choco", "x24_chocobox", "id_crisps", "cornflakes",
               "instant_lunch", "instant_lunch_box", "lunchbox", "lbox_farm", "mints_gy", "mints_pepper",
               "mints_spear", "chewing_gum_*", "don*_rulf", "cherryp_rulf", "hxcake_10avd", "scbeetc_rulf"],
    "toiletries": ["papertowel", "laundry_box"],
    "air_freshener": ["air_freshener", "air_freshener_eagle", "airfreshener_gy", "fragrance.dlc_michelin",
                      "fragrance_tag_*", "kw_fresh1", "kw_fresh2", "kr_fresh", "id_freshen", "mich_frag02",
                      "smelling_sack", "afreshc_rulf"],
    "reading": ["book", "magazines", "magazines2", "map", "notebook", "notebook_gy", "jcb_notebook", "mich_nbook"],
    "first_aid": ["gfakit_rulf", "rfakit_rulf"],
    "pet": ["cat_*"],
    # the base game (1.60) and the mods checked have no CB item; these catch the usual mod names
    "cb": ["cb", "cb_*", "*_cb", "*cb_radio*", "*cbradio*", "cb/*", "*antenna*"],
}

# Defaults shipped by earlier versions. A file still holding exactly one of
# these was never edited by the user, so it is upgraded to DEFAULT_TAGS.
LEGACY_DEFAULT_TAGS = {   # up to 0.12.x: substring patterns ("can" also matched "x22_candle")
    "coffee": ["cuphold", "coffee", "mug", "thermos"],
    "water": ["water", "bottle", "drink"],
    "soda": ["soda", "cola", "can"],
    "snacks": ["snack", "food", "chips", "sandwich"],
    "toiletries": ["bag", "toilet", "wash", "towel"],
}
DEFAULTS_0_13 = {
    "coffee": ["coffee_cup", "cup", "cup_ats", "cup_ats_black", "cup_gy", "cup_scs", "cup_xmas_20", "mug",
               "mug_gy", "owl_mug", "x25_mug", "jcb_mug", "jcb_thermos", "kr_mug", "mich_cup", "set_cuphold/*"],
    "water": ["bottle", "mich_bottle"],
    "soda": ["can", "cans", "can_pack", "can_sixpack", "bottle_sixpack", "kw_cancooler", "coolbox"],
    "snacks": ["burger", "stack_of_burgers", "chocobox", "x23_choco", "x24_chocobox", "id_crisps", "cornflakes",
               "instant_lunch", "instant_lunch_box", "lunchbox", "lbox_farm", "mints_gy", "mints_pepper",
               "mints_spear", "chewing_gum_*"],
    "toiletries": ["papertowel", "laundry_box"],
}
DEFAULTS_0_14 = dict(DEFAULTS_0_13, **{
    "air_freshener": ["air_freshener", "air_freshener_eagle", "airfreshener_gy", "fragrance.dlc_michelin",
                      "fragrance_tag_*", "kw_fresh1", "kw_fresh2", "kr_fresh", "id_freshen", "mich_frag02",
                      "smelling_sack"],
    "reading": ["book", "magazines", "magazines2", "map", "notebook", "notebook_gy", "jcb_notebook", "mich_nbook"],
})
DEFAULTS_0_15 = {k: v for k, v in DEFAULT_TAGS.items() if k != "cb"}
PREVIOUS_DEFAULTS = (LEGACY_DEFAULT_TAGS, DEFAULTS_0_13, DEFAULTS_0_14, DEFAULTS_0_15)  # + DEFAULTS_0_55 below


DEFAULTS_0_55 = {   # shipped from 0.15 to 0.55.4
    **{k: v for k, v in DEFAULT_TAGS.items()},
    "water": ["bottle", "mich_bottle"],
    "soda": ["can", "cans", "can_pack", "can_sixpack", "bottle_sixpack", "kw_cancooler", "coolbox",
             "beastrr_rulf", "mezero_rulf", "meausie_rulf"],
    "snacks": [x for x in DEFAULT_TAGS["snacks"] if x != "scbeetc_rulf"],
}
PREVIOUS_DEFAULTS = PREVIOUS_DEFAULTS + (DEFAULTS_0_55,)


# 0.73.35 (the maintainer: the new Workshop cab mods were not seen): names from SMP (Workshop 652225351, its display names
# checked), markypea's CB (1649105151, toyhang/cbradio.sisl_tr) and the Midland ALAN-80 CB. A mod file name may carry a
# suffix ("cbradio.sisl_tr"), hence the trailing *. Added to the user's file too, even an edited one (nothing removed).
ADDED_0_73_35 = {
    "coffee": ["cuparsenal*", "cupats01*", "cupats02*", "cupbarca*", "cupbayern*", "cupbesiktas*", "cupchelsea*",
               "cupchip*", "cupcustom*", "cupdiscover*", "cupfbahce*", "cupgsaray*", "cuphobbitl*", "cupiknowsw*",
               "cupilovesw*", "cupjacobs*", "cupkeepcalm*", "cupliverp*", "cuplovetea*", "cupmanu*", "cupmcity*",
               "cupmetal*", "cupmilan*", "cupmotrucker*", "cupnescafe*", "cupnewcaslte*", "cuprmadrid*",
               "cuprtrucker*", "cupstarbucks*", "cuptotenham*", "cuptrabzon*", "cuptrflag*", "cuptrlogo*",
               "cuptrooper*", "cupvader*", "cupvader2*", "cupyoda*", "coffeemake*", "kettle*"],
    "water": ["susisesi*", "su6*"],
    "soda": ["cancola*", "cancclight*", "canzero*", "canpepsi*", "canfanta*", "cansprite*", "canirnbru*",
             "canrbull*", "cancustom*", "cancust250*", "coolboxblk*"],
    "snacks": ["chips*", "snackpile*", "petitb*", "pizzabox*", "nutella*"],
    "toiletries": ["khavlu*", "kutumendil*", "tuvkagit*", "deoaxe*", "erazor*", "temizlikse*"],
    "air_freshener": ["wunderbaum*", "crown*"],
    "reading": ["mag*", "booklarge*", "lotrbooks*", "nutuk*", "harita*", "notdefteri*", "ajanda*"],
    "first_aid": ["ilkyardim*", "ilaclar*"],
    "pet": ["cat", "cat.*", "cat2*", "cat_uk*", "dog", "dog.*", "dog_uk*"],
    "cb": ["cb", "cb_*", "*_cb", "*cb_radio*", "*cbradio*", "cb/*", "*antenna*", "midland*"],
}
# 0.73.49 (the maintainer: "a bag and a cool box - I have them in the cab"): a cool box in the cab adds its storage space
ADDED_0_73_49 = {"coolbox": ["coolbox", "coolbox*", "kw_cancooler", "*cooler*", "*icebox*", "*cool_box*"]}
ADDED = (("0.73.35", ADDED_0_73_35), ("0.73.49", ADDED_0_73_49))
MARK = "_added"
for _ver, _set in ADDED:
    for _tag, _pats in _set.items():
        DEFAULT_TAGS.setdefault(_tag, [])
        DEFAULT_TAGS[_tag] = DEFAULT_TAGS[_tag] + [x for x in _pats if x not in DEFAULT_TAGS[_tag]]


def _add_new(data: dict) -> tuple[dict, bool]:
    """The patterns added since the user's file was written (once per release)."""
    done, changed = list(data.get(MARK) or []), False
    for ver, added in ADDED:
        if ver in done:
            continue
        for tag, pats in added.items():
            cur = data.setdefault(tag, [])
            data[tag] = cur + [x for x in pats if x not in cur]
        done.append(ver)
        changed = True
    data[MARK] = done
    return data, changed


def _defaults() -> dict:
    return {k: list(v) for k, v in DEFAULT_TAGS.items()}


def load_tags(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(DEFAULT_TAGS, indent=2), encoding="utf-8")
        return _defaults()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _defaults()
    if any(data == old for old in PREVIOUS_DEFAULTS):
        try:
            path.replace(path.with_name(path.stem + ".old.json"))
            path.write_text(json.dumps(DEFAULT_TAGS, indent=2), encoding="utf-8")
        except OSError:
            pass
        return _defaults()
    data, changed = _add_new(data)
    if changed:
        try:
            atomic_write_json(path, data)
        except OSError:
            pass
    return {k: [str(p).lower() for p in v] for k, v in data.items() if isinstance(v, list) and k != MARK}


def with_auto(mapping: dict, data_dir: Path) -> dict:
    """0.73.37: the user's patterns + what the mod scan placed (mod_scan.auto_tags: exact "slot/file" names)."""
    from .mod_scan import auto_tags
    out = {k: list(v) for k, v in mapping.items()}
    for tag, items in auto_tags(data_dir).items():
        out.setdefault(tag, []).extend(i for i in items if i not in out[tag])
    return out


def tags_for(accessories: list[str], mapping: dict) -> set[str]:
    found = set()
    for acc in accessories or []:
        full = acc.lower()
        name = full.rsplit("/", 1)[-1]
        for tag, patterns in mapping.items():
            if any(fnmatchcase(name, p) or fnmatchcase(full, p) for p in patterns):
                found.add(tag)
    return found


def save_tags(path: Path, tags: dict) -> dict:
    """Write the user's tag patterns (Settings > Supplies); empty tags and patterns are dropped."""
    clean = {str(k).strip().lower(): [str(p).strip().lower() for p in v if str(p).strip()]
             for k, v in tags.items() if str(k).strip()}
    clean = {k: v for k, v in clean.items() if v}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, clean)
    return clean
