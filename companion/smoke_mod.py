"""0.74.23.9: the engine smoke part of our mod (the maintainer 2026-10-28: "after X engine damage it starts smoking", "different
smoke colours", in-house, "gogogo").

How the smoke is made: the game's own particle system draws it. An exhaust model with a `particle.smoke_new` locator
(the free PM 389 Smoke pack by ToniVolma carries one on 13 vanilla trucks' exhausts - "free to use, no restrictions";
our own exhaust models with the same locator come later) spawns the hookup unit `model.particle.smoke_new`. This part
OVERRIDES that unit with our own generators (our values, the game's standard fields) whose sprite is OUR model
/model/particle/tl_smoke.pmd (the game's quad sprite converted once with ConverterPIX, one look, our texture
/model/particle/tl_pipe - a 260 x 260 puff nobody else uses). The probe (smoke_tex.hpp) finds that texture by its size
and repaints it live: alpha 0 = no smoke, white / blue-grey / charcoal by the app's fault model (engine_smoke.py).
Without the probe the shipped texture is a faint neutral puff; without MODGuard (optional: it drives the spawn rate
from load / turbo / wear) the hookup emits steadily and our opacity does the dynamics.

Output: zz_trucker_life_smoke.scs (a part of the app's bundle). The player puts the bundle ABOVE PM 389 Smoke in the
Mod Manager so our unit wins. The converted sprite files live in companion/assets/smoke (built by
tools/smoke_model/make_sprite.py + the SCS conversion tools)."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
import json
import zipfile
from pathlib import Path

from .game_files import MODS                 # 2026-11-06: not through economy_mod

OUT_NAME = "zz_trucker_life_smoke.scs"
ASSETS = res.find("assets", "smoke")
MOD_ICON = res.find("assets", "mod_icon.jpg")
UNIT = "model.particle.smoke_new"            # what PM 389's exhaust locators (particle.smoke_new) spawn
SPRITE = "/model/particle/tl_smoke.pmd"
LOOK = "tl"
WHITE = 4294967295                            # key_color: packed ARGB, opaque white = the texture's own colour shows
DEFAULTS = {"density": 1.0, "size": 1.0, "rise": 1.0}
LIMITS = {"density": (0.3, 2.5), "size": (0.5, 2.0), "rise": (0.3, 2.0)}
MANIFEST = """SiiNunit
{
mod_package : .package_name
{
\tpackage_version: "1.0"
\tdisplay_name: "ATS Trucker Life - Engine smoke"
\tauthor: "ATS Trucker Life"
\ticon: "mod_icon.jpg"
\tcategory[]: "truck"
\tdescription_file: "description.txt"
\tmp_mod_optional: true
}
}
"""


def params(raw: dict | None) -> dict:
    p = dict(DEFAULTS)
    for k, (lo, hi) in LIMITS.items():
        try:
            v = float((raw or {}).get(k, p[k]))
        except (TypeError, ValueError):
            v = p[k]
        p[k] = min(max(v, lo), hi)
    return p


def _gen(name: str, *, ttl: float, ttl_rand: float, count: int, size: float, size_var: float, grow: float, flow, acc,
         alpha: float, blend: float, rot: float, relative: bool, order_up: bool = False) -> str:
    """One particle_gen in the game's own fields (the vanilla hookups use the same): the sprite is ours."""
    keys = "\n".join(f" key_color[{i}]: {WHITE}" for i in range(5))
    return (f"particle_gen : {name} {{\n"
            f" list_order_up: {'true' if order_up else 'false'}\n"
            " blend_alpha: true\n"
            " gen_pos: (0, 0, 0)\n"
            f" scale_acc: {grow:.3f}\n"
            f" rotation_speed: {rot:.2f}\n"
            f" alpha_blend_coef: {blend:.2f}\n"
            f" base_alpha: {alpha:.2f}\n"
            " alpha_attack_time: 0.05\n"
            f" flow_speed: ({flow[0]:.2f}, {flow[1]:.2f}, {flow[2]:.2f})\n"
            f" flow_speed_acc: ({acc[0]:.2f}, {acc[1]:.2f}, {acc[2]:.2f})\n"
            f" particle_size: ({size:.3f}, {size:.3f})\n"
            f" particle_size_var: ({size_var:.3f}, {size_var:.3f})\n"
            " particle_displacement: (0.02, 0.02, 0.02)\n"
            " color_multiplier: nil\n"
            " key_pos: 5\n key_pos[0]: 0\n key_pos[1]: 40\n key_pos[2]: 100\n key_pos[3]: 170\n key_pos[4]: 255\n"
            " key_color: 5\n" + keys + "\n"
            f" time_to_live: {ttl:.2f}\n"
            f" time_to_live_rand: {ttl_rand:.2f}\n"
            f" particles_max_count: {count}\n"
            f' model_path: "{SPRITE}"\n'
            f" model_look: {LOOK}\n"
            f" relative_space: {'true' if relative else 'false'}\n"
            " use_sprites: true\n"
            "}\n")


