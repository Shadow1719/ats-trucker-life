"""Carry keys, graphics and mod order from one ATS profile into another, so a
fresh profile does not start with default controls, no mods and reset prefs.

What moves (0.73.83):
- keys:   controls.sii + gearbox_layout_*.sii   (per profile, plaintext SiiNunit)
- prefs:  config.cfg + config_local.cfg          (per-profile graphics/audio/UI;
          the heavy r_* graphics live in the shared root config.cfg, which every
          new profile already inherits, so these two carry the per-profile rest)
- mods:   the active_mods[] list inside profile.sii

profile.sii is an ScsC container; with ``uset g_save_format "2"`` its payload is a
plaintext SiiNunit we can read and rewrite - the same mechanism the save editor
uses. We only ever WRITE a bare plaintext SiiNunit (re-encrypting ScsC fails the
game's integrity check, proven in game); the game loads a plaintext profile.sii
under g_save_format 2. Every write backs up first and is re-read to verify, and
anything unexpected fails closed - we never leave a half-written profile.
"""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from . import scs_container

KEY_FILES = ("controls.sii",)
KEY_GLOBS = ("gearbox_layout_*.sii",)
CFG_FILES = ("config.cfg", "config_local.cfg")
TEMPLATE_MODS = "active_mods.json"

_NAME = re.compile(rb'(?m)^[ \t]*profile_name:[ \t]*"([^"]*)"')
_AM_BLOCK = re.compile(
    rb'(?m)^([ \t]*)active_mods:[ \t]*\d+[ \t]*(\r?\n)'
    rb'(?:[ \t]*active_mods\[\d+\]:[ \t]*"[^"]*"[ \t]*\r?\n)*')
_AM_ITEM = re.compile(rb'(?m)^[ \t]*active_mods\[\d+\]:[ \t]*"([^"]*)"')


class ProfileConfigError(Exception):
    pass


# -- reading -------------------------------------------------------------------

def _payload(raw: bytes) -> bytes | None:
    """The plaintext SiiNunit bytes of a profile.sii, or None if it is not
    plaintext-readable (ScsC with a binary 3nK payload: needs g_save_format 2)."""
    if raw.startswith(b"SiiNunit"):
        return raw
    if scs_container.is_scsc(raw):
        try:
            payload, _ = scs_container.decode(raw)
        except scs_container.ScsContainerError:
            return None
        return payload if payload.startswith(b"SiiNunit") else None
    return None


def _hex_name(folder_name: str) -> str:
    try:
        return bytes.fromhex(folder_name).decode("utf-8")
    except ValueError:
        return folder_name


def _profile_name(payload: bytes | None, folder_name: str) -> str:
    if payload:
        m = _NAME.search(payload)
        if m:
            return m.group(1).decode("utf-8", "replace")
    return _hex_name(folder_name)


def _mods(payload: bytes | None) -> list[str] | None:
    if payload is None:
        return None
    return [m.decode("utf-8", "replace") for m in _AM_ITEM.findall(payload)]


def profiles(ats_dir: Path) -> list[dict]:
    """Every ATS profile with a profile.sii, newest-played first. ``mods`` is the
    count, or None when profile.sii is not plaintext-readable (no g_save_format 2)."""
    ats_dir = Path(ats_dir)
    out = []
    for folder in ("profiles", "steam_profiles"):
        for pf in (ats_dir / folder).glob("*/profile.sii"):
            prof = pf.parent
            try:
                payload = _payload(pf.read_bytes())
            except OSError:
                continue
            mods = _mods(payload)
            out.append({
                "hex": prof.name,
                "path": str(prof),
                "name": _profile_name(payload, prof.name),
                "cloud": folder == "steam_profiles",
                "has_keys": (prof / "controls.sii").is_file(),
                "mods": None if mods is None else len(mods),
                "saves": sum(1 for _ in (prof / "save").glob("*/game.sii")) if (prof / "save").is_dir() else 0,
                "mtime": pf.stat().st_mtime,
            })
    out.sort(key=lambda r: r["mtime"], reverse=True)
    return out


def _key_sources(profile: Path) -> list[Path]:
    names = list(KEY_FILES)
    files = [profile / n for n in names if (profile / n).is_file()]
    for g in KEY_GLOBS:
        files += sorted(profile.glob(g))
    return files


# -- template ------------------------------------------------------------------

