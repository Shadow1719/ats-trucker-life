"""The source ZIP can be packaged without Git, without scanning local private files."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('source_publisher', ROOT / 'tools/deploy/publish_test.py')
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class SourceInventoryTests(unittest.TestCase):
    def test_no_git_uses_only_the_inventory_and_ship_filter(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'SOURCE_FILES.txt').write_text(
                'companion/ade.py\ncompanion/test_example.py\ndocs/private.md\nREADME.md\n', encoding='utf-8')
            with mock.patch.object(publisher, 'ROOT', root), \
                    mock.patch.object(publisher.subprocess, 'run', side_effect=FileNotFoundError):
                self.assertEqual(publisher.ship_list(), ['companion/ade.py', 'README.md'])

    def test_failed_git_rejects_unsafe_inventory_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            failed = mock.Mock(returncode=128)
            for path in ('../secret.py', '/absolute.py', 'C:/private.py', 'companion/../private.py'):
                (root / 'SOURCE_FILES.txt').write_text(path + '\n', encoding='utf-8')
                with mock.patch.object(publisher, 'ROOT', root), \
                        mock.patch.object(publisher.subprocess, 'run', return_value=failed):
                    with self.assertRaises(ValueError):
                        publisher.ship_list()


if __name__ == '__main__':
    unittest.main()
