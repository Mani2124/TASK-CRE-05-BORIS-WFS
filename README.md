# TASK-CRE-05 — WFS land-value zone ingestion

A local Streamlit dashboard and Python command-line pipeline for retrieving land-value zone polygons from WFS 2.0, validating them with Shapely, exporting EPSG:25832 GeoPackages and loading a restricted PostGIS staging table.

## Assignment status — read first

The assigned NRW endpoint `https://www.wfs.nrw.de/immobilien/wfs_nw_boris` returned HTTP 404 on 27 December 2026. No successful NRW feature ingestion is claimed. The default development source is the official Brandenburg WFS. Its value records and polygon records are joined through their explicit `gehoertZu` references. Development evidence is not NRW completion evidence.

The application includes an NRW preset and editable source settings. Once a corrected endpoint is supplied, inspect its exact layer, properties, geometry encoding and pagination before using it. Changing just the URL is sufficient only for compatible schemas. The requester must approve a different state or file-based fallback before treating it as fulfillment of the NRW objective.

## 1. Start on Windows with Docker Desktop

Use Linux containers. Extract this folder and open PowerShell **inside the folder containing compose.yaml**.

```powershell
Copy-Item .env.example .env
```

Open `.env` and set two local development passwords. Do not commit this file. Then:

```powershell
docker compose up --build -d
```

Open **http://localhost:8501**. Database storage survives restarts in a named Docker volume. The host database port is **55432**, avoiding an existing PostgreSQL server on 5432. The app connects to `db:5432` inside Docker; no manual DB_URI is needed.

Check startup if required:

```powershell
docker compose ps
docker compose logs db
docker compose logs app
```

Stop without deleting data:

```powershell
docker compose down
```

Do not use `down -v` unless you intend to delete this project's database. Passwords in the database are initialized on its first creation. Editing `.env` later does not change existing role passwords; restore the original settings or change the passwords through PostgreSQL administration.

## 2. Use the dashboard

### Choose and inspect a source

The default is Brandenburg. Open **Connection → Check connection**. It lists advertised layers and makes GetCapabilities and DescribeFeatureType available for download. The pipeline uses WFS 2.0.0.

Brandenburg defaults:

| Setting | Value |
|---|---|
| Endpoint | https://isk.geobasis-bb.de/ows/boris_wfs |
| Value layer | `br:BR_Bodenrichtwert` |
| Feature ID | WFS `gml:id` / `__feature_id__` |
| Value property | `bodenrichtwert` |
| Date property | `stichtag` |
| Zone name | `bodenrichtwertzoneName` |
| Polygon layer | `br:BR_BodenrichtwertFlaeche` |
| Geometry link property | `gehoertZu` |
| Equality filter | `br:stichtag = 2026-01-01` |

The filter is deliberate: this service includes historical records. Blank filter value includes all available dates. The application does not assume the first page represents the latest year.

### Extract and review

In **Extract & review**, start with 100 features and page size 100. Extraction performs no database writes. Inspect source IDs, date, values, zone areas, validation counts and the map. A value of zero for maximum features requests all records **matching the selected filter**.

Missing linked polygons, unsupported geometries and malformed values are rejected and reported. A failed extraction is not offered for database loading. A completed extraction with rejected features is also blocked from dashboard database loading, so failures must be reviewed first.

Map previews show the first 1,000 accepted polygons. Exports and database loading use all accepted records in the result. The preview uses OpenStreetMap tiles and needs internet for its background; no satellite imagery is required for this task.

### Download

Click **Prepare export files**, then download:

- **GeoPackage:** EPSG:25832 polygons and attributes. Use this for QGIS and the projected deliverable.
- **CSV:** attributes and EPSG:25832 geometry WKT.
- **GeoJSON:** EPSG:4326 longitude/latitude for RFC 7946 interoperability. This is intentionally not the projected deliverable.
- **Validation report:** source configuration, counts, dates, repair/rejection information and coverage.

GeoPackage generation uses an in-memory buffer to avoid the Windows temporary SQLite file-lock cleanup issue. Exports include source IDs, names, date, value, area and original properties.

### Store and inspect

Open **Database → Check database & stored sources**. After reviewing extraction, click **Store validated results in PostGIS**.

