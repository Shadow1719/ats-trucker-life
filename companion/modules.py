"""0.74.26 (docs/MODULAR_BASE.md; the maintainer 2026-11-02: "everything modular and working even when something is missing;
Base holds the base, the rest are addons on it" + "Base must hold code ONLY for its features"): what each module owns.

The host is the app itself (process, settings, the core link, updates, keys, the window). A module owns Settings cards,
its own settings keys, the companion files only it needs, the radial items it adds and the core parts it needs. A
build ships the host plus the modules of its edition; tools/deploy/base_build.py prunes everything else out (files,
cards, defaults, strings) and fails when anything outside the list gets in.

Nothing here imports a feature: it is only the list, so the host and the build tools can read it anywhere."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Module:
    id: str
    tier: str                       # "base" = in the free app; "paid" = a paid addon (licence or the dev tier); "dev"
    features: tuple = ()            # the Settings cards it owns (settings_schema Feature ids)
    files: tuple = ()               # companion modules it needs that the host does not (import names, no "companion.")
    radial: tuple = ()              # the radial ring items it adds (radial_ui.ACTIONS)
    core: tuple = ()                # the core parts it needs (the core's TL_* build flags, docs/MODULAR_BASE.md)
    # 0.74.26 (docs/FRAMEWORK.md; the maintainer 2026-11-03: "everything an addon, so you take out what you don't want"):
    mixins: tuple = ()              # "file.Class" the app class gets while this addon is on (feature_addons.compose)
    removable: bool = False         # a free addon of the Framework: in by default, can be switched off / removed
    name: str = ""                  # its name in the Addons tab
    requires: tuple = ()            # other addons it cannot run without
    core_off: tuple = ()            # what the core is told (each game connection) while this addon is off
    assets: tuple = ()              # its own files under companion/assets (they ship in the addon, not the Framework)
    data: tuple = ()                # 2026-11-04: its own files under companion/data (the same)


HOST = Module(
    "host", "base",
    # 0.74.26 (the maintainer): "New profile" becomes an addon - out of the host
    # 2026-11-04 (the maintainer: "the Framework must be empty"): "quiet" went to the QoL addon (qol_ui.py)
    features=("general", "look", "display", "startup", "updates", "keys", "game_plugins"),
    core=("LINK", "KEYS"),
)

MODULES = (
    Module("weather", "base",
           # 2026-11-05 (the maintainer: "put Daylight in Live weather"): the daylight mod (daylight_ui.py)
           features=("live_wx", "map_cover", "game_wx", "storm", "wx_fog", "alerts", "daylight",
                     "season"),                           # 0.80.0: the seasonal hint (season_ui, from the lab)
           files=("live_ui", "sun_glare", "live_weather", "game_weather", "game_weather_ui", "weather", "weather_fusion",
                  "radar_weather", "cloud_weather", "wx_alerts", "temp_profile", "map_view", "geo",
                  "wind_grid", "wind_ui", "daylight_ui", "daylight_mod", "season_ui"),
           core=("WEATHER",),
           mixins=("live_ui.LiveMixin", "game_weather_ui.GameWeatherMixin", "wind_ui.WindMixin",
                   "daylight_ui.DaylightMixin", "season_ui.SeasonMixin"),
           removable=True, name="Live weather & map"),
    # 2026-11-04 (the maintainer: "radio as an addon with the radial - a clean Framework"): the ring (Z / X) comes with it
    Module("radio", "base",
           features=("radio", "radial_x"),
           files=("radio_ui", "radio_player", "radio_tuner", "radio_logo", "radio_ring", "radial_ui",
                  "radial_plan"),
           radial=("radio", "radio_next", "radio_prev"),
           core=("SND", "RADIAL"),
           mixins=("radio_ui.RadioMixin", "radial_ui.RadialMixin"), removable=True, name="Local radio"),
    # 2026-11-04 (the maintainer: "a clean Framework"): MotionCab's cab camera comes with Walking (spf_components, which
    # installs SPF itself, stays in the Framework)
    Module("walk", "base",
           features=("walk", "hold"),
           assets=("forks/truck_dirt.zip",               # 2026-11-09: our Truck dirt build, for the wash on foot
                   "walk/washer_*"),                     # 2026-11-10: the pressure washer in the hands
           files=("cab_door", "motioncab_ui", "truck_wash", "wash_ui", "tyre_sync"),   # 2026-11-07: the wash (LAB)
           data=("truck_washes.json",),          # 2026-11-10: the game's truck wash halls (the wash bay)
           core=("WALK", "HOLD", "CAB"),
           # 2026-11-05 (the maintainer: "all the paid addons and the only ring items are the radio's"): each addon names
           # its own ring items - Base shows only those of the addons that are here (radial_ui._radial_chosen)
           radial=("mc_seat", "cab_light"),      # 2026-11-07 LAB: the cab light (cab_door.cab_light_toggle)
           mixins=("cab_door.CabDoorMixin", "motioncab_ui.MotionCabMixin", "wash_ui.WashMixin"), removable=True,
           name="Walking on foot"),
    # the maintainer 2026-11-02: the tachograph in Base - its warnings and voice only (the fines live in the inspections module)
    Module("tacho", "base",
           features=("tacho",),
           files=("tacho_ui",),
           core=(),
           # the maintainer 2026-11-03: "the tacho voice in the tacho addon - a complete package" (the clock stays in the host)
           mixins=("tacho_ui.TachoMixin",), removable=True, name="Tachograph",
           assets=("tacho_voices",)),
    # the maintainer 2026-11-02: "the drawn phone can stay" (+ the vent phone once it works): home + map, the tacho / weather /
    # region notes; the driver, CB and wallet pages and the phone in your hand come with their addons
    Module("phone", "base",
           features=("phone", "phone_cab", "phone_notes"),
           files=("actions_phone", "phone", "phone_map"),
           core=("PHONE",),
           mixins=("actions_phone.PhoneActionsMixin",), removable=True, name="Phone",
           core_off=("HUDCFG 0 3 1 1.00 0",)),       # the core draws its phone until told otherwise
    # the maintainer 2026-11-02: the free generated mods into Base - first the brakes on the physics in use (physics_ui.py)
    Module("physics", "base",
           features=("physics",),
           files=("physics_ui", "physics_mod", "mod_bundle", "sii_text"),
           mixins=("physics_ui.PhysicsMixin",), removable=True, name="Brakes & weight"),
    # the maintainer 2026-11-02: the same realism settings of the game for every Trucker Life player (game_settings.py)
    Module("gamesettings", "base",
           features=("game_settings",),
           files=("game_settings",),
           mixins=("game_settings.GameSettingsMixin",), removable=True, name="Realistic game settings"),
    # the maintainer 2026-11-03: every city and truck dealer open from the start, roads left to discover (open_world.py)
    Module("openworld", "base",
           features=("open_world", "adr_course"),        # dev 2026-11-07 (LAB): the ADR course at the agency
           files=("open_world", "save_unlocks", "save_io", "adr_course", "adr_course_ui"),
           mixins=("open_world.OpenWorldMixin", "adr_course_ui.AdrCourseMixin"), removable=True, name="Open world",
           data=("agencies.json", "adr_questions.json")),
    # the maintainer 2026-11-03: "graphics close to Snowymoon, without its ghosting and weight" - ReShade with Barbatos (MIT) /
    # NiceGuy (CC0) from their authors, three levels (visuals_ui.py, shader_packs.py; Phase A of the visuals plan)
    Module("visuals", "base",
           features=("visuals",),
           files=("visuals_ui", "shader_packs", "reshade_setup", "reshade_link",
                  "look_link"),                      # 2026-11-10: TruckerLifeLook's weather file + the defroster
           radial=("defrost",),
           mixins=("visuals_ui.VisualsMixin", "look_link.LookLinkMixin"), removable=True, name="Light & visuals"),
    # 2026-11-04 (the maintainer: "the Framework must be empty", then "a QoL addon: small fixes that change nothing in the
    # gameplay"): the game's pop-ups off, the closed windows - each its own switch (qol_ui.py; quiet_game.py, the
    # config.cfg reader, stays in the Framework). Free.
    Module("qol", "base",
           features=("quiet", "window_block"),
           files=("qol_ui",),
           mixins=("qol_ui.QolMixin",), removable=True, name="Quality of Life"),
    Module("promo", "base",
           features=("promo",),
           files=("promo", "promo_ui")),
    # 2026-11-05 (the maintainer: "make them available - all of them for the next update"): the dev app's free addons into Base.
    # Hours & Logbook: the duty status and its log, the pre-trip's duty side, the yard / PC, the dock waits, the
    # truck stops' parking, the calendar log (duty_ui also carries the sleep dial - Sleep anywhere's cards need it)
    Module("hours", "base",
           features=("parking", "duty", "cal_log", "waits", "long_stop"),
           files=("actions_hours", "duty_ui", "duty", "waits_ui", "sleep_menu"),
           mixins=("actions_hours.HoursActionsMixin", "duty_ui.DutyMixin", "waits_ui.WaitsMixin"),
           radial=("pretrip", "noloads"),
           data=("parking_texts.csv",),                     # 0.80.0 (split audit): the parking lots' texts
           removable=True, name="Hours & Logbook"),
    # 2026-11-06: Sleep anywhere - the hours dial and the sleep key (duty_ui's, Hours') are on only with this addon;
    # its card and the ring's Sleep. The bunk camera card stays out of Base (the cab camera is held off there).
    Module("sleep", "base",
           features=("sleep",),                           # 2026-11-10: the bunk camera gone with the old cab camera
           files=("actions_sleep",),
           mixins=("actions_sleep.SleepActionsMixin",),
           requires=("hours",),
           radial=("sleep",),
           removable=True, name="Sleep anywhere"),
    # 2026-11-06: Save editor & new profile - Start the game, a profile's keys / settings / mod order carried to a new
    # one (profile_ui.py). The money / XP editor is the old Tk one (dev) - not in Base yet.
    Module("save_editor", "base",
           features=("newprofile",),
           files=("profile_ui",),
           mixins=("profile_ui.ProfileSetupMixin",),
           removable=True, name="Save editor & new profile"),
    # 2026-11-06 (the maintainer: "Mods & game files is empty - I need the Game mods addon"): our mod parts generated on the
    # player's PC from the game + the mods in use, Our mods' Generate. The engine smoke, the Mods menu / settings stay
    # in the lab (not seen in game yet); Mods found names other makers' mods - never in Base (i18n_cut DENY_KEY)
    Module("game_mods", "base",
           features=("park_mod", "traffic_mod", "rstop", "rain_mod", "seat", "bundle", "cargo"),
           files=("actions_gamemods", "actions_mods", "cargo_mod", "light_mod", "seat_mod", "stop_mod",
                  "weather_mod", "smoke_mod"),
           mixins=("actions_gamemods.GamemodsActionsMixin", "actions_mods.ModsActionsMixin"),
           assets=("cargo", "smoke"),       # New cargo's catalog and icons (cargo_mod.ASSETS); 0.80.0: smoke_mod's sprites
           removable=True, name="Game mods"),
    # 2026-11-06: Skies & tornadoes - the storm / tornado skies held while a real alert lasts (sky_ui.py); their 4k
    # pictures come once as a signed data pack (sky_pairs), the 16K one as before (sky_hd)
    Module("skies", "base",
           features=("skies",),
           files=("sky_ui", "sky_mod"),
           mixins=("sky_ui.SkiesMixin",),
           requires=("weather",),
           removable=True, name="Skies & tornadoes"),
    # 2026-11-06: Real Economy - diesel prices, the pump and its loyalty cards, insurance, the ledger and the driver
    # record, the bank, the load market, the economy mod (the used trucks' mod: later - its skins are 177 MB)
    Module("economy", "base",
           features=("ins_premium", "live_charge", "truck", "prices", "loyalty", "pump", "foot_fuel", "econ_mod",   # economy: a Dev Tools card
                     "market_day", "market", "bank"),         # used_fleet: its 177 MB of skins need a data pack first
           files=("actions_economy", "pump_ui", "foot_fuel", "foot_fuel_ui", "insurance_ui", "ledger_ui", "economy", "economy_mod", "fuel_prices",
                  "credit", "insurance", "loyalty", "live_charger", "used_truck_mod", "used_truck_catalog",
                  "used_truck_skins"),
           mixins=("actions_economy.EconomyActionsMixin", "pump_ui.PumpMixin", "foot_fuel_ui.FootFuelMixin", "insurance_ui.InsuranceMixin",
                   "ledger_ui.LedgerMixin"),
           assets=("cards", "sounds/pump", "needs/nozzle_*"),
           data=("gas_stations.json", "pumps.json", "truck_fillers.json"),
           removable=True, name="Real Economy"),
    # 2026-11-04 (the maintainer: step 4): the paid addons - signed packages ("licence": true) loaded only with a licence on
    # this PC or the dev tier (his Patreon account); their game parts are in the FULL core (served to licensed PCs).
    # files = what their mixins reach that the Framework and the free addons do not (tools/deploy/base_build.py
    # paid_modules() checks it: no module shared between two of them)
    Module("needs", "paid",
           features=("needs", "inventory", "radial", "supplies", "shop", "condition", "reactions",
                     "cab_kitchen",                      # 0.80.0: the cab's prompts (in no addon: locked in Base)
                     "phone_web"),                       # 0.80.0: the phone in your hand (paid-10; in no build)
           files=("phone_web",),
           mixins=("actions_needs.NeedsActionsMixin", "inventory_ui.InventoryMixin", "kitchen_ui.KitchenMixin",
                   "shop_ui.ShopMixin", "radial_ui.RadialMixin"),    #  S07: its own ring (Z), radio or not
           assets=("needs/act_*", "sounds/cab/kitchen", "inventory"),
           data=("cab_kitchen.json", "cabin_catalog.json", "shop_doors.json"),
           requires=("walk",),             # the cab kitchen's points stand with the walk's door / seat (cab_door.py)
           removable=True, name="Driver's needs & Cab life"),
    Module("mechanical", "paid",
           features=("pt_findings", "spare_tire", "flat_tyres", "grip", "pretrip", "maint",
                     "engine_smoke"),                     # 0.80.0: the engine smoke (in no build since the split)
           mixins=("actions_mechanical.MechanicalActionsMixin", "inspect_ui.InspectMixin", "flat_ui.FlatMixin",
                   "grip_ui.GripMixin", "maint_ui.MaintMixin", "ptf_ui.PtfMixin",   # 2026-11-05: both left duty_ui
                   "engine_smoke.EngineSmokeMixin"),
           files=("tyre_sync",),                          # 2026-11-07: the sync with our Tyre wear build (LAB)
           assets=("needs/insp_*", "sounds/cab/tyre", "forks/tire_wear.zip"),   # 2026-11-09: our Tyre wear build, for the sync
           data=("pretrip_findings.json",),
           removable=True, name="Mechanical problems"),
    Module("cb", "paid",
           features=("cb", "cb_rage", "cb_lib", "cb_wx"),
           mixins=("actions_cb.CbActionsMixin",),
           radial=("cb_police", "cb_accident", "cb_roadwork", "cb_traffic", "cb_debris", "cb_weather"),
           removable=True, name="CB Radio"),
    Module("law", "paid",
           features=("knock", "overweight", "traffic", "inspections", "lights",
                     "scenes"),                          # 0.80.0: the police scenes (in no addon: locked in Base)
           mixins=("actions_law.LawActionsMixin", "scenes_ui.ScenesMixin", "knock_ui.KnockMixin"),
           assets=("needs/act_police*", "sounds/cab/knock"),
           data=("knockers",),               # traffic_curves.json: the Framework's since 2026-11-06 (traffic.py is shared)
           radial=("weigh",),
           removable=True, name="Law & Road"),
)
PAID = tuple(m.id for m in MODULES if m.tier == "paid")

BY_ID = {m.id: m for m in MODULES}

# 0.74.26: a Base card's own line under its title (i18n keys)
BASE_HINT = {"game_plugins": "gp_hint_base", "phone": "hud_hint_base", "updates": "upd_hint_base"}
# 2026-11-05 (the maintainer: "a check for updates > update button in Settings somewhere"): the buttons a Base card keeps
# (every other Base card shows none); no version list - a downgrade must first know the player's ATS version
BASE_ACTIONS = {"updates": (("upd_check", "upd_check_now"), ("upd_install", "upd_install")),
                # 0.78.2 (the maintainer: "Our mods has no Generate - the ticks do nothing"): its buttons too
                "bundle": (("bundle_build", "bundle_build"), ("bundle_status", "om_refresh"))}

# 0.74.26 (the maintainer 2026-11-02: "Base does not get as many options as dev - only where really needed"): what a Base build's
# Settings show of each card. None = the card is gone (its switch keeps its value - on); a tuple = only these fields
# (looked up across all cards, so a field can move: the radio keys go to Keys, the update ticks to Startup).
BASE_VIEW = {
    "display": None,                     # stays as it is, on - no option to turn it off
    "game_plugins": (),                  # no switch: without SPF / the core the app does nothing (the maintainer) - a warning
    "look": None,                        # Base = the Dashboard look (v6); the v7 Logbook look is in the paid version (the maintainer)
    "updates": ("s.update_check", "s.update_auto"),   # 2026-11-05: its own card again - Check now / Install update
    "startup": ("sys.autostart", "sys.shortcut"),
    "keys": ("s.radio_key", "s.radio_vol_down_key", "s.radio_vol_up_key", "s.radio_seek_down_key", "s.radio_seek_up_key"),
    "camera": None, "walk": None, "hold": None,                                   # Camera & seat: gone
    "live_wx": None, "map_cover": None,                                           # Map & radar: gone (fixed defaults)
    "game_wx": None, "storm": None, "wx_fog": None, "alerts": None,               # Weather & skies: gone
    "radio": ("s.radio_genres", "s.radio_volume", "s.radio_game_gain", "s.radio_spk_x", "s.radio_spk_y", "s.radio_spk_z"),
    # the maintainer's Base test: "the phone has some debug buttons in the app" - the card without its Test buttons
    "phone": ("s.hud_phone_corner", "s.hud_toast_corner", "s.hud_scale", "s.hud_sound", "s.hud_sms_minutes"),
    "phone_notes": ("s.hud_n_hos", "s.hud_n_region", "s.hud_n_weather", "s.hud_n_sms"),   # the addons' notes come with them
    "tacho": ("tacho.voice", "s.tacho_voice", "tacho.announce_speed_limit", "tacho.speed_warning", "tacho.show_remaining"),
    # 2026-11-06: Game mods' Generate - the ticks of the parts Base's addons build (the economy's, the law's lights, the
    # lab's light / smoke stay out until their addon is in Base)
    "bundle": ("s.mod_economy", "s.traffic_mod", "s.park_mod", "s.mod_rstop", "s.mod_seat", "s.mod_rain", "s.cargo_mod", "s.mod_physics",
               "s.daylight_mod", "s.sky_on"),
}


# 0.74.26 (docs/FRAMEWORK.md): the removable addons that are on in this run (feature_addons.compose sets it at start);
# None = not decided (the dev app, tests): every module of the edition
ACTIVE: set | None = None


def edition_modules(edition: str) -> tuple:
    """The modules a build of that edition holds ("dev" = every module - and, until each feature has moved into a
    module, the whole app). In the Framework, a removable addon that is off is not there."""
    if edition == "dev":
        return MODULES
    # a paid addon only when it was loaded (installed, licensed, on); the free ones as before
    return tuple(m for m in MODULES if (m.tier == "base" and (ACTIVE is None or not m.removable or m.id in ACTIVE))
                 or (m.tier == "paid" and ACTIVE is not None and m.id in ACTIVE))


def removable_features() -> set:
    """Every card of the Framework's free addons, on or off (an addon that is off is not locked, only absent)."""
    return set().union(*(m.features for m in MODULES if m.removable and m.tier == "base"))


def features_of(edition: str) -> set:
    return set(HOST.features).union(*(m.features for m in edition_modules(edition)))


def radial_of(edition: str) -> tuple:
    return tuple(i for m in edition_modules(edition) for i in m.radial)
