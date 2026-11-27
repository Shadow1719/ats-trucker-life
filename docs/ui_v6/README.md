# UI v6 concept "Shift" - mockups only (no code yet)

Rendered HTML (Chromium), sample data. Not built; waiting for the player's choice.

| Image | Idea |
|---|---|
| 1_shift.png | The home page is the day itself: one sentence for the next stop, the shift as a timeline (solid = what happened, dashed = what the app expects), the needs projected forward, the deadline and the 14-h window on the same axis. |
| 2_cmdk.png | Ctrl K: every setting, action and check in one search - toggle in place, run an action, ask the app why. |
| 3_wallet.png | Money as a bank statement: balance + 30-day line, where it went, one statement with pending charges. |
| 4_driver.png | The logbook drawn like a paper log (4 lines, one line through the day), the needs as rings, what is in the cab. |
| 5_settings.png | Settings as sentences with the editable parts in green, one "how real" level for all pages, changes that need ATS closed collected in one bar. |

Different from v5 in structure, not only colour: top navigation instead of a rail, time as the main axis (v5 is
panels of the present), search as the main way to reach settings, sentences instead of forms.

Tk cannot draw this (blur, gradients, smooth rings, real typography). The plan for v6 is HTML/CSS in a native window
(WebView2, built into Windows 10/11) fed by the app's existing local server (phone_web); the same pages can then serve
the phone. v5 (Tk) stays as the fallback.

Player's wish (2026-10-14): in the end every UI (v5 Tk, v6 "Shift", v7 "Logbook") is in the app and can be switched
(one data layer, several skins).

**Built in 0.57** (`companion/web/v6/`, `companion/ui_web.py`, `companion/ui_state.py`): live captures with demo data in
`live_shift.png` / `live_pages.png`. Not in the build: projected needs (the app does not guess their future), the
"one stop covers all" suggestion and the 14-h window (the app does not know the route ahead or that window).
