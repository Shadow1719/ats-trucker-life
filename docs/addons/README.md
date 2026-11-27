# Addon cards - one per addon

the maintainer, 2026-11-07, after the addon split silently lost police scenes, sounds, cab prompts, the restock pipeline,
season, engine smoke, phone_web: "Vreau sa nu mai ajungem in situatia asta."

Each `<addon id>.md` has:
- a **generated block** (`tools/audit/addon_cards.py`): exactly what the addon holds now - its Settings cards, their
  switches, files, mixins, ring items, core parts, assets, data - read from `companion/modules.py`;
- **hand sections**: what it does, confirmed in game (the maintainer), open bugs, decisions, removed (why), notes.

## The guard
- `companion/test_addon_cards.py` runs `addon_cards.py --check` in the suite, so every ship stops when:
  a card is missing, a card is stale (modules.py changed and the cards were not refreshed), or an item left an addon
  and its line under "Removed (why)" still says `REASON NEEDED`.
- Refresh after any change to modules.py / settings_schema: `python tools/audit/addon_cards.py`. Items that left go to
  "Removed (why)" automatically - "moved to `<addon>`" when another addon holds them, otherwise a reason must be written
  (and, if the maintainer decided it, his words in docs/DECISIONS.md).
- `tools/audit/split_audit.py` still checks the other half (switches held off, cards owned by nobody, files shipped
  nowhere, lookups, the rules pipeline).

## Habits
- Before touching an addon: read its card. After a fix / his in-game confirmation: update its card (Confirmed / Open
  bugs) in the same commit.
- "Confirmed in game" only with his confirmation (rule: verified vs built).
