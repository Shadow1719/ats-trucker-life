"""ATS Trucker Life - the dev app: AppHost (host.py) with every addon (0.74.26, docs/MODULAR_BASE.md). Base runs
AppHost with Base's modules only (base_app.py)."""
from __future__ import annotations

from . import host as _host
from .host import *  # noqa: F401,F403
from .host import AppHost
# 0.74.26 (docs/FRAMEWORK.md): the Framework's free addons - the dev app has every one, always
from .cab_door import CabDoorMixin
from .game_settings import GameSettingsMixin
from .game_weather_ui import GameWeatherMixin
from .live_ui import LiveMixin
from .physics_ui import PhysicsMixin
from .radio_ui import RadioMixin
from .tacho_ui import TachoMixin
from .visuals_ui import VisualsMixin
from .wind_ui import WindMixin
from .daylight_ui import DaylightMixin

globals().update({k: v for k, v in vars(_host).items() if not k.startswith("__") and k not in globals()})

from .cab_detect import detect_from_save, find_matching_save, log_truck
from .live_charger import LiveCharger
from .rules_form import FormError, apply_values, describe, fields_for, labels, numeric_leaves, trigger_name
from .ui_api import UiApi
from .mod_bundle import part as _mb_part
from .duty_ui import MANUAL as DUTY_MANUAL
from .duty_ui import DutyMixin
from .maint_ui import MaintMixin
from .ptf_ui import PtfMixin
from .waits_ui import WaitsMixin
from .scenes_ui import ScenesMixin
from .knock_ui import KnockMixin
from .inventory_ui import InventoryMixin
from .interop import InteropMixin
from .pump_ui import PumpMixin
from .foot_fuel_ui import FootFuelMixin            # 2026-11-09: refuel on foot
from .mods_found import ModsFoundMixin
from .open_world import OpenWorldMixin
from .qol_ui import QolMixin
from .engine_smoke import EngineSmokeMixin
from .climate_live import ClimateLiveMixin
from .mods_menu import ModsMenuMixin
from .mods_settings import ModsSettingsMixin
from .kitchen_ui import KitchenMixin
from .shop_ui import ShopMixin
from .flat_ui import FlatMixin
from .screen_ui import ScreenMixin
from .reshade_link import ReShadeMixin
from .radial_ui import RadialMixin
from .motioncab_ui import MotionCabMixin
from .inspect_ui import InspectMixin
from .grip_ui import GripMixin
from .fleet_ui import FleetMixin
from .insurance_ui import InsuranceMixin
from .actions_mods import ModsActionsMixin
from .actions_economy import EconomyActionsMixin
from .actions_visuals import VisualsActionsMixin
from .wash_ui import WashMixin                         # 2026-11-07: the truck wash on foot (LAB)
from .look_link import LookLinkMixin                   # 2026-11-10: TruckerLifeLook's weather file + the defroster
from .adr_course_ui import AdrCourseMixin              # dev 2026-11-07: the ADR course (LAB)
from .season_ui import SeasonMixin                     # 0.80.0: the season out of the lab (the Weather addon)
from .sky_ui import SkiesMixin
from .actions_gamemods import GamemodsActionsMixin
from .actions_profile import ProfileActionsMixin
from .profile_ui import ProfileSetupMixin
from .actions_needs import NeedsActionsMixin
from .actions_mechanical import MechanicalActionsMixin
from .actions_cb import CbActionsMixin
from .actions_law import LawActionsMixin
from .actions_hours import HoursActionsMixin
from .actions_phone import PhoneActionsMixin
from .actions_debug import DebugActionsMixin
from .actions_fleet import FleetActionsMixin
from .actions_sleep import SleepActionsMixin
from .keys_ui import KeysMixin  # noqa: E402
from .ledger_ui import LedgerMixin  # noqa: E402


class DesktopApp(AppHost, LiveMixin, GameWeatherMixin, WindMixin, DaylightMixin, RadioMixin, RadialMixin, CabDoorMixin, MotionCabMixin, QolMixin, OpenWorldMixin, PhysicsMixin,
                 GameSettingsMixin, TachoMixin, VisualsMixin, DutyMixin, FootFuelMixin, MaintMixin, PtfMixin, LedgerMixin, KeysMixin, WaitsMixin, ScenesMixin, KnockMixin, InventoryMixin, InteropMixin, PumpMixin, InspectMixin, ModsFoundMixin, EngineSmokeMixin, ClimateLiveMixin, ModsMenuMixin, ModsSettingsMixin, KitchenMixin, GripMixin, FleetMixin, InsuranceMixin, ReShadeMixin, FlatMixin, ScreenMixin, ShopMixin, ModsActionsMixin, EconomyActionsMixin, VisualsActionsMixin, SeasonMixin, WashMixin, LookLinkMixin, AdrCourseMixin, SkiesMixin, GamemodsActionsMixin, ProfileActionsMixin, ProfileSetupMixin, NeedsActionsMixin, MechanicalActionsMixin, CbActionsMixin, LawActionsMixin, HoursActionsMixin, PhoneActionsMixin, SleepActionsMixin, FleetActionsMixin, DebugActionsMixin):
    """The dev app: every module and addon (implementation and testing - docs/MODULAR_BASE.md)."""

    CORE_OWNER = "dev"                      # 0.74.26: takes its own core back from Base (core_swap.py)


def run(**kw) -> int:
    return _host.run(app_cls=DesktopApp, **kw)


def _build_app(api, paths, log, log_path):
    return _host._build_app(api, paths, log, log_path, DesktopApp)
