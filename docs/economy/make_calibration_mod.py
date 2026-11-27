"""Calibration marker mod for the economy work: vanilla economy_data.sii + bank_data.sii with two marker values.

  revenue_per_km_base 15 -> 1     job pay drops ~15x if the engine uses the key
  loan1 interest_rate 0.23 -> 1.0 the bank screen shows whether the rate is yearly or for the whole loan

Built from the files extract_vanilla.py saved (vanilla def.scs), written as a ZIP-format .scs.
    python docs/economy/make_calibration_mod.py [output .scs]
Remove the mod from the mod folder after the test.
"""
import re
import sys
import zipfile
from pathlib import Path

WORK = Path(r"C:\ade\work\economy_extract\def.scs\def")
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    Path.home() / "Documents" / "American Truck Simulator" / "mod" / "zz_trucker_life_calibration.scs")

MANIFEST = """SiiNunit
{
mod_package : .package_name
{
	package_version: "0.1"
	display_name: "ATS Trucker Life - economy calibration (TEST)"
	author: "ATS Trucker Life"
	category[]: "economy"
	compatible_versions[]: "1.60.*"
}
}
"""


def swap(text: str, pattern: str, new: str) -> str:
    out, n = re.subn(pattern, new, text, count=1, flags=re.M)
    assert n == 1, pattern
    return out


def main() -> int:
    econ = (WORK / "economy_data.sii").read_text(encoding="utf-8")
    econ = swap(econ, r"^(\s*revenue_per_km_base\s*:\s*)15\b", r"\g<1>1   # CALIBRATION (vanilla 15)")
    bank = (WORK / "bank_data.sii").read_text(encoding="utf-8")
    bank = swap(bank, r"(bank\.data\.loan1\s*\{[^}]*?interest_rate\s*:\s*)0\.23", r"\g<1>1.0")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.sii", MANIFEST)
        z.writestr("def/economy_data.sii", econ)
        z.writestr("def/bank_data.sii", bank)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
