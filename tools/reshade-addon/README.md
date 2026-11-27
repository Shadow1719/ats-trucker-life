# Trucker Life - ReShade prototype (tired eyes)

When the driver gets sleepy the picture slowly loses some colour and a little focus, in slow waves. That is all it
does (no other effects until this one is validated in game).

## What is in here

| File | What it is |
|---|---|
| `tl_reshade_addon.cpp` | The ReShade add-on (`TruckerLife.addon64`). Only the official ReShade add-on API: before ReShade draws its effects it sets every uniform annotated `source = "trucker_life"`. No game memory, no hooks of its own. |
| `tl_block.hpp` | The shared block (64 bytes, `Local\TruckerLife_ReShade_v1`) the app writes once a second and the add-on reads. |
| `shaders/TL_Fatigue.fx` | Our effect: a soft 17-tap blur plus desaturation, both scaled by the fatigue value. At 0 the picture is returned untouched. Self-contained (no `ReShade.fxh`). |
| `link_check.cpp` | `link_check.exe`: reads the block the way the add-on does, without ReShade or the game. |
| `third_party/reshade/` | ReShade 6.0.0 add-on headers (BSD-3-Clause, `LICENSE.md`). Built against API 10, so ReShade 6.0 and newer can load it. |

App side: `companion/reshade_link.py`, Settings > Mods > "ReShade - tired eyes" (in the lab: Settings > Debug >
"Show the lab").

## Build

```
cmake -S tools/reshade-addon -B C:/ade/reshade-build -A x64
cmake --build C:/ade/reshade-build --config Release
```

This builds `TruckerLife.addon64` (it needs only KERNEL32, with a static CRT) and `link_check.exe`. Then copy the
add-on and `shaders/TL_Fatigue.fx` to `companion/assets/reshade/`. The app ships both from there.

## Install (player)

1. Install ReShade from reshade.me into `<ATS>/bin/win_x64/amtrucks.exe`, using the DirectX 10/11/12 API.
   If you want add-ons to work for sure, use the build "with full add-on support". ATS is single-player; Convoy has
   no anti-cheat, but ReShade's own warning about online games still applies.
2. ReShade's menu key is **Home** by default, and so is SPF's. In ReShade's Settings, change it (for example to
   Shift+F2).
3. Close the game. In the app, go to Settings > Mods > ReShade - tired eyes and press **Install our add-on and
   effect**. This does two things:
   - it copies `TruckerLife.addon64` next to ReShade's DLL (or into `[ADDON] AddonPath`);
   - it copies `TL_Fatigue.fx` into the first folder of `[GENERAL] EffectSearchPaths` (by default
     `reshade-shaders/Shaders`).
4. Start the game, open ReShade's menu, tick **Trucker Life - fatigue** and drag it to the bottom of the list.
5. In the app, turn on "Tired eyes through ReShade". **Intensity** sets how strong the look is. **Starts at 'Sleepy'**
   sets the need level where it begins (60 % by default; the full look is at 100 %).

## Uninstall

Close the game, then press **Remove our add-on and effect**. Only our two files are deleted. ReShade, its presets
and every other effect stay. To remove ReShade itself, run its installer again and choose Uninstall.

## Safety

- **No ReShade in the game folder:** the app writes nothing and installs nothing.
- **App not running, switch off, or no write for 5 s:** the add-on eases every value back to 0 over about 3 s, and
  the effect returns the picture untouched.
- **Effect not loaded or not ticked:** the add-on does nothing each frame.

## Checked so far (2026-10-30)

| Check | Result |
|---|---|
| Add-on build (MSVC 2022, /W4) | Done, no warnings. Exports `NAME` and `DESCRIPTION`; the only dependency is KERNEL32. |
| Effect | Compiled with ReShade's own FX compiler (built from its source, HLSL generator). The generated vertex and pixel shaders compile with fxc (vs_5_0 / ps_5_0). |
| Block | Python writes it and the C++ reader reads the same values (`companion/test_reshade_link.py`). |
| In game | **Not tested.** ReShade is not installed on the dev machine. |

### Still to check in game

- The add-on loads: ReShade's Add-ons tab lists "Trucker Life".
- The look follows the app's value. Use a high "Sleepy" or set the start to 30 %.
- SPF's overlay (phone, prompts, menus) stays sharp, i.e. it is drawn after ReShade's effects.
- The game's HUD and dashboard get softened too. That is expected, since the effect works on the whole picture.
- FPS with the effect at 0 and at 100 %.
- Stability over a long drive, and alt-tab / resolution changes.

## TL_LiveLight.fx (2026-10-31, block version 2)

The live light: the picture follows the real weather and the sun (overcast = flatter / cooler / a touch darker, rain =
greyer with the distance milky, fog = haze by distance, storm = dark and cold, low sun = warm). The app
(`companion/reshade_light.py`) writes exposure (EV), contrast, saturation, warmth and haze into the block's version-2
fields (flags bit 1 = on); the add-on eases them over ~10 s. Settings > ReShade card: "Live light" + its strength.
The haze uses the game's depth when ReShade sees it ("Depth reversed" flips it if the near things get milky).
Compiled with ReShade's FX compiler + fxc (ps_5_0 / vs_5_0); not run in game yet.
