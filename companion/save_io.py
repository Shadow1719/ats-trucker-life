"""2026-11-03 (open_world.py): the save file's plain I/O, out of save_editor_v2/actuator.py (the money writer, part of
Real Economy) so a free addon can read and write a save without carrying any money code.

open_save: the bytes of game.sii -> its plain-text SII (ScsC decrypted; a binary payload fails closed);
atomic_write: write through a temp file + os.replace; active_jobs: the delivery a loaded edit would cancel;
drop_hash: company_check_hash out, so an edited plain-text save loads."""
from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from . import scs_container
from .save_editor_functional.parser import Document, SaveEditorError

_HASH = re.compile(rb"\r?\n[ \t]*company_check_hash[ \t]*:[ \t]*\d+[ \t]*(?=\r?\n)")


def open_save(raw: bytes) -> tuple[bytes, "scs_container.ScsHeader | None"]:
    """File bytes -> (plaintext SiiNunit payload, ScsC header or None).

    Plaintext files are their own payload. ScsC files are decrypted and must
    contain a plaintext SiiNunit payload (``g_save_format "2"``); anything else
    fails closed.
    """
    if raw.startswith(b"SiiNunit"):
        return raw, None
    if scs_container.is_scsc(raw):
        try:
            payload, header = scs_container.decode(raw)
        except scs_container.ScsContainerError as exc:
            raise SaveEditorError(f"FAIL CLOSED: cannot decode ScsC save: {exc}") from exc
        kind = scs_container.payload_kind(payload)
        if kind != "plaintext_sii":
            raise SaveEditorError(
                f"FAIL CLOSED: ScsC payload is {kind}; only a plaintext SiiNunit payload "
                '(uset g_save_format "2") can be edited.'
            )
        return payload, header
    raise SaveEditorError("FAIL CLOSED: unsupported save encoding.")


def atomic_write(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=path.parent
    )
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def active_jobs(document: Document) -> list[str]:
    """Non-null job references on the player unit (active delivery / bus job)."""
    players = document.find("player")
    if len(players) != 1:
        raise SaveEditorError(f"Expected exactly one player unit; found {len(players)}.")
    busy = []
    for name in ("current_job", "current_bus_job"):
        field = players[0].first(name)
        if field is not None and field.value.strip() not in ("null", ""):
            busy.append(f"{name}={field.value.strip()}")
    return busy


def drop_hash(plain: bytes) -> bytes:
    """Drop company_check_hash so an edited plaintext save loads. Tolerant of 0 (a second edit before a game reload finds
    it already gone) or 1; the game writes a fresh hash on save. Lets write_fields + write_unlocks chain in one apply."""
    n = len(_HASH.findall(plain))
    if n > 1:
        raise SaveEditorError(f"Expected at most one company_check_hash line; found {n}.")
    return _HASH.sub(b"", plain, count=1) if n == 1 else plain
