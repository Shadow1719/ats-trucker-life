# UI v7 concept "Logbook" (retro) - mockups only (no code yet)

Rendered HTML (Chromium), sample data. The app as a paper driver's log on a desk, with an old-school LCD unit where a
screen is needed. Fonts are the ones on the machine (FreeMono typewriter, serif italic "pen", Unifont on the LCD);
the 7-segment digits are drawn by `seg.py`.

| Image | Idea |
|---|---|
| 1_drive.png | The DOT daily log form filled in by pen: header fields, the 24-h grid with one line through the day, totals, remarks at each change of status, the app's plan pencilled in; a sticky note for the next stop. The LCD unit: driving time left (7-segment), break / window, the needs as LCD bars, the bank, status LEDs, the in-game keys as hardware buttons. Paper index tabs = navigation. |
| 2_money.png | An expense ledger page (debit / credit, a PENDING stamp), a VFD bank display, the real receipts clipped next to it. |
| 3_setup.png | Settings as a pre-trip checklist on a clipboard: ticks and handwritten values, a rotary knob for Easy / Medium / Real, the rubber stamp = Restore defaults. |

Player's wish (2026-10-14): in the end every UI (v5, v6, v7) is in the app and can be switched.

**Built in 0.57** (`companion/web/v7/`): live captures with demo data in `live_drive.png` / `live_pages.png`. On
Windows the pen is Ink Free / Segoe Print, the typewriter Courier New, the LCD Consolas (all part of Windows).
The paper log draws what the app knows: driving and not driving (no separate sleeper / on-duty data yet).