The app role has SELECT, INSERT and UPDATE only on `iris_staging.boris_zones`. It cannot create tables in `public` or in `iris_staging`. No app-created temp tables, deletes, production connections or dynamic table names are used. Administrative provisioning creates the extension, schema, table and role once; it is separate from application ingestion.

Press Store again on the same extracted results. The expected result is **0 inserted/updated, all unchanged**. This checks idempotency without making another source request. If upstream data changes, matching records are updated.

Source identity is based on normalized endpoint + layer, preventing Brandenburg records from colliding with NRW records. Date is also part of the row key. Renaming a display label alone does not create another source.

## 3. Replace Brandenburg with NRW or another state

1. Choose **NRW · assigned endpoint** or **Custom WFS**.
2. Enter the base endpoint without `?SERVICE=...`, credentials or other query parameters.
3. Enter the exact layer name, including its namespace prefix if advertised.
4. Check connection and inspect DescribeFeatureType.
5. Set the stable ID, date, value and name property mapping. `__feature_id__` uses `gml:id` (or GeoJSON feature ID).
6. If polygons are embedded, clear the linked polygon layer and link property. If values reference another layer, configure those fields.
7. Clear/change the equality filter for the new service.
8. Leave output format blank for default GML; use another format only if advertised. Confirm its CRS. GeoJSON lacking CRS metadata defaults to EPSG:4326, editable in Advanced settings.
9. Start with a small sample. Verify against the source before requesting all records.

The adapter handles linear GML Polygon, PolygonPatch, MultiSurface/MultiPolygon compositions, interiors and basic GeoJSON polygons. It is not a universal adapter for every state's complex schema. Multiple geometry references per value record and curved geometry encodings require explicit additional handling and are rejected rather than approximated. GeoJSON services that omit stable feature IDs require an attribute ID mapping.

The NRW preset's `STAG`, `BRW` and `GENA` mappings are provisional, based on the published file model, not verified WFS fields. The exact assigned layer is `nw_boris_brw`; it must be confirmed against a working service.

## 4. Run without the dashboard

Download the source configuration from the dashboard or edit a copy of `source.example.json`. To use a copied config with a running Compose container, place it in `reports` (that folder is mounted).

```powershell
docker compose exec app python -m src.cli extract --config source.example.json --limit 100 --page-size 100
```

Outputs are written to `reports`: extraction report, first-page input sample, capabilities, schema, EPSG:25832 GeoPackage and CSV.

For all matching records after validating a sample:

```powershell
docker compose exec app python -m src.cli extract --config source.example.json --limit 0 --page-size 100
```

Add database loading explicitly:

```powershell
docker compose exec app python -m src.cli extract --config source.example.json --limit 100 --write-db
docker compose exec app python -m src.cli validate-db
```

Source settings are not automatically changed by the CLI. For a dashboard-exported file saved as `reports/source.json`, use `--config reports/source.json`.

## 5. Tests and evidence

Offline processing, real captured fixture and dashboard tests:

```powershell
docker compose exec app python -m pytest -q
```

Database smoke test against the restricted application role:

```powershell
docker compose exec app python -m tests.smoke_database
```

This loads the three clearly labelled Brandenburg fixture records into a separate smoke-test source namespace, loads them again, checks no duplicates/unchanged upserts, validates SRID and geometries, and confirms that CREATE in `public` is denied. These test records remain identifiable in staging. It writes `reports/database_smoke.json` and the two write reports.

A GitHub Actions workflow runs tests on Python 3.11 and has a PostgreSQL 16/PostGIS 3.4 integration service. Its inclusion is not a claim that CI has already run; check the actual Actions result in your repository.

Captured development evidence is under `evidence`. It includes a real 10-feature, two-page Brandenburg run and example outputs. See `evidence/VERIFICATION.md` for checks actually executed and checks that still need your Docker environment. Do not claim unexecuted tests passed.

### Inspect database from Command Prompt or PowerShell

```powershell
docker compose exec db psql -U postgres -d iris
```

Then run:

