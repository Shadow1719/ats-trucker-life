"""Save-slot helpers: info.sii (load-menu name and money) and acceptance-test slots.

``info.sii`` is what the load menu shows (``name``, ``info_money_account``).
Charging only ``game.sii`` leaves the menu showing the old amount, so after a
charge the menu line is updated too - in the same container format.

``make_test_slots`` answers one question before any real save is touched:
does ATS load a save that this tool re-encoded? It copies a slot twice into
new numbered slot folders, charges each copy through the normal actuator path
(one re-encrypted as ScsC, one written as plaintext), renames them in
info.sii ("ADE test ENC" / "ADE test TXT") and moves the actuator's backup
and journal out of the slot folders, so the only variable is the file format.
The source slot is never written.
"""
from __future__ import annotations

import hashlib
import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import Any

from . import scs_container
from .save_editor_functional.parser import SaveEditorError
from .save_editor_v2 import actuator

_NAME_RE = re.compile(r'^([ \t]*name[ \t]*:[ \t]*)"((?:[^"\\]|\\.)*)"([ \t]*\r?)$', re.M)
_TIME_RE = re.compile(r"^[ \t]*time[ \t]*:[ \t]*(\d+)[ \t]*\r?$", re.M)
_MONEY_RE = re.compile(r"^([ \t]*info_money_account[ \t]*:[ \t]*)(-?\d+)([ \t]*\r?)$", re.M)


def read_info(info: Path) -> dict[str, Any]:
    raw = Path(info).read_bytes()
    plain, header = actuator._open_save(raw)  # noqa: SLF001
    text = plain.decode("utf-8")
    name = _NAME_RE.search(text)
    money = _MONEY_RE.search(text)
    t = _TIME_RE.search(text)
    return {
        "time": int(t.group(1)) if t else None,
        "format": "scsc_plaintext_sii" if header else "plaintext_sii",
        "name": name.group(2) if name else None,
        "info_money_account": int(money.group(2)) if money else None,
    }


def _sub_once(pattern: re.Pattern, text: str, value: str, what: str) -> str:
    matches = pattern.findall(text)
    if len(matches) != 1:
        raise SaveEditorError(f"info.sii must contain exactly one {what}; found {len(matches)}")
    return pattern.sub(lambda m: m.group(1) + value + m.group(3), text, count=1)


def update_info(info: Path, *, money: int | None = None, name: str | None = None,
                write_format: str = "original") -> dict[str, Any]:
    """Rewrite name and/or info_money_account; returns what was written."""
    if write_format not in actuator.WRITE_FORMATS:
        raise SaveEditorError(f"write_format must be one of {actuator.WRITE_FORMATS}")
    info = Path(info)
    raw = info.read_bytes()
    plain, header = actuator._open_save(raw)  # noqa: SLF001
    text = plain.decode("utf-8")
    if money is not None:
        if money < 0:
            raise SaveEditorError("info_money_account must be non-negative")
        text = _sub_once(_MONEY_RE, text, str(int(money)), "info_money_account")
    if name is not None:
        if '"' in name or "\\" in name or "\n" in name:
            raise SaveEditorError("save name may not contain quotes, backslashes or newlines")
        text = _sub_once(_NAME_RE, text, '"' + name + '"', "name")
    new_plain = text.encode("utf-8")
    if header is not None and write_format == "original":
        seed = hashlib.sha256(raw).hexdigest()
        out = scs_container.encode(new_plain, hmac=header.hmac,
                                   iv=scs_container.derive_iv("info", seed, str(money), str(name)))
    else:
        out = new_plain
    actuator._atomic_bytes_write(info, out)  # noqa: SLF001
    check = read_info(info)
    if money is not None and check["info_money_account"] != money:
        raise SaveEditorError("info.sii verification failed (money)")
    if name is not None and check["name"] != name:
        raise SaveEditorError("info.sii verification failed (name)")
    return check


def _next_slot_names(save_root: Path, count: int) -> list[str]:
    numbers = [int(p.name) for p in save_root.iterdir() if p.is_dir() and p.name.isdigit()]
    start = max(numbers, default=0) + 1
    names, n = [], start
    while len(names) < count:
        if not (save_root / str(n)).exists():
            names.append(str(n))
        n += 1
    return names


def make_test_slots(source_game_sii: Path, *, amount: int = 100,
                    artifacts_root: Path) -> dict[str, Any]:
    source_game_sii = Path(source_game_sii)
    src = source_game_sii.parent
    if source_game_sii.name.lower() != "game.sii" or not (src / "info.sii").is_file():
        raise SaveEditorError("Point --save at a slot's game.sii (with info.sii next to it).")
    src_info = read_info(src / "info.sii")
    save_root = src.parent
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    artifacts = Path(artifacts_root) / f"test-slots-{stamp}"
    results = []
    for slot_name, (label, mode) in zip(_next_slot_names(save_root, 2),
                                        (("ENC", "original"), ("TXT", "plaintext"))):
        dst = save_root / slot_name
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("*.bak", "*.ats-expenses-ledger.json"))
        charge = actuator.charge_money(dst / "game.sii", amount, f"ade-accept-{label.lower()}-{stamp}",
                                       write_format=mode)
        info = update_info(dst / "info.sii", money=charge["new_money"], name=f"ADE test {label}",
                           write_format=mode)
        moved = []
        keep = artifacts / slot_name
        for extra in list(dst.glob("*.bak")) + list(dst.glob("*.ats-expenses-ledger.json")):
            keep.mkdir(parents=True, exist_ok=True)
            shutil.move(str(extra), keep / extra.name)
            moved.append(extra.name)
        results.append({
            "label": f"ADE test {label}",
            "slot": str(dst),
            "game_sii_format": charge["output_format"],
            "info_sii_format": info["format"],
            "money_before": charge["old_money"],
            "money_expected_in_game": charge["new_money"],
            "info_money_account": info["info_money_account"],
            "moved_out_of_slot": moved,
        })
    return {"ok": True, "source_slot": str(src), "source_name": src_info["name"],
            "artifacts": str(artifacts), "slots": results}
