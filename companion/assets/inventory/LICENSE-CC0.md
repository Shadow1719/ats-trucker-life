# Trucker Life inventory icons

Made for the **2026-10-23 grid-inventory update**, which supersedes the original square inventory filenames and sizes.

## Integration

Copy these nine PNGs to `companion/assets/inventory/` without renaming:

| Filename | Grid squares | PNG pixels |
|---|---|---|
| water_bottle.png | 1 × 2 | 64 × 128 |
| water_pack.png | 3 × 2 | 192 × 128 |
| soda_can.png | 1 × 1 | 64 × 64 |
| soda_pack.png | 3 × 2 | 192 × 128 |
| coffee_cup.png | 1 × 1 | 64 × 64 |
| coffee_jar.png | 2 × 2 | 128 × 128 |
| snack_bar.png | 2 × 1 | 128 × 64 |
| biscuits.png | 2 × 1 | 128 × 64 |
| meal.png | 2 × 2 | 128 × 128 |

Radial actions: `sandwich.png`, `energy.png`, `stretch.png` are 128 × 128. Each also has explicit `<name>_128.png` and `<name>_64.png` copies for the originally requested radial sizes. The unsuffixed and `_128` files are identical.

All icon files are RGBA PNGs with transparent backgrounds and transparent edge margins. Preserve their aspect ratios when drawing them. Use a white image tint to retain the colors. `preview.png` is a review sheet, not an app asset; it shows icons over dark panels and at 32 pixels per grid square (radial previews are 32 × 32).

## Artwork and reproduction

Original geometric artwork drawn specifically for Trucker Life using Python and Pillow. Flat fills, light outlines, and amber `#F2AD2E` accents; no brands, text labels, stock artwork, downloaded assets, or external image references. Six visible bottle/can tops distinguish each pack from its single item. The instant-coffee jar uses a coffee-bean mark; the energy can uses a lightning bolt.

Editable drawing source: `source/build_icons.py`. Install Pillow and run `python source/build_icons.py` to regenerate all assets and the preview. The preview uses Windows Segoe UI for review labels only; icon PNGs contain no font glyphs. Runtime app integration needs only the PNGs, not Python or Pillow.

## License / permission

These original icon designs, their PNG files, and the included drawing source are dedicated to the public domain under **CC0 1.0**, to the extent copyright or related rights apply. You may use, modify, redistribute, and sell them, including in commercial Trucker Life addons, with no attribution or royalty required. No third-party artwork is included. This dedication does not cover Pillow or the system font, which retain their own licenses; neither is embedded in the icon artwork.

CC0 terms: https://creativecommons.org/publicdomain/zero/1.0/

## Validation

`python source/validate_icons.py` verifies all 18 icon PNG files, exact dimensions, RGBA mode, nonempty artwork, transparent backgrounds/edge margins, and matching radial master copies. Visual review was performed using `preview.png` at native and reduced sizes.

## 2026-10-29: cigarettes, first aid kit

`cigarettes.png` (64 x 64, a closed 20-pack, no brand or text) and `first_aid_kit.png` (128 x 128, a white cross on
green, no Red Cross emblem) in each of `gamey`, `photo` and `flat`: original works, CC0 1.0 as above (the gamey /
photo ones AI-generated, no exclusive copyright claimed). Validation: 0 errors, 0 warnings.
