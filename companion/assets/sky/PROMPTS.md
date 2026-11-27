# Original generation provenance

Mode: built-in image_gen; no CLI/API fallback. Session 01a1248a-eb96-7ec1-b48b-a44c1fc4d2c7. Original generated files are retained in generation_inputs/ (2172x724 RGB source dimensions).

## A — exec-e9e26c65-6ea1-48d6-b8a2-c4cd46d64159

Use case: photorealistic-natural. Asset type: original daylight thunderstorm sky texture for a driving simulator, NOT a screenshot. Produce an exceptionally wide 4:1 panoramic sky image, ideally 4096x1024, filling the entire canvas with sky only. 360-degree seamless horizontal cylindrical sky panorama, very dark broad supercell base and layered charcoal blue-gray storm clouds, softly lit overcast daylight with subdued silver edges, distant rainy haze at the bottom. One low rotating wall-cloud region around 62 percent of the width, but NO tornado, NO funnel, no dust yet. Highest clouds at top smoothly flatten to a uniform overhead zenith. The bottom edge is hazy horizon atmosphere; NO terrain, NO hills, NO buildings, NO trees, NO roads, NO ocean, NO foreground, NO sun disk, NO lightning, NO text. Horizontal left and right edges match in cloud color, brightness and broad structure. Natural restrained colors, realistic scale, detailed turbulent cloud texture, usable production sky panorama. Do not reproduce any reference image or game/mod asset.

## B — exec-efd13d31-490d-452c-81f0-ae4e0fefabaf

Edit target: generated A; no game/mod sky supplied as an image reference.

Use case: precise-object-edit. Edit target: supplied original panoramic storm sky. Keep the ENTIRE panorama framing, lighting, every background cloud, rain and color unchanged. Add ONLY ONE distant realistic slender tornado funnel descending from the low ragged wall cloud near 66 percent across the image, around x=0.66 width. Funnel starts at y=0.79 height and touches the hazy horizon at y=0.98 height, slightly slanted, tapering narrow from cloud to ground, small dust skirt at its base. Funnel is visible as a dark slate-gray coherent condensed column against paler rain haze, natural cloud turbulence, plausible scale about 5 degrees apparent sky height. Small tan-gray dust swirl at bottom, no terrain or objects. Entire modification contained within x=0.60..0.72 and y=0.73..0.995; everything outside unchanged. NO additional tornadoes, no lighting changes, no lightning, no buildings, no foreground, no text. Preserve canvas dimensions.

## Export enforcement

Prompts express intent, not pixel invariance. The returned dimensions were 2172x724 rather than the requested 4096x1024. The deterministic exporter resizes to stock dimensions, normalizes seam/zenith jointly, and uses a binary polygon with a soft interior blend to impose the required A/B invariance. The mask deliberately covers the funnel/cloud attachment and dust. Apparent angular size and compass orientation have not been measured in the actual game.
