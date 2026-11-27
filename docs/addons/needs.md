# Addon: Driver's needs & Cab life

<!-- GENERATED:BEGIN (tools/audit/addon_cards.py - do not edit by hand) -->
**Driver's needs & Cab life** - id `needs`, tier `paid`, removable

- card: `needs` - DRIVER NEEDS
- switch: `needs.enabled` - turns 'needs' on/off
- card: `inventory` - Inventory (key I)
- switch: `s.inv_on` - turns 'inventory' on/off
- card: `radial` - Radial menu
- switch: `s.radial_on` - turns 'radial' on/off
- card: `supplies` - SUPPLIES
- switch: `s.supplies` - turns 'supplies' on/off
- card: `shop` - SHOPPING WITHOUT REFUELLING
- card: `condition` - DRIVER CONDITION (SLEEP AND BREAKS)
- switch: `cond.enabled` - turns 'condition' on/off
- card: `reactions` - DRIVER REACTIONS
- switch: `s.driver_reactions` - turns 'reactions' on/off
- card: `cab_kitchen` - CAB KITCHEN
- switch: `s.kitchen_on` - turns 'cab_kitchen' on/off
- card: `phone_web` - PHONE IN YOUR HAND (WEB)
- switch: `s.phone_web` - turns 'phone_web' on/off
- requires: `walk`
- file: `phone_web`
- mixin: `actions_needs.NeedsActionsMixin`
- mixin: `inventory_ui.InventoryMixin`
- mixin: `kitchen_ui.KitchenMixin`
- mixin: `shop_ui.ShopMixin`
- mixin: `radial_ui.RadialMixin`
- asset: `needs/act_*`
- asset: `sounds/cab/kitchen`
- asset: `inventory`
- data: `cab_kitchen.json`
- data: `cabin_catalog.json`
- data: `shop_doors.json`
<!-- GENERATED:END -->

## What it does
Driver's needs & Cab life (PAID): needs, inventory (I), radial ring, supplies, shop, driver condition, reactions, cab kitchen prompts (couch, table, fridge, microwave, bunk), phone in your hand (web).

## Confirmed in game (the maintainer)
- none recorded yet (fill from his reports; old ones: grep CHANGELOG.md for 'confirmed')

## Open bugs
- inventory never restocked in Base (expense pipeline shipped nowhere): restored 0.80.0 - NOT confirmed
- cab prompts held off after his .94 report (head / camera moved): back ON in 0.80.0 - watch the camera
- inventory 'useless as it is' (2026-11-06): per-cab inventory + prompts on all cabs - not built

## Decisions
- 2026-11-06: "e inutil asa cum e acum"; wants prompts for couch, table, fridge, microwave on every cab
(full list: docs/DECISIONS.md)

## Removed (why)
- ring `shop` left this addon 2026-11-10: the old shopping key retired (the maintainer: "asta e un dinozaur vechi") - the shop is the door's [F] Shop + menu
(the refresh adds every item that leaves this addon; replace the placeholder with the real reason)

## Notes
0.81.0: nothing by itself (auto_use off, shop_at_parking / shop_after_sleep / shop_at_refuel off, once for saved settings;
his "nu e ok sa faca toate astea de unul singur"). Icons: res.dirs. Not removed, switched off.
LAB (dev 2026-11-07, not built): walking to the shop - core 0.9.69 lets the 25 m walk (no walk physics) reach the
nearest shop door the app sent (+6 m, capped by the walk radius); app shop_ui sends WALK reachdoor 1 with the LAB.
Requires Walk. Memory: cab-kitchen-research.
2026-11-10: the old shopping key (3) RETIRED - his "a facut cumparaturi in mijlocul desertului", then "am folosit tasta
veche (3) de cumparaturi, si cheltuielile au fost puse in pending. asta e un dinozaur vechi". Gone: the core's Shop.buy key,
the ring's "shop" item, the phone's Store button, the key reason in _shop_tick. The shop is the door's [F] Shop + its menu.
Test: test_shop_key_retired.