```sql
SELECT source_label, source_layer, COUNT(*) AS polygons,
       COUNT(DISTINCT source_id) AS unique_source_ids,
       MIN(reference_date), MAX(reference_date)
FROM iris_staging.boris_zones
GROUP BY source_label, source_layer;

SELECT COUNT(*) AS rows,
       COUNT(*) FILTER (WHERE NOT ST_IsValid(geom)) AS invalid,
       COUNT(*) FILTER (WHERE ST_SRID(geom) <> 25832) AS wrong_srid,
       COUNT(*) FILTER (WHERE ST_IsEmpty(geom)) AS empty
FROM iris_staging.boris_zones;

SELECT source_id, zone_name, reference_date, land_value_eur_m2,
       ROUND(area_m2::numeric, 2) AS area_m2,
       ST_SRID(geom) AS srid, ST_IsValid(geom) AS valid
FROM iris_staging.boris_zones
LIMIT 10;
```

Use `\q` to exit. More queries are in `sql/validation.sql`.

## 6. Schema and idempotency

See `SCHEMA.md`. Rows use `(source_key, source_id, reference_date)` as their primary key. Every accepted geometry is passed through `shapely.make_valid()` before and after projection. Polygon components are retained, holes preserved, multipart geometries normalized and final emptiness/validity/finite area checked.

WFS coordinates are interpreted using declared CRS and GML authority axis order; coordinate transformations use `always_xy=True` after normalization. A fallback CRS is never assigned silently to GML without metadata. Missing date/value fields are retained as missing, not invented; inspect mapping before a final run.

Upserts use parameterized SQL with a deterministic content hash. Unchanged rows are not updated, preserving `ingested_at`. A database load commits in one transaction; exceptions roll back the batch. Extraction is separate, so a failed network download does not cause partial database loading.

## 7. Error handling and limitations

- HTTP timeout: 15s connection / 90s read. Three bounded retries with backoff for transient errors; 404 is an immediate failure. Failure reports preserve progress. The retry policy does not bypass access restrictions.
- GetCapabilities, DescribeFeatureType and OWS ExceptionReport responses are checked. XML external entity resolution is disabled.
- Duplicate IDs across pages, changing known hit counts, ignored page sizes and incomplete full-download counts fail the run. A page shorter than requested does not automatically mean end-of-data.
- Source services may change data while paging. With no stable sort configured, server order is used. Even with sort, there is no remote snapshot-isolation guarantee. `complete_for_query` indicates matching counts, not a certified authoritative snapshot.
- All accepted records are held in memory for review before a transactional load. Start small; very large multi-state/history downloads may need a disk-backed batch design. There is no resume implementation in this version. Reruns safely upsert existing results.
- Real downloads and external map tiles require network access. The default service and NRW endpoint checks are dated observations, not availability guarantees.
- A land-value zone is not a cadastral ownership boundary. Its area is projected polygon area, not developable area. A standard land value is not a complete market valuation. No GRZ/GFZ, HBU, PV, BESS or financial advice is calculated.
- This is a local single-user app. Do not expose it as a public arbitrary-URL fetcher. Source credentials/authenticated WFS are outside this version's scope.
- Database/GeoPackage rows contain source identifiers and attributes; see DATA_SOURCES.md for source attribution and licensing. Source units must be checked before mapping another service to `land_value_eur_m2`.

## 8. Submission checklist

1. Obtain the working NRW endpoint or written approval for the fallback.
2. Run the offline tests and Docker database smoke test.
3. Check a real source sample in QGIS; validate the mapped date, ID, value and units.
4. Run the approved extraction scope and save validation / row-count / idempotency evidence.
5. Include README, Docker configuration, dependencies, tests, small fixtures, schema mapping and limitations.
6. Exclude `.env`, passwords, caches and large raw downloads. Keep small approved output samples.
7. Keep the repository private or submit the password-protected archive as requested by the email. Reference TASK-CRE-05 in the repository/archive and reply subject.

## Project files

```text
app.py                       Streamlit source controls, review, exports and database actions
src/config.py                Editable source configuration and source isolation key
src/wfs.py                   WFS discovery, XML/GeoJSON parsing and linked-geometry requests
src/pipeline.py              Paging, validation, projection, mapping and run reports
src/export.py                GeoPackage, GeoJSON and CSV generation
src/database.py              Restricted parameterized upserts and database inspection
src/cli.py                   Reproducible command-line execution
sql/init.sh                  One-time administrative local database provisioning
sql/validation.sql           Review and validation queries
tests/                       Offline processing tests, fixtures and database smoke test
evidence/                    Captured development outputs and verification status
```
