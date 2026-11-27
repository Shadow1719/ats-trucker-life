"""Tests for companion/save_inspector.py, the read-only bridge to
tools/scs-save-inspector used by the dashboard's /api/save/inspect
endpoint.
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from companion.save_inspector import inspect_save_file

SAMPLE = r"""
SiiNunit
{
  player : _player {
    assigned_vehicles: player_vehicles
  }

  player_vehicles : player_vehicles {
    vehicle: vehicle.1
  }

  vehicle : vehicle.1 {
    accessories[0]: acc.cabin
  }

  vehicle_accessory : acc.cabin {
    data_path: "/def/vehicle/truck/kenworth.t680/cabin/day.sii"
  }
}
"""


class InspectSaveFileTests(unittest.TestCase):
    def test_inspects_a_decoded_save(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "game.sii"
            path.write_text(SAMPLE, encoding="utf-8")

            result = inspect_save_file(str(path))

            self.assertTrue(result["read_only"])
            self.assertEqual(result["vehicle"]["id"], "vehicle.1")
            self.assertEqual(result["vehicle"]["accessories"][0]["category"], "cabin")

    def test_missing_file_raises(self) -> None:
        with self.assertRaises(OSError):
            inspect_save_file("/nonexistent/path/game.sii")


if __name__ == "__main__":
    unittest.main()
