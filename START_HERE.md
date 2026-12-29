# Start here

1. Install/open Docker Desktop with Linux containers enabled.
2. Extract this ZIP and open PowerShell in the folder containing `compose.yaml`.
3. Run:

```powershell
Copy-Item .env.example .env
docker compose up --build -d
```

The example passwords are local development placeholders; edit `.env` before first startup to use your own.

4. Open http://localhost:8501.
5. Keep **Brandenburg · development** selected. Click **Check connection**.
6. In **Extract & review**, download 100 features first. Check the values, dates and map.
7. Click **Prepare export files**, download the EPSG:25832 GeoPackage and inspect it in QGIS.
8. In **Database**, check the connection, then click **Store validated results in PostGIS**.
9. Store the same result again: expect zero changed records.
10. Run:

```powershell
docker compose exec app python -m pytest -q
docker compose exec app python -m tests.smoke_database
```

Read `README.md` for the full guide and troubleshooting. The database is on host port 55432; the app already has its connection settings from Compose. Do not copy connection settings from your previous furniture-store project.

## NRW switch

Choose **NRW · assigned endpoint** and enter a corrected URL when provided. Check the advertised layer and field mappings before downloading. Clear linked-geometry settings if NRW returns polygons directly. Other states are available through **Custom WFS** with editable URL, layer and mapping settings.

## Submission status

The NRW URL supplied in the assignment returned 404 during verification. The included real source evidence is from Brandenburg. This package implements the reusable workflow, but do not claim the NRW objective is complete until you ingest the approved NRW source or receive approval for an alternative.

Docker/PostGIS integration was not run in the build environment because Docker was unavailable. Run the provided database smoke test on your machine and include the generated report before submission.
