"""Run the source release's tests using fully qualified namespace-package names.

Generate companion/data/cabin_catalog.json from your own ATS installation first,
as described in README.md. No game/mod definitions are redistributed here.
"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def main():
    import os
    os.chdir(ROOT)
    sys.path.insert(0, str(ROOT))
    # Preserve subprocess diagnostics: CalledProcessError normally hides stderr.
    original = subprocess.run

    def run(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        except subprocess.CalledProcessError as error:
            if error.stderr:
                message = error.stderr.decode(errors='replace') if isinstance(error.stderr, bytes) else error.stderr
                print(message, file=sys.stderr, flush=True)
            raise

    subprocess.run = run
    names = sys.argv[1:] or ['companion.' + p.stem for p in sorted((ROOT / 'companion').glob('test_*.py'))]
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
