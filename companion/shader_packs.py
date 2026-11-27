"""0.74.26 (the maintainer 2026-11-03: "graphics close to Snowymoon - shadows, SSAO - without its ghosting and its weight"; docs/
research/snowymoon_study_2026-11-03.md Phase A): the shader packs of the Light & visuals addon, for ReShade.

Never redistributed by us: each pack is downloaded on the player's PC from its author's GitHub, at a pinned commit, and
EVERY file we take is checked against its SHA-256 here before it is written - a changed file is never installed:
* Barbatos (BarbatosAWLS/Reshade-Shaders): MIT in each .fx (XeGTAO: Intel, MIT) - the Launcher (depth, normals, motion
  once for all), AO (MiAO / XeGTAO), GI, SSR, deband. Its includes and textures carry no licence line, which is why
  they come from the author's repository and never from us;
* NiceGuy (mj-ehsan/NiceGuy-Shaders, CC0): FastSharp and Volumetric Fog V2;
* ReShade's own ReShade.fxh / ReShadeUI.fxh (crosire/reshade-shaders, CC0), which NiceGuy's effects include.

Into <game bin>/reshade-shaders/Shaders/TL_<pack>/ (+ Textures/TL_<pack>/); TL_Visuals.json records what is there.
No TAA and no motion blur in any level (the maintainer: the ghosting and the smeared wheels; motion blur comes later, done
properly)."""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import urllib.request
import zipfile
from pathlib import Path

MARKER = "TL_Visuals.json"
UA = "ATS-Trucker-Life (companion app)"

PACKS = {
    "barbatos": {
        "repo": "BarbatosAWLS/Reshade-Shaders", "commit": "1adf127d81fc0fdb9941bfb32a93fb46cc594770",
        "folder": "TL_Barbatos", "licence": "MIT (each .fx)",
        "files": {
            "Shaders/BaBa_Launcher.fx": "fcf13c271d0fd0236da54fb2a9454b0a307c2d6e0eb85ca9287bf173b3250566",
            "Shaders/BaBa_MiAO.fx": "11e01136f4d0a0f23d870958920a791dc96e5dc2a0b4dc3f59d95ed212da07b3",
            "Shaders/BaBa_XeGTAO.fx": "c38e685298331c27b16b50688cc54c0c2ff3ce5073bea4aa8a9ef5779285ee7d",
            "Shaders/BaBa_GI.fx": "64829a2ea37e423d8c5eb195deec67fa5c0986b01290fd3b4c3746388afd356e",
            "Shaders/BaBa_SSR.fx": "b0f38c052fa5de0b8a53483159083d09c767377a0441a7b83ec02526c7bb4420",
            "Shaders/BaBa_SSR_Lite.fx": "0a11eedb1dccf1e3d1a30d94dd912159f2c6856de07cb269b2c71fd6252770d6",
            "Shaders/BaBa_Deband.fx": "dea07aaac5ab7bdaeda94bc66afdb48bf4abe92c742790997468f3392b2b6af4",
            "Shaders/Includes/bb_bluenoise.fxh": "91cbff9737b3f47fe2a07a3c559cf39ad45aaa3929e886887b0201f239b5de45",
            "Shaders/Includes/bb_colorspace.fxh": "223887b79e92aa120581869609787e780a0d8ec8a6d7c802a58102b70303d0a7",
            "Shaders/Includes/bb_common.fxh": "2590da234001cf218e72023f09f482e0db76fcf4787461382be332332b5cd022",
            "Shaders/Includes/bb_depth.fxh": "9fbf245ca680107c475ff38b2e042c4846f31e1259f37b93c3964c0bcf74d3be",
            "Shaders/Includes/bb_hilbert.fxh": "33bc7f3aabc6a9376f75f664c2931345891095ffe62f1f8912990b2be7bfa419",
            "Shaders/Includes/bb_launcher.fxh": "4ea390defe686bcc052d2dfe8e9861d40be7545cf179ed4d98ae1245ad55a0e7",
            "Shaders/Includes/bb_launcher_resources.fxh": "5f8bebb5233a03d94b4cc1238939cc038b4f11b2da8c1d1c645875e883ce4a9c",
            "Shaders/Includes/bb_mv.fxh": "e2ae31fe207d500750ab6fcf94cfa51c31df12226157567b7068b37b09f1e512",
            "Shaders/Includes/bb_noise.fxh": "3f51b20e7f2552d65aedf19d8d0fdaf54bc2a2e2e6a3695b73c6a2dc8caae1dd",
            "Shaders/Includes/bb_normal.fxh": "36f66ef7f6904dfb040cb5442e4f6c073130cfd1ef3b1cfc34939ba40b234564",
            "Shaders/Includes/bb_pipeline.fxh": "2eb669a58d9921fc96235e64bf57be07de13aa4432102e00271e02f399fd2ccd",
            "Shaders/Includes/bb_raytracing.fxh": "e38010e98f7a3473c187e5af50b8b1e6e8ce4a19fcec1058f4f60179fefc8c8e",
            "Shaders/Includes/bb_reshade.fxh": "180a59b4cdf7ff01083310015b50a0369edf36c10da655c8b912b4c9e949d950",
            "Shaders/Includes/bb_taa.fxh": "6bab9f9aa39bcc7a0b1d849c6b0d47922e41d1ff6c0bae4fe6f181163b83a330",
            "Shaders/Includes/bb_ui.fxh": "2845250db0974b3a306dea24d70abfa198fe1b98f358bd83a7ad6df340e5d198",
            "Shaders/Includes/bb_vertex.fxh": "6936b25a67fd3be97e3efea4cd8faddd6830efc254329cbab3a2faba612f6a09",
            "Textures/Barbatos/Barbatos_Hilbert_RGB.png": "d162201b9b98fbf803a478c2b9149ae3e9618a42f7bd0192ffdbee3eee01efb9",
            "Textures/Barbatos/Barbatos_LUT_Atlas.png": "d6e61b828662915dce504569714aff2e8fddeba65fe6268cb6f4a6b279cdc4cf",
            "Textures/Barbatos/SS_BN2.png": "cb26cd478192ba4f38d65eab4f5a2cc1a7034f0672d6350feeafdda76301e62a",
            "Textures/Barbatos/SS_BN3.png": "54ad95664c4e751aa31d449291f1e7af0731fed996b76b663e2fe0a53e118e65",
        }},
    "niceguy": {
        "repo": "mj-ehsan/NiceGuy-Shaders", "commit": "2fa6bfc15a8baea5f20224ce42cdaafb8d7f7a86",
        "folder": "TL_NiceGuy", "licence": "CC0-1.0",
        "files": {
            "Shaders/FastSharp.fx": "e86a41e32ba40c37b2eb46db184426ba7a32ea67210cf0d1f2ff1b2203bb9647",
            "Shaders/Volumetric Fog V2.0.fx": "06b1a02b010f388ea57447832e13cffa3393275940ef7b41dd1044c45b8a318e",
        }},
    "reshade_std": {
        "repo": "crosire/reshade-shaders", "commit": "fd0022170615ce0d8162d219bff07232fa6dd84f",
        "folder": "TL_NiceGuy", "licence": "CC0-1.0",       # next to NiceGuy's effects, which include them
        "files": {
            "Shaders/ReShade.fxh": "6dabfbbaf968c3871905d2ea17f96572ff7b1cec01310b5d0e5252b66b30174f",
            "Shaders/ReShadeUI.fxh": "78adf672df47460297eb9fe6dd238d2aafa24510b52b84feb1a745dff70eb901",
        }},
}

