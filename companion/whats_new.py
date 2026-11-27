"""2026-11-05 (the maintainer: "I want a log of the changes in the current version"): what changed, in the players' words, newest
first. The About window shows it, and the update banner shows the newest entry's lines. The developer's own record is
CHANGELOG.md; this is the short version a player reads. Add an entry with every build that goes out."""
from __future__ import annotations

# 2026-11-06 (the maintainer: "all of it visible, with Coming soon - it keeps people hooked"): a line that belongs to one addon
# is marked Coming soon where that addon is not in the app (the public release has weather + radio only)
FIRST_PUBLIC = "0.75.0"     # SemVer from here on (docs/VERSIONING.md)
ADDON_OF = {   # (version, line index) -> the addon the line is about; a line not here is the app's own
    ("0.82.0", 0): "economy", ("0.82.0", 1): "mechanical", ("0.82.0", 2): "walk",
    ("0.80.0", 0): "hours",
    ("0.79.2", 0): "weather", ("0.79.2", 1): "weather", ("0.79.2", 2): "hours",
    ("0.79.1", 0): "walk", ("0.79.1", 1): "hours",
    ("0.78.3", 1): "skies", ("0.78.3", 2): "walk",
    ("0.78.2", 2): "game_mods", ("0.78.2", 3): "walk",
    ("0.78.1", 1): "needs", ("0.78.1", 2): "sleep",
    ("0.78.0", 0): "walk", ("0.78.0", 1): "weather",
    ("0.75.1", 0): "weather",
    ("0.74.25.101", 0): "weather", ("0.74.25.101", 1): "weather",
    ("0.74.25.100", 0): "economy", ("0.74.25.100", 1): "economy",
    ("0.74.25.99", 0): "weather",
    ("0.74.25.98", 0): "sleep", ("0.74.25.98", 1): "sleep", ("0.74.25.98", 2): "skies",
    ("0.74.25.97", 0): "walk", ("0.74.25.97", 1): "weather", ("0.74.25.97", 2): "radio",
    ("0.74.25.96", 0): "needs", ("0.74.25.96", 1): "hours",
    ("0.74.25.95", 0): "phone", ("0.74.25.95", 1): "phone", ("0.74.25.95", 2): "walk", ("0.74.25.95", 3): "weather",
    ("0.74.25.94", 0): "needs", ("0.74.25.94", 1): "needs", ("0.74.25.94", 2): "needs",
    ("0.74.25.94", 3): "mechanical", ("0.74.25.94", 4): "mechanical",
    ("0.74.25.93", 3): "mechanical", ("0.74.25.93", 4): "mechanical", ("0.74.25.93", 5): "hours",
    ("0.74.25.91", 1): "walk",
    ("0.74.25.90", 2): "weather", ("0.74.25.90", 3): "weather",
}

