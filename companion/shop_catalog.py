"""0.74.25.58: what a gas station shop sells (the shop menu, shop_ui.py). Real-life prices are constants (a 2026 US
gas station / truck stop, no dice): every product maps to one of the cab's storage kinds (cab_storage.KINDS), so what
you buy goes into the cab's grids and feeds the needs like any other stock."""
from __future__ import annotations

from . import res  # 0.80.0: the Framework's / the addons' own files (res.find)
from dataclasses import dataclass
from pathlib import Path

ICONS = res.find("assets", "inventory")


@dataclass(frozen=True)
class Product:
    id: str
    cat: str
    name: str
    cents: int
    kind: str                 # the cab_storage kind it becomes
    icon: str = ""            # the picture (an inventory icon name); "" = the kind's own
    category: str = "food"    # the Ledger's expense category
    note: str = ""


CATEGORIES = (("drinks", "Drinks"), ("hot", "Coffee"), ("snacks", "Snacks"), ("food", "Food"),
              ("kitchen", "Groceries"), ("care", "Care"))

PRODUCTS = (
    Product("water_bottle", "drinks", "Water, 16.9 oz", 199, "water_bottle"),
    Product("water_pack", "drinks", "Water, 6-pack", 649, "water_pack"),
    Product("soda_can", "drinks", "Soda, 12 oz can", 179, "soda_can"),
    Product("soda_pack", "drinks", "Soda, 6-pack", 749, "soda_pack"),
    Product("energy", "drinks", "Energy drink", 349, "soda_can", icon="energy"),
    Product("coffee_cup", "hot", "Coffee to go", 249, "coffee_cup"),
    Product("coffee_jar", "hot", "Instant coffee, jar", 899, "coffee_jar"),
    Product("snack_bar", "snacks", "Snack bar", 199, "snack_bar"),
    Product("biscuits", "snacks", "Cookies", 349, "biscuits"),
    Product("sandwich", "food", "Sandwich", 599, "meal", icon="sandwich"),
    Product("meal", "food", "Hot meal", 899, "meal"),
    Product("groceries", "kitchen", "Groceries, 3 meals", 1800, "groceries", note="for the cab's microwave"),
    Product("first_aid_kit", "care", "First-aid kit", 2499, "first_aid_kit", category="commodities"),
    Product("cigarettes", "care", "Cigarettes", 950, "cigarettes", category="commodities"),
)
BY_ID = {p.id: p for p in PRODUCTS}


def products(hidden: set) -> list[Product]:
    """What the shelves show (kinds the player hid - the cigarettes - left out)."""
    return [p for p in PRODUCTS if p.kind not in hidden]


def icon_path(p: Product, icon_set: str) -> str:
    for name in (p.icon or p.kind, p.kind, "meal"):
        f = next((d / icon_set / f"{name}.png" for d in res.dirs("assets", "inventory")
                  if (d / icon_set / f"{name}.png").is_file()), ICONS / icon_set / f"{name}.png")   # 2026-11-08: a split folder
        if f.is_file():
            return str(f)
    return ""


def money(cents: int) -> str:
    return f"${cents / 100:,.2f}"
