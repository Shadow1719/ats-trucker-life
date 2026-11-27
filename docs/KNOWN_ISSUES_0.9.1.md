# Known issues to fix for 0.9.1 (held out of the 0.9.0 launch)

Reported by the maintainer 2026-10-24. These are the new-probe features kept OFF for the Nov 1 beta; fix + verify in-game
before they ship.

## Inventory (I key)
- In-game it only pauses and shows the cursor; **no GUI is drawn**. The inventory overlay (probe `inventory.hpp`) is not
  rendering a panel. To investigate when a game session is available.

## Radial menus (Z / X)
- Menus display, but **selecting did nothing** at the last test (app-side `APP_EVENTS` + router were changed since;
  needs re-verify). Note: it is hold → move to a wedge → release to pick, not a click.
- **Look is rough** (the maintainer): no zoom on the hovered wedge, ugly dividers between wedges, wedges small and cramped.
  Redesign requested from GPT. Implement the chosen style in probe `radial.hpp`.

## Also held for 0.9.1 (new probe UI, untested in-game)
- Pump card terminal, pre-trip on foot, hold-still, on-foot inspection, police lights, scenes, knock, 3D cab phone
  (had a black screen), the walking plugin bridge (dormant without the other plugin).

Related: docs/LAUNCH_SCOPE_0.9.md, docs/TESTE_2026-10-24.pdf (fillable test report).

## Radial / inventory look (0.9.1 polish)
- Design chosen base: GPT style A, recolored to our themes (v6 dark+mint #4FE3A6, v7 paper+pen #1D3F8F).
  Files: NAS `trucker-life/design-radial-inventory/`, `from_gpt//`.
- **Blur behind the panel (the maintainer wants it):** true blur = capture the D3D11 backbuffer, downsample + Gaussian blur,
  draw as the panel background (rounded-rect clip) under ImGui. Needs SPF to expose the backbuffer/device; else hook the
  swapchain (more invasive). Untestable without the game.
  - Ship first with a cheap scrim: darker semi-transparent layer + subtle vignette behind the panel (ImGui-only, no
    device access). Add real blur as a polish pass once SPF backbuffer access is confirmed and testable in-game.
