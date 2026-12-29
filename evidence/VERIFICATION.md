# Verification performed

Date: 27 December 2026.

## Executed successfully

- Dependencies installed from the pinned `requirements.txt` in an isolated Python 3.12 environment (the task allows Python 3.11+; Docker specifies Python 3.11).
- Seventeen automated processing/export/dashboard tests passed. See `pytest-results.xml`.
- Real Brandenburg WFS 2.0 GetCapabilities, DescribeFeatureType and GetFeature requests succeeded.
- Selected filter: `br:stichtag = 2026-01-01`.
- Real extraction: 10 records, page size 5, two pages; all 10 accepted; zero rejected and zero needing geometry repair. The source reported 8,201 matching records. This is a partial sample, not a complete-state download.
- Value records were joined with zone polygon records using their explicit `gehoertZu` references and WFS resource IDs.
- Exported GeoPackage reopened with EPSG:25832 and the expected polygon count. CSV contains projected WKT. Repeat in-memory GeoPackage exports passed.
- Tests cover invalid polygon repair, hole preservation, coordinate transformation, GML authority axis order, missing geometry/ID/link rejection, source separation, repeat-page detection, exception responses and HTTP 404 handling.
- Streamlit tests cover startup, switching to NRW with no stale database-write action, map/table review and export preparation.
- NRW endpoint checked separately: HTTP 404; see `nrw_endpoint_check.json`.

The GeoPackage readback tests emit two GDAL warnings because an in-memory read has no `.gpkg` filename extension. The downloaded file has the correct `.gpkg` extension; the warnings did not affect the verified CRS, features or file validity.

## Not executed here

- Docker image build / Compose startup: Docker is not installed in the build environment.
- PostgreSQL 16 / PostGIS 3.4 integration, actual database row counts, changed-row updates, unchanged upserts and permission denial: an executable integration smoke test and GitHub Actions workflow are supplied, but no database success is claimed before you run them.
- Full-state download: only a live ten-feature sample was extracted.
- Real NRW ingestion or field verification: blocked by supplied endpoint returning 404.

Run `docker compose exec app python -m tests.smoke_database` and preserve `reports/database_smoke.json` before claiming the database acceptance checks passed. The smoke test includes first/repeated loads, a changed existing-record update, validation and an attempted public-schema CREATE that must be denied. It restores the example record after the update check.

## Included evidence

- `extraction.json`: live Brandenburg run configuration, timestamps and counts.
- `zones_EPSG25832.gpkg`: ten derived real sample polygons and attributes.
- `zones.csv`: matching attribute/WKT example.
- `input_sample.xml`: first downloaded value page.
- `capabilities.xml` and `schema.xsd`: discovery responses from the same development service.
- `nrw_endpoint_check.json`: supplied endpoint response status.
- `pytest-results.xml`: executed offline/dashboard test results.

Source attribution and license are in `DATA_SOURCES.md`. Captured outputs are examples; their source data may change after capture.
