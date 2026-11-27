# Addon: Phone

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Phone** - id `phone`, tier `base`, removable

- card: `phone` - THE TRUCKER'S PHONE (IN GAME)
- card: `phone_cab` - PHONE IN THE CAB
- card: `phone_notes` - PHONE NOTIFICATIONS
- switch: `s.hud_toasts` - turns 'phone_notes' on/off
- file: `actions_phone`
- file: `phone`
- file: `phone_map`
- mixin: `actions_phone.PhoneActionsMixin`
- core: `PHONE`
- core_off: `HUDCFG 0 3 1 1.00 0`
<!-- GENERATED:END -->

## What it does
The phone: home + map pages drawn in game, the cab phone, text notes. Always on (no off switch).

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- the vent (AC grille) phone: comes only once it works

## Decisions
- the phone has no off switch (in-game switches rule)
- 2026-11-05: next = real-phone companion via LAN QR
(full list: docs/DECISIONS.md)

## LAB (written, not tried in game)
- **Cab phone screen, the public-mod way** (2026-11-07, the maintainer: "Construiesti orbeste din ce info ai pana acum. Pui
  totul in lab"): phone mod 0.8 = the live texture phone_screen.dds UNCOMPRESSED B8G8R8A8 sRGB, one mip, 564 x 1164
  (was DXT5) - tools/phone_model/make_ui_screen_mod.py --live-rgba; core 0.9.66 (screen_stream.hpp): the game keeps
  its texture as made; our phone is drawn on SPF's device into a target SHARED (keyed mutex) with the device that made
  the game's texture, and copied into it when the game binds it (ps_set_srv, once a frame). The old copy on SPF's own
  device stays only as the fallback when sharing fails. Why: every earlier try read black - a copy between two devices'
  textures is undefined (ATS draws on another device than SPF's, 0.8.78) / a re-formatted texture. Never run in game.
  Tests: companion/test_phone_mod.py.

## Removed (why)
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
'Phone in your hand (web)' (phone_web) belongs to Driver's needs since 0.80.0. Memory: next-update-phone-notes.