# the levels: what draws, in order (the Launcher first - it feeds the others). No TAA, no motion blur.
LEVELS = {
    "low": ("BaBa_Launcher@BaBa_Launcher.fx", "MiAO@BaBa_MiAO.fx", "FastSharp@FastSharp.fx"),
    "medium": ("BaBa_Launcher@BaBa_Launcher.fx", "BaBa_XeGTAO@BaBa_XeGTAO.fx", "BaBa_SSR_Lite@BaBa_SSR_Lite.fx",
               "BaBa_Deband@BaBa_Deband.fx", "FastSharp@FastSharp.fx"),
    "high": ("BaBa_Launcher@BaBa_Launcher.fx", "BaBa_GI@BaBa_GI.fx", "BaBa_XeGTAO@BaBa_XeGTAO.fx",
             "BaBa_SSR@BaBa_SSR.fx", "VolumetricFogV2@Volumetric Fog V2.0.fx", "BaBa_Deband@BaBa_Deband.fx",
             "FastSharp@FastSharp.fx"),
}
MANAGED = tuple(dict.fromkeys(t for lv in LEVELS.values() for t in lv))


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def target(bin_dir: Path, pack: dict, rel: str) -> Path:
    """Shaders/x -> reshade-shaders/Shaders/<folder>/x; Textures/<any>/x -> reshade-shaders/Textures/<folder>/x."""
    root = Path(bin_dir) / "reshade-shaders"
    kind, rest = rel.split("/", 1)
    if kind == "Textures":
        return root / "Textures" / pack["folder"] / rest.split("/", 1)[-1]
    return root / "Shaders" / pack["folder"] / rest


