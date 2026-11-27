# Rerunnable vanilla economy extraction (ATS Trucker Life economy mod, phase 1). READ-ONLY on the game and Documents.
# Redo after every game update. Output: docs\economy\vanilla_inventory.csv, docs\economy\vehicle_prices.csv,
# C:\ade\work\economy_extract\<archive>\def\... (selected economy files) and C:\ade\work\economy_extract\summary.json.
# Reader: tools\scs-defs\hashfs.py (SCS HashFS v1/v2, CityHash64 paths); ZIP mods via Python zipfile.

$ErrorActionPreference = "Stop"
$app  = "C:\ade\src\ats-driver-expenses-dev"
$work = "C:\ade\work\economy_extract"

# 1. game version + Steam build
Select-String -Path "D:\SteamLibrary\steamapps\appmanifest_270880.acf" -Pattern '"buildid"'
Select-String -Path "$env:USERPROFILE\Documents\American Truck Simulator\game.log.txt" -Pattern '1\.\d\d\.\d+\.\d+' | Select-Object -First 1

# 2. fresh extraction (add --keep-raw to also keep def/cargo and def/company raw files)
if (Test-Path $work) { Remove-Item -Recurse -Force $work }
python "$app\docs\economy\extract_vanilla.py" --work $work
