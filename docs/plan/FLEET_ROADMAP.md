# Fleet — roadmap (2026-10-27)

the maintainer: "fa-mi si un roadmap cu implementarea fleet". Plan only — nothing is built until he says go.

## Where we are

- **F0 (exists, hidden):** `companion/fleet.py` reads a save, read-only: own trucks and trailers (model, plate, odometer),
  hired drivers (`driver_ai` units: skills, XP, state, assigned truck), the current job. It was a v5-only tab and
  left the UI with v5 (0.73.80).
- Known facts from real 1.60 saves:
  - a vehicle is identified by model + plate, because the `_nameless` ids change after a reload;
  - `odometer` keeps counting, so it works as age and usage;
  - a driver's wage is not stored as a rate, only the wages already paid (`profit_log_entry`).
- Already built that Fleet can reuse:
  - the ledger (per-profile expenses) and the game calendar with its day log;
  - CREDIT/CHARGE money writes, approved for any feature that is switchable, editable and realistic;
  - wear and repair tracking;
  - the save editor (game closed only);
  - Vocalis voices (dispatch voice CHAR_252) and the phone (SMS, notes).

## The idea in one line

The game runs a fleet with a few abstract numbers. Trucker Life makes it a **real small trucking company**: what each
truck and driver really costs and earns, the people behind the wheel, and the paperwork. It stays read-mostly and
writes money only through the switchable CHARGE/CREDIT.

## Decisions (the maintainer, 2026-10-27)

- No hired drivers today. Default pay = cents per mile, the real OTR norm (~$0.50–0.75/mi); percentage stays as an
  option per driver. Fleet money is taken for real (CHARGE). Fleet may write the save.
- **One fleet, with the vanilla menu** — "it must work together with the game's menu, NOT be separate":
  - **The game is the source of truth.** Hiring, firing, buying trucks, garages and assignments stay in the vanilla
    Company menu. Trucker Life never keeps a second roster: it reads the game's roster (trucks, drivers, garages, the
    game's own per-day profit log: revenue, wage, fuel, maintenance, distance per driver) from every save the game writes.
  - **Our layer adds what the vanilla menu does not have.** Real costs, the real pay model, people and events, all
    computed from the game's own numbers. The difference is taken by CHARGE (or given by CREDIT), so the bank balance
    in the vanilla menu shows the real result.
  - **Writes only when the profile is not loaded.** SPF has no access to the game's company data (only telemetry, log,
    console, world, camera, sound), and the game rewrites its save from memory. So a structural change (a driver quits,
    a raise, a truck out of service) is QUEUED and applied to the save when the game is closed, with a backup. Or it
    is turned into a request the player does in the vanilla menu ("Mike wants home time - give him a day off in
    Company > Drivers"). Never two versions of the same driver.
  - **The in-game overlay** (the maintainer: "the Fleet menu also from the game, as an overlay") shows the same data as the
    app page, from the same snapshot, plus what is queued. Its buttons only do things that are safe live: read, plan,
    queue, CHARGE / CREDIT. The vanilla menu stays the place to hire, fire and buy.

## Phases

### F1 — Fleet page (read-only), v6 + v7
- A "Fleet" page with the trucks, trailers and drivers, and the garages they belong to.
- **History:** a snapshot at every save the app sees. Odometer deltas give "what each truck did, per game day"; they
  go into the calendar (day log kind `fleet`).
- Per truck: miles, age, the last driver, wear (where the save has it). Per driver: skills, XP, truck, state.
- No writes. Test: the maintainer's own profile with hired drivers, before and after one game day.

### F2 — The real money of a fleet
- Revenue per driver and truck, from the save's `profit_log` entries (what the game says each one brought in).
- **Real costs on top**, all editable, with presets from real US small-carrier numbers (a GPT research request):
  - Per truck: insurance (liability + cargo + physical damage), IRP plates, IFTA fuel tax, the payment or lease, maintenance
    per mile (from 's wear work), tires.
  - Per driver, a pay model chosen per driver:
    - cents per mile (OTR);
    - percentage of the load;
    - hourly + per leg (the Hub Group drayage grid we have).
    - Plus per diem, sign-on bonus and holiday premium.
- A P&L per truck and per driver: "the game says +$X, the real business made +$Y". Money is charged weekly (payroll)
  and monthly (insurance, plates) through CHARGE. It can be switched off, so it is shown only.
- Test: a week of game time with 2 hired drivers; the numbers match the ledger and the calendar.

### F3 — Drivers are people
- Home time and morale: weeks out lower morale; time at the home garage brings it back. This ties to the brief's
  "morale after X days away".
- Events with a cost or a gain, rare and from ranges (never fixed):
  - a speeding ticket, a breakdown on the road, a cargo claim, a DOT inspection (passed or out of service);
  - a driver asks for a raise, a driver quits.
- **Phone:** drivers text you (SMS), dispatch calls on the Vocalis voice, and the calendar notes it.
- Hiring and firing stay in the game. A driver who "quits" is a message plus a suggestion, not a save edit
  (decided in F4).

### F4 — Garage tools (optional, ATS closed)
- Through the save editor, with a backup and only while ATS is closed:
  - move a driver or truck between garages;
  - set a truck's real-life service (wear reset, money charged);
  - apply "quit / hired" decisions from F3.
- Decide first: are save writes for Fleet OK (as for profile unlock)?

### F5 — Company Driver mode (separate, later)
- You drive for someone else's fleet: paid by the Hub Group style grid, the company pays fuel and repairs. The ledger
  shows "as an employee you would have earned $X" next to owner-operator. Notes-only today (memory: the weekly
  paycheck is hard to make in game).

## Order and size

| Phase | What | Size | Depends on |
|---|---|---|---|
| F1 | Fleet page + history | medium | fleet.py, save watcher |
| F2 | real costs + P&L + CHARGE | large | F1, GPT research (cost presets) |
| F3 | people + events + phone | medium | F2, Vocalis / ElevenLabs lines (GPT) |
| F4 | garage tools (save writes) | medium | the maintainer's OK on save writes |
| F5 | Company Driver mode | large | separate decision |

Module plan (Patreon): Fleet fits the **Career** module. F1 can stay free as a teaser.

## Questions for the maintainer before F1
1. Do you play with hired drivers now? How many, and which garages?
2. Pay model default: cents per mile, or percentage?
3. Fleet money: charged for real (CHARGE), or shown only at first?
4. Save writes for Fleet (F4): yes, or keep it read-only forever?