def marker(bin_dir) -> dict:
    try:
        return json.loads((Path(bin_dir) / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write_marker(bin_dir, m: dict) -> None:
    (Path(bin_dir) / MARKER).write_text(json.dumps(m, indent=1), encoding="utf-8")


def _download(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def installed(bin_dir) -> bool:
    """Every pinned file in place with its pinned SHA-256."""
    for pack in PACKS.values():
        for rel, want in pack["files"].items():
            p = target(bin_dir, pack, rel)
            try:
                if _sha(p.read_bytes()) != want:
                    return False
            except OSError:
                return False
    return True


def install(bin_dir, get=_download, log=lambda m: None) -> list[str]:
    """Every pack from its author's GitHub at the pinned commit; each file checked before it is written. Returns the
    packs written. ValueError when a file is missing or does not match (nothing of that pack is written)."""
    done = []
    for name, pack in PACKS.items():
        if all(_files_ok(bin_dir, pack)):
            continue
        blob = get(f"https://codeload.github.com/{pack['repo']}/zip/{pack['commit']}")
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            by_rel = {}
            for n in z.namelist():
                parts = n.split("/", 1)
                if len(parts) == 2 and parts[1] in pack["files"]:
                    by_rel[parts[1]] = n
            data = {}
            for rel, want in pack["files"].items():
                if rel not in by_rel:
                    raise ValueError(f"{name}: {rel} is not in the pinned commit")
                b = z.read(by_rel[rel])
                if _sha(b) != want:
                    raise ValueError(f"{name}: {rel} does not match its pinned SHA-256 - not installed")
                data[rel] = b
        for rel, b in data.items():
            p = target(bin_dir, pack, rel)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b)
        done.append(name)
        log(f"Light & visuals: {name} ({pack['licence']}) installed from {pack['repo']}@{pack['commit'][:8]}")
    return done


def _files_ok(bin_dir, pack):
    for rel, want in pack["files"].items():
        try:
            yield _sha(target(bin_dir, pack, rel).read_bytes()) == want
        except OSError:
            yield False


def remove(bin_dir) -> None:
    root = Path(bin_dir) / "reshade-shaders"
    for pack in PACKS.values():
        for kind in ("Shaders", "Textures"):
            shutil.rmtree(root / kind / pack["folder"], ignore_errors=True)
    try:
        (Path(bin_dir) / MARKER).unlink(missing_ok=True)
    except OSError:
        pass


def apply_preset(preset: Path, level: str | None) -> bool:
    """Our techniques in ReShade's preset for that level (None = all of ours out); every other technique stays where it
    is. Ours go after everything else except Trucker Life's own looks (TL_*), which keep their places. True = changed."""
    want = list(LEVELS.get(level, ())) if level else []
    lines = preset.read_text(encoding="utf-8", errors="replace").splitlines() if preset.is_file() else []
    first_section = next((i for i, ln in enumerate(lines) if ln.strip().startswith("[")), len(lines))
    changed = False
    for key in ("Techniques", "TechniqueSorting"):
        i = next((i for i in range(first_section) if lines[i].split("=", 1)[0].strip() == key), None)
        if i is None:
            lines.insert(0, f"{key}=")
            first_section += 1
            i = 0
        have = [t for t in lines[i].split("=", 1)[1].split(",") if t.strip()]
        kept = [t for t in have if t not in MANAGED]
        fatigue = [t for t in kept if t.startswith("TL_Fatigue@")]      # tired eyes stays last (reshade_setup)
        new = [t for t in kept if t not in fatigue] + want + fatigue
        if new != have:
            lines[i] = f"{key}=" + ",".join(new)
            changed = True
    if changed:
        preset.parent.mkdir(parents=True, exist_ok=True)
        preset.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return changed


def depth_reversed(ini: Path) -> bool:
    """ATS draws its depth reversed: ReShade's own header (NiceGuy's effects) must know it. Adds the definition to
    ReShade.ini once; another value the player set stays. True = changed."""
    try:
        lines = ini.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    key = "PreprocessorDefinitions"
    gen = next((i for i, ln in enumerate(lines) if ln.strip().upper() == "[GENERAL]"), None)
    if gen is None:
        lines = ["[GENERAL]"] + lines
        gen = 0
    end = next((i for i in range(gen + 1, len(lines)) if lines[i].strip().startswith("[")), len(lines))
    i = next((i for i in range(gen + 1, end) if lines[i].split("=", 1)[0].strip() == key), None)
    if i is None:
        lines.insert(gen + 1, f"{key}=RESHADE_DEPTH_INPUT_IS_REVERSED=1")
    else:
        defs = [d for d in lines[i].split("=", 1)[1].split(",") if d.strip()]
        if any(d.split("=", 1)[0].strip() == "RESHADE_DEPTH_INPUT_IS_REVERSED" for d in defs):
            return False
        lines[i] = f"{key}=" + ",".join(defs + ["RESHADE_DEPTH_INPUT_IS_REVERSED=1"])
    ini.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True
