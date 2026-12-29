# Data sources and attribution

## Brandenburg development source

- Publisher/service provider: Landesvermessung und Geobasisinformation Brandenburg (LGB), using land-value information of the Brandenburg Gutachterausschüsse.
- Product information: https://geobasis-bb.de/lgb/de/geodaten/grundstuecksmarkt/bodenrichtwerte/
- WFS: https://isk.geobasis-bb.de/ows/boris_wfs
- Official catalog: https://geobroker.geobasis-bb.de/gbss.php?MODE=GetProductPreview&PRODUCTID=2e9a50ae-c1be-4c1f-817a-aef79d1d89a7
- License published in the official service metadata: Datenlizenz Deutschland – Namensnennung – Version 2.0, https://www.govdata.de/dl-de/by-2-0
- Attribution for the included small source samples: **Gutachterausschüsse für Grundstückswerte Brandenburg / LGB, Bodenrichtwerte zum Stichtag 01.01.2026, dl-de/by-2-0; source https://isk.geobasis-bb.de/ows/boris_wfs, retrieved 27 December 2026.** The derived output repairs/normalizes geometry and uses EPSG:25832; original attributes are retained as documented.

The included fixtures are three real value records and their three linked polygon records. Example output evidence covers ten records. They are explicitly development examples, not NRW records or full-state coverage.

## Assigned NRW source

- Assignment endpoint: https://www.wfs.nrw.de/immobilien/wfs_nw_boris
- Assignment layer: `nw_boris_brw`
- Check on 27 December 2026: HTTP 404. No live NRW feature schema or ingestion verified.
- Official file-based alternative: https://www.opengeodata.nrw.de/produkte/infrastruktur_bauen_wohnen/boris/BRW/
- The official file page publishes Datenlizenz Deutschland – Zero – Version 2.0: https://www.govdata.de/dl-de/zero-2-0

The official file alternative is documented, but no shapefile fallback is silently substituted by this WFS app. Confirm the corrected service, its license, attributes and scope before final submission.

## Map background

OpenStreetMap standard tiles are used only for interactive preview. Attribution: © OpenStreetMap contributors, https://www.openstreetmap.org/copyright. Polygons exported by the pipeline come from the selected WFS, not from OSM. Tile availability is an external dependency, and background map tiles are not included in exported data.
