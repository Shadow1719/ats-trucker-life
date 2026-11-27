import unittest

from .inspector import SiiInspector, classify_data_path
from .sii_parser import parse_text


SAMPLE = r'''
SiiNunit
{
  player : _player {
    assigned_vehicles: player_vehicles
  }

  player_vehicles : player_vehicles {
    vehicle: vehicle.1
    trailer: trailer.1
  }

  vehicle : vehicle.1 {
    accessories[0]: acc.cabin
    accessories[1]: acc.chassis
    accessories[2]: acc.engine
  }

  vehicle_accessory : acc.cabin {
    data_path: "/def/vehicle/truck/volvo.vnl/cabin/730.sii"
  }

  vehicle_accessory : acc.chassis {
    data_path: "/def/vehicle/truck/volvo.vnl/chassis/6x4.sii"
  }

  vehicle_accessory : acc.engine {
    data_path: "/def/vehicle/truck/volvo.vnl/engine/d13.sii"
  }

  trailer : trailer.1 {
    trailer_definition: trailerdef.1
    accessories[0]: acc.trailer_chassis
  }

  trailer_def : trailerdef.1 {
    accessories[0]: acc.trailer_chassis
  }

  vehicle_accessory : acc.trailer_chassis {
    data_path: "/def/vehicle/trailer_owned/flatbed/chassis/default.sii"
  }
}
'''


class ParserTests(unittest.TestCase):
    def test_unit_count_and_attributes(self) -> None:
        units = parse_text(SAMPLE)
        self.assertEqual(len(units), 9)
        player = next(unit for unit in units if unit.unit_id == "_player")
        self.assertEqual(player.values("assigned_vehicles"), ["player_vehicles"])

    def test_path_classification(self) -> None:
        self.assertEqual(classify_data_path("/def/vehicle/truck/x/cabin/a.sii"), "cabin")
        self.assertEqual(classify_data_path("/def/vehicle/truck/x/chassis/a.sii"), "chassis")
        self.assertEqual(classify_data_path("/def/vehicle/truck/x/engine/a.sii"), "engine")


class InspectorTests(unittest.TestCase):
    def test_current_vehicle_and_accessories(self) -> None:
        result = SiiInspector(parse_text(SAMPLE)).inspect()
        vehicle = result["vehicle"]
        self.assertIsNotNone(vehicle)
        self.assertEqual(vehicle["id"], "vehicle.1")
        cats = [item["category"] for item in vehicle["accessories"]]
        self.assertEqual(cats, ["cabin", "chassis", "engine"])
        self.assertEqual(vehicle["trailer"]["id"], "trailer.1")
        self.assertTrue(vehicle["trailer"]["resolved"])

    def test_unknown_player_vehicle_is_reported(self) -> None:
        result = SiiInspector(parse_text("SiiNunit\n{ player : p { assigned_vehicles: missing } }\n")).inspect()
        self.assertIsNone(result["vehicle"])
        self.assertTrue(result["warnings"])


if __name__ == "__main__":
    unittest.main()
