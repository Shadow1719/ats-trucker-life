# UI v5 "Night cab"

Own design after  (four mockups reviewed, none copied). Screens here are real captures of the Tk app with
sample data (`ATS_UI_DEMO=1`), not mockups.

**Idea:** the app answers one question first - *what do I do now?* - then shows the instruments.

| Page | What it shows |
|---|---|
| Drive | One verdict on top (red / amber / green, "+N more"), hours dial, the driver's needs with what is in reach, bank and pending costs, the load, CB 19 and the latest events, the in-game keys. |
| Driver | Logbook (today / week / two weeks), the body (pain marks), every supply (in reach / stored / bag), the last 24 game hours as a timeline. |
| Truck | Diagnostics and damage (the old LIVE left column). |
| Money | The ledger. |
| Setup | Search every setting by name, one card per settings page (switch + level). "All settings" opens the pages with a side list. |
| More | Activity & logs, save editor, fleet. |

**Verdict priority** (`companion/ui_model.py`, tested in `test_ui_model.py`): no game / multiplayer → over the hours →
falling asleep / hours gone → stretch break → the highest need (the advice follows what is in reach / stored / none)
→ plan the stop (≤ 1:30 left) → speeding → resting / food waiting / keep rolling. Red always beats amber.
Max sleepy never suggests coffee.

Nothing in the logic changed: the old widgets still exist (the old LIVE right column is kept but not shown); the new
pages only read the state once a second.

Screens: `python -m companion.ade desktop` with `ATS_UI_DEMO=1` (`ATS_UI_DEMO_PAGE=driver|setup|truck|...`,
`ATS_UI_DEMO_SCENE=tired`, `ATS_UI_DEMO_SEARCH=shower`). Demo data is never saved.
