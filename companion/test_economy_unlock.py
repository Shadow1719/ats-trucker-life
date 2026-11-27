"""0.51: the economy mod's "unlock" module takes the level lock off game / DLC vehicle files, never off other mods."""
import tempfile
import unittest
import zipfile
from pathlib import Path

from companion import economy_mod as em


def fake(name: str, files: dict) -> em.Source:
    path = Path(tempfile.mkdtemp()) / name
    with zipfile.ZipFile(path, "w") as z:
        for p, t in files.items():
            z.writestr(p, t)
    return em.Source(path)


class UnlockTests(unittest.TestCase):
    def test_unlock_only_game_files(self):
        game = fake("def.scs", {"def/vehicle/truck/x/cabin/a.sii": "x : y {\n unlock: 13\n price: 5\n}\n",
                                "def/vehicle/truck/x/cabin/free.sii": "x : z {\n unlock: 0\n}\n"})
        mod = fake("truckmod.scs", {"def/vehicle/truck/m/cabin/b.sii": "x : w {\n unlock: 20\n}\n"})
        files, rep = em.build("real", modules=("unlock",), srcs=[game, mod])
        self.assertEqual(list(files), ["def/vehicle/truck/x/cabin/a.sii"])
        self.assertIn("unlock: 0", files["def/vehicle/truck/x/cabin/a.sii"])
        self.assertIn("price: 5", files["def/vehicle/truck/x/cabin/a.sii"])
        self.assertEqual(rep["changed"], {"unlock": 1})
        files, _ = em.build("real", modules=("fines",), srcs=[game])
        self.assertNotIn("def/vehicle/truck/x/cabin/a.sii", files)


if __name__ == "__main__":
    unittest.main()
