# Water name anchors

Public-domain Natural Earth data, retrieved 2026-10-15:

- https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_110m_lakes.geojson
- https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_rivers_lake_centerlines.geojson
- Terms: https://www.naturalearthdata.com/about/terms-of-use/

The bundled `companion/web/common/water_names.json` holds 47 approximate name anchors within longitude -170..-50 and latitude 10..80. Lake anchors use the outline bounding-box centre. Rivers use the middle vertex of the longest named segment; only scale ranks 1–5 are included. This is a sparse overview label set, not complete water geometry. Lakes appear at map zoom 5, major rivers at 6, remaining rivers at 7. Nearby anchors are suppressed to reduce overlap. Names follow the source English labels with Lake/River suffixes. Real geography can differ from ATS map modifications.