def unit_text(p: dict) -> str:
    """The hookup: a plume that rises and trails back, short wisps round it, a hot core at the tip."""
    d, s, r = p["density"], p["size"], p["rise"]
    plume = _gen(".tl_smoke.plume", ttl=2.6, ttl_rand=0.6, count=max(8, round(40 * d)), size=0.10 * s, size_var=0.04 * s,
                 grow=0.35, flow=(0, 1.3 * r, -2.2), acc=(0, 0.15 * r, 0.35), alpha=0.9, blend=0.35, rot=1.0, relative=False)
    wisps = _gen(".tl_smoke.wisps", ttl=0.9, ttl_rand=0.5, count=max(4, round(16 * d)), size=0.045 * s, size_var=0.03 * s,
                 grow=0.28, flow=(0, 0.9 * r, -1.8), acc=(-0.06, 0.12 * r, 0.30), alpha=0.75, blend=0.30, rot=-1.4, relative=False)
    tip = _gen(".tl_smoke.tip", ttl=0.25, ttl_rand=0.4, count=4, size=0.02 * s, size_var=0.01 * s, grow=0.3,
               flow=(0, 0.5 * r, -0.5), acc=(0.06, 0.1, 0.3), alpha=0.6, blend=0.25, rot=0.85, relative=True)
    return ("SiiNunit\n{\n"
            f"model_particle : {UNIT} {{\n"
            " active_distance: 250\n"
            " gen_array: 3\n"
            " gen_array[0]: .tl_smoke.plume\n gen_array[1]: .tl_smoke.wisps\n gen_array[2]: .tl_smoke.tip\n"
            " auto_disable_delay: 0\n"
            "}\n\n" + plume + "\n" + wisps + "\n" + tip + "\n}\n")


def assets() -> dict:
    """The converted sprite model and texture: {path in the mod: bytes}."""
    out = {}
    if not ASSETS.is_dir():
        return out
    for f in sorted(ASSETS.rglob("*")):
        if f.is_file():
            out[f.relative_to(ASSETS).as_posix()] = f.read_bytes()
    return out


def build(raw: dict | None = None) -> tuple[dict, dict]:
    p = params(raw)
    files = {"unit/hookup/smoke_new.sii": unit_text(p)}
    a = assets()
    files.update(a)
    rep = {"params": p, "unit": UNIT, "sprite": SPRITE, "assets": sorted(a), "ok": bool(a)}
    return files, rep


def write(files: dict, rep: dict, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        if MOD_ICON.is_file():
            z.write(MOD_ICON, "mod_icon.jpg")
        z.writestr("manifest.sii", MANIFEST)
        z.writestr("description.txt", "Generated by ATS Trucker Life: the engine smoke's look (its colour follows the "
                                      "engine's faults, painted live by the app). Needs an exhaust with a particle.smoke_new "
                                      "locator (the PM 389 Smoke pack, or our own exhausts). Put this ABOVE PM 389 Smoke.\n"
                   + json.dumps({k: v for k, v in rep.items() if k != "assets"}, indent=1) + "\n")
        for path, data in files.items():
            z.writestr(path, data)
    from .mod_sources import replace_file
    replace_file(tmp, out)
    from .mod_bundle import written
    return written(out)


def remove(mods: Path = MODS) -> bool:
    from .mod_bundle import removed
    return removed(mods, OUT_NAME)


def apply(raw: dict | None = None, mods: Path = MODS):
    """The Settings button: build + write the part (the bundle is re-merged by mod_bundle.written)."""
    files, rep = build(raw)
    if not rep["ok"]:
        return None, {**rep, "error": "the sprite files are missing (companion/assets/smoke)"}
    from .mod_bundle import part
    return write(files, rep, part(mods, OUT_NAME)), rep
