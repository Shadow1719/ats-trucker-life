"""2026-11-04 (the maintainer: "full core on licence"): the FULL core as the licence server hands it to licensed PCs.

    python tools/deploy/build_full_core.py [--dll C:/ade/probe-build/build/Release/TruckerLifeCore.dll] [--upload]

core.zip = core.json ({"version", "sha256", "kind": "full"}) + core.sig (our ADDON key signed exactly core.json) +
TruckerLifeCore.dll. The app checks it with core_fetch.check_full. --upload: to the Worker's private store as
core/full/core.zip (served by /v1/core only with a licence token or the dev tier's early token)."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from companion import addon_keys, ed25519  # noqa: E402
from companion.core_names import CORE_DLL  # noqa: E402

KEY = Path(r"C:\ade\keys\tl_addon_ed25519.seed")
WORKER = ROOT / "services" / "licence-worker"


def core_version() -> str:
    src = (ROOT / "tools" / "spf-probe" / "probe_plugin.cpp").read_text(encoding="utf-8", errors="replace")
    m = re.search(r'Info_SetVersion\(h, "([0-9.]+)"\)', src)
    if not m:
        raise SystemExit("no Info_SetVersion in probe_plugin.cpp")
    return m.group(1)


def build(dll: Path, out: Path) -> Path:
    seed = bytes.fromhex(KEY.read_text(encoding="ascii").strip())
    if ed25519.public_key(seed) != addon_keys.PUBLIC:
        raise SystemExit("the addon key does not match companion/addon_keys.py")
    blob = dll.read_bytes()
    raw = json.dumps({"version": core_version(), "sha256": hashlib.sha256(blob).hexdigest(), "kind": "full"}).encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("core.json", raw)
        z.writestr("core.sig", ed25519.sign(seed, raw).hex())
        z.writestr(CORE_DLL, blob)
    from companion.core_fetch import check_full
    check_full(out.read_bytes())                              # our own check passes
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dll", default=r"C:\ade\probe-build\build\Release\TruckerLifeCore.dll")
    ap.add_argument("--out", default=r"C:\ade\paid-addons\core-full.zip")
    ap.add_argument("--upload", action="store_true")
    a = ap.parse_args(argv)
    z = build(Path(a.dll), Path(a.out))
    print(f"built {z} ({z.stat().st_size // 1024} KB), core {core_version()}")
    if a.upload:
        subprocess.run(f'npx wrangler@4 r2 object put "trucker-life-addons/core/full/core.zip" --file "{z}" --remote',
                       shell=True, check=True, cwd=WORKER)
        print("uploaded trucker-life-addons/core/full/core.zip")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
