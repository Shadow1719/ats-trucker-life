# Plan: modular app, simple settings, economy progression, road reactions (2026-10-11)

The user's wishes:
- **Owner-operator loyalty:** more money per mile and more offers when you keep hauling for the same company.
- **Economy mod:** all upgrades unlocked from the start; skills as in vanilla; the bank trusts you slowly (a small first loan for history, bigger ones while you stay profitable).
- **Settings:** each page shows 2-3 presets (Easy / Medium / Real) and an "Advanced" box that shows everything. Same everywhere.
- **Modular app:** a basic core plus modules (CB alone, camera, driver, traffic, economy, ...).
- **Research:** "Daniel random events"; driver reactions to potholes and to things seen on the roadside, in the cab or on the CB.

Nothing here is built yet. Each phase needs the user's go. Research went to GPT as  (random events mods),  (loyalty and bank credit) and  (pothole / roadside lines, cab + CB).

## 1. Modules

**Core (always on):**
- the probe link and MP kill-switch, Live tab, updater + data packs;
- settings storage, the phone/HUD shell, the save reader, the expense ledger, activity.log.

| module | what is in it today | settings pages | data packs | probe commands |
|---|---|---|---|---|
| CB radio | CB chatter, scenes, reports, NAS voices, transcript | CB | cb voices (NAS) | (reads only) |
| Driver | needs, supplies, shop, condition (sleep, pain), voice, thoughts, reactions, full truck stops (app side) | Needs, Sounds | driver voice (ElevenLabs), sleep spots | - |
| Camera | head movement, look-around | Camera | - | CAM |
| Traffic | rush hour (g_traffic), traffic room mod, driver mix | Traffic | - | TRAFFIC |
| Economy | economy mod, prices, expenses, bank charging, long stop / time skip, (new) loyalty + credit | Money, Prices, Economy mod | - | CHARGE, SKIP |
| Rules of the road | tachograph / HOS, inspections, fines | Tachograph | - | - |
| Road | parking mod, road surface, (new) pothole / roadside reactions | (new) Road | road surface | - |
| Physics | brakes layer mod | Physics | - | - |
| Garage tools | save editor, fleet, (new) TS SE Tool features | Editor, Fleet tabs | - | - |

**How:**
- `companion/modules.py` keeps a registry. Each module has:
  - id, name, the modules it needs, its settings keys;
  - a page builder, its tick functions, its data packs and its generated mods.
- The core calls a module's ticks only when the module is on. A module that is off has no settings page, downloads no packs, and has its generated mods removed from the mod folder.
- First start: a small wizard asks which modules ("just the CB radio" is a valid answer) and which preset.
- **Refactor order** (desktop_ui.py is 3,760 lines):
  1. Move each module's ticks and page into `companion/ui/<module>.py`.
  2. Keep behaviour identical, with tests per module.
  3. Add the registry.
  4. Add the wizard.
- Patreon later: a module is also the natural unit to gate. Licence checks first, as decided before.

## 2. Presets on every page

- **The top of each page:**
  - a segmented choice Easy · Medium · Real;
  - "Advanced";
  - "Restore default" (= Medium).
- **Advanced off:** only the module switch, the preset, and at most 2-3 key controls.
- **Advanced on:** everything that exists today.
- **Moving any value away from a preset:** the choice shows "Custom" and nothing is lost.
- **Data:** presets live in one file, `companion/presets.py`, as `{module: {preset: {setting: value}}}`, so changing a preset never touches UI code.
- **Proposed meaning:**
  - Easy = forgiving: fewer costs, needs grow slowly, no fines, fewer inspections.
  - Medium = today's defaults.
  - Real = the researched numbers.
- I write the first tables. GPT can review whether Easy/Medium/Real feel right per module.

## 3. Economy progression

### All upgrades unlocked from the start
- The economy mod also sets the `unlock` level of truck parts and accessories to 0.
- It is built from the effective defs: game + DLC + active truck mods, merged with `mod_sources` so nothing is dropped. This is the 0.46.1 crash lesson.
- Skills stay vanilla.

### Bank trust
- The game's loan limit is per bank in the save (`loan_limit`, read by the save editor since 0.14).
- With the game closed, the app raises it in steps based on history:
  - game days in business;
  - profit over the last N weeks;
  - loans repaid on time.
- **Proposed tiers (tuned with ):**
  - first a small loan, taken for history;
  - after it is repaid while profitable, about 3x;
  - then up to the vanilla maximum, and more only for a long profitable record.
- Missed payments or losses lower the next limit.
- **Decision for the user:** this writes the save. It is the same kind of edit as the save editor: ATS closed, backup first.

### Owner-operator loyalty
- Per company, the app counts on-time, undamaged deliveries from the job events it already sees.
- Levels such as 3 / 8 / 15 loads give +x% pay. Late or damaged deliveries step you down.
- **Paying the bonus:**
  - (a) A live CREDIT to the bank, the mirror of CHARGE: compare-and-set and single player only.
    This is a new write, so it needs explicit approval, like T4 was.
  - (b) Credit it at the next sleep or save edit with the game closed. Slower, but no new live write.
- **"More offers":**
  - The game's offer generation is static in defs, so a per-company live change is not possible from the mod.
  - The closest is to raise the job-offer weight of companies you are loyal to when the economy mod is rebuilt (between sessions).

## 4. Road reactions

- **Potholes and hard bumps:**
  - The probe already measures vertical acceleration (the camera bounce uses it).
  - A spike over a threshold, at speed, fires "pothole":
    - the camera gives one extra jolt (the CAM module);
    - the driver says a react_pothole line, with a cooldown and variety;
    - the road surface (0.46) can make it more likely on worn / gravel roads, or feed driver comments.
  - No mod is needed. If GPT finds a pothole mod, its bumps simply trigger the same detection.
- **Roadside events (accident, police, breakdown, roadworks, animal):**
  - Depends on : whether event vehicles show up as stopped AI vehicles in the SPF vehicle list, or whether events are fixed map items.
  - Then the driver comments in the cab, and sometimes on the CB as a report ( CB lines).
  - Until then, the existing CB report keys stay.

## 5. Order (proposal)

1. **Now:** finish the crash test of the traffic mod (0.46.2) and the 0.45 test session.
2. **Presets + Advanced** on every page. Low risk, the biggest win for "scary when you open it first".
3. **Pothole reaction** (probe-side detection exists; needs the  lines + ElevenLabs).
4. **Module registry** + refactor of desktop_ui.py into modules + the first-start wizard.
5. **Economy:** unlock-all, then bank tiers (save edit), then loyalty (needs the CREDIT decision).
6. **Roadside reactions** after .
7. **Save editor** features from the TS SE Tool list, inside "Garage tools".
