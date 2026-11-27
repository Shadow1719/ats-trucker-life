"""How much light falls on what the driver holds (the clipboard, the nozzle, the pressure washer) - from the game's
clock. Moved out of clip_form.py 2026-11-10 so the washer (the walk addon) does not need the clipboard's files."""
from __future__ import annotations


def ambient(game_minute, bad_weather: bool = False) -> float:
    """How much light falls on what you hold, 0.12 at night - 1 by day (the game's clock; dawn and dusk between)."""
    if not isinstance(game_minute, (int, float)):
        return 1.0
    h = (game_minute % 1440) / 60
    if 7.5 <= h < 18.5:
        a = 1.0
    elif h >= 20.5 or h < 5.5:
        a = 0.12
    elif h < 7.5:
        a = 0.12 + 0.88 * (h - 5.5) / 2
    else:
        a = 1.0 - 0.88 * (h - 18.5) / 2
    return max(0.12, a * (0.75 if bad_weather else 1.0))
