# scs-defs

Read-only extraction of truck definitions from the installed game.

`extract_cabins.py` opens the game's base/DLC archives (SCS HashFS v1/v2) and,
optionally, the mod folder (HashFS or ZIP), and writes
`companion/data/cabin_catalog.json`:

- `cabins`: every `accessory_cabin_data` unit (unit id, truck, `data_path`,
  name token, English display name, default interior) classified as
  `daycab` / `small_sleeper` / `big_sleeper` (threshold 60").
- `cabin_accessories`: every accessory bound to specific cabins through
  `suitable_for` / `conflict_with` (interiors, deflectors, chassis, ...),
  used as fallback evidence when a save lists no cabin accessory.

Refresh after a game or DLC update:

~~~powershell
python tools/scs-defs/extract_cabins.py `
  --game "D:/SteamLibrary/steamapps/common/American Truck Simulator" `
  --mods "$env:USERPROFILE/Documents/American Truck Simulator/mod" `
  --out companion/data/cabin_catalog.json
~~~

The script exits with code 1 and lists the units when a cabin name token is
not covered by `TOKEN_CLASSES`. Add the token there and do not guess it in the
companion.

`basis` per cabin says where the sleeper length comes from. `game` means the
length is in the game's own token or interior naming. `spec` means it is the
manufacturer length for a token that carries none ("Hi Rise", "730").

`hashfs.py` is a minimal reader: it handles plain files and directory listings
only, not textures. It includes a CityHash64 (v1.0.3) port. CityHash is
© Google, MIT licence.
