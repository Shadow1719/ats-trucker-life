"""Resolve SCS save relationships needed by ATS Driver Expenses."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable, Optional

from .save_format import (
    PLAINTEXT,
    UnsupportedSaveFormatError,
    classify_save_path,
    detect_format,
)
from .sii_parser import SiiUnit, _strip_quotes, parse_text


_CATEGORY_MARKERS = (
    ("engine", "engine"),
    ("transmission", "transmission"),
    ("cabin", "cabin"),
    ("chassis", "chassis"),
    ("interior", "interior"),
    ("wheel", "wheel"),
    ("fuel_tank", "fuel_tank"),
)


@dataclass(frozen=True)
class AccessoryInfo:
    id: str
    category: str
    data_path: str | None
    unit_type: str | None


def classify_data_path(data_path: str | None) -> str:
    if not data_path:
        return "unknown"
    normalized = data_path.strip().strip('"').replace('\\', '/').lower()
    segments = [part for part in normalized.split('/') if part]
    for marker, category in _CATEGORY_MARKERS:
        if marker in segments:
            return category
    if "vehicle_accessory" in segments:
        return "vehicle_accessory"
    return "accessory"


class SiiInspector:
    def __init__(
        self,
        units: Iterable[SiiUnit],
        *,
        source_path: Optional[str] = None,
        detected_format: str = PLAINTEXT,
    ) -> None:
        self.units = list(units)
        self.by_id = {unit.unit_id: unit for unit in self.units}
        self.source_path = source_path
        self.detected_format = detected_format

    @classmethod
    def from_file(cls, path: str) -> "SiiInspector":
        with open(path, "rb") as handle:
            raw = handle.read()

        detected = detect_format(raw)
        if detected != PLAINTEXT:
            raise UnsupportedSaveFormatError(detected, path)

        text = raw.decode("utf-8")
        return cls(parse_text(text), source_path=path, detected_format=detected)

    def find_unit(self, unit_id: str | None) -> SiiUnit | None:
        if not unit_id:
            return None
        return self.by_id.get(_strip_quotes(unit_id))

    @staticmethod
    def _first(unit: SiiUnit | None, key: str) -> str | None:
        if unit is None:
            return None
        values = unit.values(key)
        return values[0] if values else None

    def _resolve_player_vehicle_unit(self) -> SiiUnit | None:
        assigned: str | None = None
        for unit in self.units:
            value = self._first(unit, "assigned_vehicles")
            if value and value.strip().lower() not in {"null", "0"}:
                assigned = _strip_quotes(value)
                break

        if not assigned:
            return None

        player_vehicles = self.find_unit(assigned)
        if player_vehicles is None:
            return None

        vehicle_id = self._first(player_vehicles, "vehicle")
        if not vehicle_id or vehicle_id.strip().lower() == "null":
            return None

        return self.find_unit(vehicle_id)

    def _resolve_accessories(self, vehicle: SiiUnit | None) -> list[AccessoryInfo]:
        if vehicle is None:
            return []

        result: list[AccessoryInfo] = []
        for _, raw_id in vehicle.indexed_values("accessories"):
            accessory_id = _strip_quotes(raw_id)
            accessory = self.find_unit(accessory_id)
            data_path = self._first(accessory, "data_path")
            data_path_clean = _strip_quotes(data_path) if data_path else None
            result.append(
                AccessoryInfo(
                    id=accessory_id,
                    category=classify_data_path(data_path_clean),
                    data_path=data_path_clean,
                    unit_type=accessory.unit_type if accessory else None,
                )
            )
        return result

    def _resolve_trailer(self, vehicle: SiiUnit | None) -> dict | None:
        trailer_id = self._first(vehicle, "trailer") if vehicle else None
        if not trailer_id or trailer_id.strip().lower() == "null":
            return None

        trailer_id = _strip_quotes(trailer_id)
        trailer = self.find_unit(trailer_id)
        if trailer is None:
            return {"id": trailer_id, "resolved": False}

        definition_id = self._first(trailer, "trailer_definition")
        definition_id = _strip_quotes(definition_id) if definition_id else None
        definition = self.find_unit(definition_id)

        accessories: list[dict] = []
        for _, raw_id in trailer.indexed_values("accessories"):
            accessory_id = _strip_quotes(raw_id)
            accessory = self.find_unit(accessory_id)
            data_path = self._first(accessory, "data_path")
            data_path = _strip_quotes(data_path) if data_path else None
            accessories.append(
                {
                    "id": accessory_id,
                    "category": classify_data_path(data_path),
                    "data_path": data_path,
                    "unit_type": accessory.unit_type if accessory else None,
                }
            )

        return {
            "id": trailer_id,
            "resolved": True,
            "unit_type": trailer.unit_type,
            "trailer_definition_id": definition_id,
            "trailer_definition_unit_type": definition.unit_type if definition else None,
            "accessories": accessories,
        }

    def inspect(self) -> dict:
        warnings: list[str] = []
        vehicle = self._resolve_player_vehicle_unit()
        if vehicle is None:
            warnings.append(
                "Could not resolve the current player vehicle via "
                "assigned_vehicles -> player_vehicles -> vehicle."
            )

        accessories = self._resolve_accessories(vehicle)
        trailer = self._resolve_trailer(vehicle)

        if vehicle and not accessories:
            warnings.append("Current vehicle exposes no accessories[N] entries.")

        save_slot = classify_save_path(self.source_path) if self.source_path else None
        if save_slot and save_slot.kind == "profile":
            warnings.append(
                "This file is a profile-level profile.sii, not a save-slot's "
                "game.sii -- money_account and other in-progress save state "
                "live in game.sii, never profile.sii."
            )

        return {
            "schema_version": 1,
            "source": "scs_save_inspector",
            "read_only": True,
            "container": {
                "detected_format": self.detected_format,
                "save_slot": asdict(save_slot) if save_slot else None,
            },
            "parser": {
                "unit_count": len(self.units),
            },
            "vehicle": (
                {
                    "id": vehicle.unit_id,
                    "unit_type": vehicle.unit_type,
                    "accessories": [
                        {
                            "id": item.id,
                            "category": item.category,
                            "data_path": item.data_path,
                            "unit_type": item.unit_type,
                        }
                        for item in accessories
                    ],
                    "trailer": trailer,
                }
                if vehicle
                else None
            ),
            "warnings": warnings,
        }