def save_template(profile: Path, template_dir: Path) -> dict:
    """Snapshot one profile's keys, prefs and mod order into ``template_dir`` so it
    survives app restarts and can be applied to a new profile later."""
    profile, template_dir = Path(profile), Path(template_dir)
    raw = (profile / "profile.sii")
    if not raw.is_file():
        raise ProfileConfigError("Not an ATS profile folder (no profile.sii).")
    payload = _payload(raw.read_bytes())
    mods = _mods(payload)
    if template_dir.exists():
        shutil.rmtree(template_dir)
    template_dir.mkdir(parents=True)
    keys = []
    for src in _key_sources(profile):
        shutil.copy2(src, template_dir / src.name)
        keys.append(src.name)
    cfg = []
    for name in CFG_FILES:
        if (profile / name).is_file():
            shutil.copy2(profile / name, template_dir / name)
            cfg.append(name)
    (template_dir / TEMPLATE_MODS).write_text(
        json.dumps({"from": _profile_name(payload, profile.name),
                    "saved": datetime.now().isoformat(timespec="seconds"),
                    "active_mods": mods}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"from": _profile_name(payload, profile.name), "keys": keys, "cfg": cfg,
            "mods": None if mods is None else len(mods)}


def read_template(template_dir: Path) -> dict | None:
    template_dir = Path(template_dir)
    meta_p = template_dir / TEMPLATE_MODS
    if not meta_p.is_file():
        return None
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    mods = meta.get("active_mods")
    return {"from": meta.get("from"), "saved": meta.get("saved"),
            "keys": sorted(p.name for p in template_dir.iterdir()
                           if p.suffix == ".sii"),
            "cfg": [n for n in CFG_FILES if (template_dir / n).is_file()],
            "mods": None if mods is None else len(mods)}


# -- applying ------------------------------------------------------------------

def _backup(path: Path) -> Path:
    bak = path.with_name(f"{path.name}.profcfg-{datetime.now():%Y%m%d-%H%M%S}.bak")
    shutil.copy2(path, bak)
    return bak


def _splice_mods(payload: bytes, mods: list[str]) -> bytes:
    m = _AM_BLOCK.search(payload)
    if not m:
        raise ProfileConfigError("active_mods block not found in the target profile.sii.")
    indent, eol = m.group(1), m.group(2)
    block = [indent + b"active_mods: " + str(len(mods)).encode() + eol]
    for i, name in enumerate(mods):
        block.append(indent + b"active_mods[" + str(i).encode() + b']: "'
                     + name.encode("utf-8") + b'"' + eol)
    return payload[:m.start()] + b"".join(block) + payload[m.end():]


def mod_to_top(profile: Path, package: str) -> bool:
    """0.74.26: an active mod (its package name, e.g. "zz_trucker_life") to the top of the profile's Mod Manager order -
    our generated mod must sit above the physics / economy mods it is built on. Backup, write, re-read and verify.
    False = nothing to do (not active / already on top); ProfileConfigError when the profile cannot be written."""
    target_sii = Path(profile) / "profile.sii"
    payload = _payload(target_sii.read_bytes())
    if payload is None:
        raise ProfileConfigError("The profile.sii is encrypted - move the mod up in the game's Mod Manager.")
    mods = _mods(payload) or []
    i = next((k for k, m in enumerate(mods) if m.split("|")[0].strip().lower() == package.lower()), None)
    if i is None or i == 0:
        return False
    new = [mods[i]] + mods[:i] + mods[i + 1:]
    _backup(target_sii)
    tmp = target_sii.with_name(target_sii.name + ".profcfg.tmp")
    tmp.write_bytes(_splice_mods(payload, new))
    tmp.replace(target_sii)
    if _mods(_payload(target_sii.read_bytes())) != new:
        raise ProfileConfigError("The mod order did not verify after writing; the backup is kept.")
    return True


def apply_template(template_dir: Path, profile: Path) -> dict:
    """Copy the saved keys + prefs into ``profile`` and splice in the saved mod
    order. Backs up every file it overwrites; the profile.sii write is re-read and
    verified. Fail-closed: a bad profile.sii aborts before anything is written."""
    template_dir, profile = Path(template_dir), Path(profile)
    meta = read_template(template_dir)
    if meta is None:
        raise ProfileConfigError("No saved config to apply (save one first).")
    target_sii = profile / "profile.sii"
    if not target_sii.is_file():
        raise ProfileConfigError("Not an ATS profile folder (no profile.sii).")
    mods_meta = json.loads((template_dir / TEMPLATE_MODS).read_text(encoding="utf-8"))
    mods = mods_meta.get("active_mods")

    # Validate the mod write before touching any file (fail-closed).
    new_payload = None
    if mods:
        payload = _payload(target_sii.read_bytes())
        if payload is None:
            raise ProfileConfigError(
                'The target profile.sii is encrypted; set  uset g_save_format "2"  '
                "in config.cfg (or save once with it on) so mods can be written.")
        new_payload = _splice_mods(payload, mods)

    done = {"keys": [], "cfg": [], "mods": None, "backups": []}
    for name in meta["keys"] + meta["cfg"]:
        src = template_dir / name
        if not src.is_file():
            continue
        dst = profile / name
        if dst.exists():
            done["backups"].append(str(_backup(dst)))
        shutil.copy2(src, dst)
        (done["keys"] if name.endswith(".sii") else done["cfg"]).append(name)

    if new_payload is not None:
        done["backups"].append(str(_backup(target_sii)))
        tmp = target_sii.with_name(target_sii.name + ".profcfg.tmp")
        tmp.write_bytes(new_payload)
        tmp.replace(target_sii)
        check = _mods(_payload(target_sii.read_bytes()))
        if check != mods:
            raise ProfileConfigError(
                f"Mod write failed verification ({len(check or [])} vs {len(mods)}); "
                f"backup kept.")
        done["mods"] = len(mods)
    return done