NOTES: tuple = (
    ("0.83.0", "2026-11-11", (
        "CB: the in-cab device voices (tachograph, navigator, dispatch) no longer talk on the CB - no more random numbers.",
        "CB: other drivers are angry only after a real lane change in front of them, not for a key tap or a curve.",
        "Traffic follows real US hourly counts: quiet nights with mostly trucks, busy afternoons; right after a sleep.",
        "Skies: no more sudden sky changes in nice weather; the game's own sky changes blend slowly.",
        "Refuelling on foot: the camera stays where you started; you pay and get the rewards card when the nozzle goes back.",
        "The rewards card goes into the reader by its short side.",
        "The fuel nozzle and the pressure washer are solid - the worn spots no longer show the world through them.",
        "On foot you can step up kerbs.",
        "The pre-trip starts at the front of the truck, away from the cab door.",
        "The fridge and the microwave only when you stand.",
        "The old shopping key is gone: shop at the store's door.",
        "Pressure washer in your hands, with a grip for high and low; the Defroster in the X ring for the glass graphics.",
    )),
    ("0.82.1", "2026-11-09", (
        "A knock on the window shows on screen wherever you are in the cab, with an Answer button (or F) that takes you to the seat.",
        "No parking ticket in a stop you made for a flat tyre.",
        "The microwave is done at the beep (one cycle of its sound) and is heard only in the cab.",
        "Every sound of the app comes from one place in the game: the driver, the dash, the phone, the CB.",
        "The radio is much quieter and muffled outside the closed cab.",
        "On foot: a wider area (75 m) on the game's own ground, buildings and walls stop you.",
        "In the cab: turn your head all the way round; the couch, the bunk and getting out wait for the seat move to end.",
        "The weigh station notice only when you were on the scale, once.",
    )),
    ("0.82.0", "2026-11-09", (
        "Refuel on foot (test): take the nozzle at the pump, walk to the truck's left side, hold F at the filler, put the nozzle back. The Enter on the station's marker is off while this is on.",
        "The pre-trip: (F) at the left front wheel, any order. The clipboard is a real picture with the form printed on it, it reacts to the light and has some weight when you move.",
        "On foot: middle click hides what you hold, left click is the headlamp, hold right click to zoom.",
        "Updates are now for paying Patreon members.",
    )),
    ("0.81.0", "2026-11-09", (
        "The app tells you when it is not ready: before you start the game, or in game, if a part is still being installed or files are missing. A Live log button shows what it is doing.",
        "Nothing happens by itself any more: no eating, drinking or shopping on its own. Use the ring, the inventory and the shop door. The pre-trip starts from a prompt.",
        "The pre-trip no longer ends on a waiting screen: a few minutes pass when you climb back in.",
        "Fixed: the tyre thumps' sound, one long stop per stop, sudden sky changes, the shop door out of reach, the prompts showing through waiting screens.",
        "The flat tyre says which wheel it is. The patrol car leaves after the stop.",
    )),
    ("0.80.0", "2026-11-06", (
        "Every time skip shows a waiting screen: an animated icon of what happens, why you wait and a clock that runs.",
        "Things lost when the app was split into addons work again: the police scenes, the step / door / belt sounds, the cab's prompts, the supplies' restock, the pump's loyalty, the season hint.",
        "Dock waits start only when the game loads or unloads your cargo.",
        "The map's truck arrow sits on the truck again.",
    )),
    ("0.79.2", "2026-11-06", (
        "Live weather now reaches the game by default: rain on the radar means rain in game.",
        "No more \"low sun ahead\" warnings in the dark when the real-day mod sets the game's date.",
        "Dock waits explain themselves: why you wait, until when, how long loading takes - and detention says why it pays.",
    )),
    ("0.79.1", "2026-11-06", (
        "Walking on foot: the view no longer sways back and forth after you get out.",
        "Dock waits: no more hours-long waits because a city's name looked like a port (Portland).",
    )),
    ("0.79.0", "2026-11-06", (
        "Addons now update on their own, without a new app version - free and paid ones.",
    )),
    ("0.78.4", "2026-11-06", (
        "The paid addons are on sale: 5 USD each, one payment, yours on up to 3 PCs.",
    )),
    ("0.78.3", "2026-11-06", (
        "Addon updates now go in when the app starts again - no more 'does not match its signature' errors.",
        "Skies: the storm sky pictures are downloaded again when they are missing - no more purple sky.",
        "Walking on foot is smooth at any frame rate, also with temporal anti-aliasing (TAA).",
    )),
    ("0.78.2", "2026-11-06", (
        "Fixed: sitting back down in the seat no longer switches the parking brake.",
        "Fixed: your settings are kept when the app updates.",
        "Our mods: the Generate button is back.",
        "Fixed: standing in the cab, you can turn your head both ways.",
        "Settings > General: three looks for the prompts in the game.",
    )),
    ("0.78.1", "2026-11-06", (
        "Fixed: the game could crash a few seconds after you slept.",
        "Fixed: after the game restarted with the app open, the cab had no Get up / Get out prompts.",
        "Sleep from the ring: the sleep menu opens at once.",
    )),
    ("0.78.0", "2026-11-06", (
        "Walking on foot: at night the cab light comes on when you get up and goes off when you sit down.",
        "Live weather: the low sun in your eyes is told on the phone - lower the sun shade on that side.",
    )),
    ("0.77.0", "2026-11-06", (
        "Works on ATS 1.62 as well as 1.61; if something is not ready for your game version yet, the app tells you.",
    )),
    ("0.76.1", "2026-11-06", (
        "Addons: the paid addons show Buy · soon - they are not on sale yet.",
        "Addons: Physics and Brakes & weight are one addon now, Brakes & weight - one switch puts its brakes in the game.",
    )),
    ("0.76.0", "2026-11-06", (
        "Get the news of every update by email: join for free on Patreon (Get free update emails, on top of What's new).",
        "Send to Trucker Life support (Settings > General): your diagnostics reach us in one click, you get a code to "
        "post in #bug-reports.",
    )),
    ("0.75.1", "2026-11-06", (
        "The map in a maximized window: no blank band on the left any more at the widest zoom.",
    )),
    ("0.75.0", "2026-11-06", (
        "The first public release of Trucker Life: Live weather & map and Local radio.",
        "The real weather where you drive, in the game's sky and on a live radar map with a day / night look.",
        "About 1 400 real US / Canada radio stations, heard where their signal reaches.",
    )),
    ("0.74.25.101", "2026-11-06", (
        "The map has a day / night button: automatic (the game's sun), day or night.",
        "The map draws its tiles ahead in the background - round the truck first, then the whole game area.",
    )),
    ("0.74.25.100", "2026-11-06", (
        "Real Economy is here as a free addon: diesel prices, the pump and loyalty cards, insurance, the ledger, the "
        "bank, the load market.",
        "The pump's card terminal shows with the free core too.",
    )),
    ("0.74.25.99", "2026-11-06", (
        "Our own map, drawn by the app from OpenFreeMap - a real dark map, the same on the phone.",
    )),
    ("0.74.25.98", "2026-11-06", (
        "New free addons: Sleep anywhere, Skies & tornadoes, Game mods, Save editor & new profile.",
        "Sleeping works with the free core too (the hours dial).",
        "The storm skies' pictures come once with this update (76 MB), not with every update.",
    )),
    ("0.74.25.97", "2026-11-06", (
        "Looking out of the window while you park no longer puts the parking brake on.",
        "The map has its own button for the green line of the roads you drove.",
        "The radio skips stations that only play a 'not available in your country' loop.",
    )),
    ("0.74.25.96", "2026-11-06", (
        "Paid addons now update by themselves for Patreon dev members too (they stayed on an old version - the cab "
        "door, the needs and the CB are fixed with the new ones).",
        "Hours & Logbook is here: the duty status and its log, the pre-trip with Mechanical, dock waits, truck stop "
        "parking.",
        "The actions ring shows the items of every addon you have (CB reports, the scale, the shop, the pre-trip).",
        "Our prompts no longer show over the game's own screens (Job completed).",
        "The diagnostic file is named TruckerLife-diagnostic.",
    )),
    ("0.74.25.95", "2026-11-05", (
        "The phone in the cab shows your map again: with a paid addon it could show an old map from another install "
        "(the truck elsewhere, an old radar). The game's cities reach the map calibration again too.",
        "The phone's dark map: thin roads as the map draws them (no thick beaded lines), fewer wind arrows.",
        "The cab camera turns as far as before again (0.74.25.94 had limited it).",
        "The map places the truck better on map mods whose town names are spelled a little differently.",
    )),
    ("0.74.25.94", "2026-11-05", (
        "Driver's needs and the CB work again in this app: both stopped on every tick when the old window was not "
        "there. Found by an independent review of every addon on its own; 14 fixes in all.",
        "Switches of an addon you have (inventory, the needs' ring, the kitchen, Daylight) are no longer turned off "
        "at every start.",
        "The needs' ring (Z) works without the Radio addon; the door's Get out works without Hours & Logbook.",
        "The pulls on the steering from crosswind gusts and slides are in the LAB until the wind can also be seen and "
        "heard. Ice and frost warnings stay.",
        "Maintenance works without the Driver's needs addon (it uses the game's own truck name).",
    )),
    ("0.74.25.93", "2026-11-05", (
        "Settings > General > Updates: Check now and Install update. While the app runs it also looks for a new version "
        "every 3 hours, and it never installs one by itself while ATS is running.",
        "About: this list of changes, and the real-world research each addon is built on.",
        "Fixed: Export diagnostics could stay on \"Packing the diagnostics zip\" for ever. One error in the background "
        "stopped every later answer (the export, the update check) - now it is logged and the rest go on.",
        "Fixed: the Maintenance card and \"Every gameplay card back to Default\" showed an error with the Mechanical "
        "addon.",
        "Fixed: with the Mechanical addon, flat tyres, road grip, the spare tire and the service book only ran together "
        "with Hours & Logbook - now they run on their own.",
        "Pre-trip inspection needs the Hours & Logbook addon (it is part of the driver's hours). Until that addon is "
        "here, its card is not shown instead of a switch that does nothing.",
        "Every addon checked to work on its own: none of them stops or shows an error because another addon is off "
        "or not bought - each one only does more when the others are there.",
    )),
    ("0.74.25.92", "2026-11-05", (
        "The app is TruckerLife.exe now. Your Desktop and Start menu shortcuts follow it by themselves.",
        "Windows > Apps shows the version you really have.",
    )),
    ("0.74.25.91", "2026-11-05", (
        "Settings: every gameplay card is on Default (the real values) or Custom (every value yours). One button at the "
        "top puts every card back to Default.",
        "The old cab camera card is gone - MotionCab moves the driver's head.",
        "A new README next to the app: what Trucker Life is, the addons, updates and where your data is.",
    )),
    ("0.74.25.90", "2026-11-05", (
        "The bar at the bottom shows the addons; Patreon supporters see no promotion at all.",
        "About (the i at the top): the version, the links and the third-party notices.",
        "The map is bright by day and dark at night with the game's sun, fading in a few seconds.",
        "Daylight (sunrise and sunset moving with the seasons) is part of Live weather & map.",
        "Every addon has its icon; the Settings list stays in place when you scroll.",
    )),
    ("0.74.25.88", "2026-11-05", (
        "Updates restart the app cleanly - no command window left open.",
        "Updates come from Trucker Life's own server, signed.",
        "Addon cards show their state at a glance: active, waiting for a restart, off, can't run, not owned, coming soon.",
    )),
)


def entries(limit: int | None = None, present: set | None = None) -> list[dict]:
    """[{version, date, lines, soon}], newest first. present: the addons in this app (None = every one, the dev
    tier); soon[i] = line i is about an addon not here (shown with Coming soon)."""
    rows = [{"version": v, "date": d, "lines": list(lines),
             "soon": [present is not None and ADDON_OF.get((v, i)) is not None and ADDON_OF[(v, i)] not in present
                      for i in range(len(lines))]} for v, d, lines in NOTES]
    return rows[:limit] if limit else rows


def notes_for(version: str) -> str:
    """One version's lines as plain text (the update banner, the release's notes)."""
    for v, _d, lines in NOTES:
        if v == version:
            return "\n".join("- " + x for x in lines)
    return ""
