import html
import json
from dataclasses import replace
from pathlib import Path
import folium
import streamlit as st
import streamlit.components.v1 as components
from src.config import Source, NRW
from src.wfs import Client
from src.pipeline import extract, save_report
from src.export import dataframe, geopackage_bytes, geojson_bytes, csv_bytes
from src import database

st.set_page_config(
    page_title="IRIS TASK 05", page_icon="🗺️", layout="wide"
)
st.markdown(
    """<style>
.block-container {max-width:1450px;padding-top:2rem}
[data-testid="stMetric"] {background:#f1f5f9;padding:16px;border-radius:12px}
</style>""",
    unsafe_allow_html=True,
)
st.title("IRIS Task 05: WFS land-value zones")
st.caption(
    "TASK-CRE-05 | WFS"
    
    
)

with st.sidebar:
    st.header("1 · Choose a source")
    preset = st.selectbox(
        "Source", ["Brandenburg · development", "NRW · assigned endpoint", "Custom WFS"]
    )
    if preset.startswith("NRW"):
        base = Source(
            label="NRW — assigned source",
            url=NRW,
            layer="nw_boris_brw",
            date_field="STAG",
            value_field="BRW",
            name_field="GENA",
            geometry_layer="",
            geometry_link="",
            filter_field="",
            filter_value="",
        )
    else:
        base = Source()
        if preset == "Custom WFS":
            base = replace(
                base,
                label="Custom source",
                layer="",
                geometry_layer="",
                geometry_link="",
                date_field="",
                value_field="",
                name_field="",
                filter_field="",
                filter_value="",
            )

    def text(label, field):
        return st.text_input(
            label, value=getattr(base, field), key=f"{preset}:{field}"
        ).strip()

    label = text("Source label", "label")
    url = text("WFS endpoint URL", "url")
    layer = text("Layer name (including prefix)", "layer")
    with st.expander("Attribute mapping", expanded=False):
        st.caption(
            "Use __feature_id__ for the WFS feature ID. Nested GML fields support full paths."
        )
        id_field = text("Unique ID property", "id_field")
        date_field = text("Reference date property", "date_field")
        value_field = text("Land value property (EUR/m²)", "value_field")
        name_field = text("Zone name / municipality property", "name_field")
    with st.expander("Filter and linked geometry", expanded=False):
        st.caption(
            "Brandenburg stores values and polygons in separate linked layers. Other services may embed polygons directly."
        )
        filter_field = text("Equality filter property", "filter_field")
        filter_value = text("Equality filter value (blank = no filter)", "filter_value")
        geometry_layer = text("Linked polygon layer (optional)", "geometry_layer")
        geometry_link = text("Geometry reference property (optional)", "geometry_link")
    with st.expander("Advanced WFS settings", expanded=False):
        sort_field = text("Stable unique sort property (optional)", "sort_field")
        output_format = text(
            "Advertised outputFormat (blank = GML default)", "output_format"
        )
        fallback_crs = text("Fallback CRS only if missing from GML", "fallback_crs")
        geojson_crs = text("CRS for GeoJSON without CRS metadata", "geojson_crs")
        st.caption(
            "Use a public WFS you trust. This app is designed for local use, not public multi-user hosting."
        )
    source = None
    try:
        source = Source(
            label,
            url,
            layer,
            id_field,
            date_field,
            value_field,
            name_field,
            geometry_layer,
            geometry_link,
            filter_field,
            filter_value,
            sort_field,
            output_format,
            fallback_crs,
            geojson_crs,
        )
    except ValueError as error:
        st.info(str(error))

if preset.startswith("Brandenburg"):
    st.info(
        "Development source: Brandenburg. Default reference-date filter: 2026-01-01. This is not NRW completion evidence."
    )
elif preset.startswith("NRW"):
    st.warning(
        "Assigned NRW endpoint returned HTTP 404 in the supplied verification. Check it again or paste the corrected endpoint. No automatic state substitution occurs."
    )

connection_tab, extraction_tab, database_tab, help_tab = st.tabs(
    ["1. Connection", "2. Extract & review", "3. Database", "4. Guide"]
)

with connection_tab:
    st.subheader("Check the service before downloading")
    st.write(
        "Test the endpoint, inspect its exact layer names, and review the field mapping."
    )
    if st.button("Check connection", type="primary", disabled=source is None):
        client = Client(source)
        try:
            with st.spinner("Reading WFS capabilities and schema…"):
                layers, capabilities = client.capabilities()
                schema = (
                    client.describe()
                    if source.layer in {x["layer"] for x in layers}
                    else b""
                )
                st.session_state["discovery"] = {
                    "signature": source.signature,
                    "layers": layers,
                    "capabilities": capabilities,
                    "schema": schema,
                }
            st.success("WFS 2.0 connection successful.")
        except Exception as error:
            st.error(f"Connection failed: {error}")
        finally:
            client.close()
    discovery = st.session_state.get("discovery")
    if source and discovery and discovery["signature"] == source.signature:
        st.dataframe(discovery["layers"], width="stretch", hide_index=True)
        st.download_button(
            "Download capabilities", discovery["capabilities"], "capabilities.xml"
        )
        if discovery["schema"]:
            st.download_button(
                "Download layer schema", discovery["schema"], "schema.xsd"
            )
            with st.expander("View schema"):
                st.code(discovery["schema"].decode(), language="xml")
        else:
            st.warning(
                "The entered layer is not advertised. Copy the exact layer name from the table."
            )
    if source:
        st.download_button(
            "Download source configuration",
            json.dumps(source.as_dict(), indent=2),
            "source.json",
            mime="application/json",
        )

with extraction_tab:
    st.subheader("Download a sample first")
    a, b = st.columns(2)
    limit = a.number_input(
        "Maximum features (0 = all matching features)", min_value=0, value=100, step=100
    )
    page_size = b.number_input(
        "Features per request", min_value=1, max_value=1000, value=100, step=50
    )
    if not limit:
        st.caption(
            "All refers to the current layer and filter. Large downloads run in this session and may take time."
        )
    if st.button(
        "Extract & validate polygons", type="primary", disabled=source is None
    ):
        st.session_state.pop("result", None)
        status = st.empty()
        bar = st.progress(0.0)

        def update(report):
            total = report["number_matched"]
            target = (
                min(limit, total) if limit and total is not None else (limit or total)
            )
            if target:
                bar.progress(min(report["fetched"] / max(target, 1), 1.0))
            status.write(
                f"Fetched {report['fetched']:,} · Accepted {report['accepted']:,} · Rejected {len(report['rejected']):,}"
            )

        try:
            with st.spinner("Downloading and validating. No database writes yet…"):
                result = extract(source, int(limit), int(page_size), update)
                st.session_state["result"] = {
                    "signature": source.signature,
                    "value": result,
                }
            bar.progress(1.0)
            st.success("Extraction finished. Review the coverage and attributes below.")
        except Exception as error:
            st.error(f"Extraction failed: {error}")
            if Path("reports/extraction.json").exists():
                st.download_button(
                    "Download failure report",
                    Path("reports/extraction.json").read_bytes(),
                    "extraction_failure.json",
                )
    saved = st.session_state.get("result")
    active = bool(saved and source and saved["signature"] == source.signature)
    if saved and not active:
        st.warning(
            "Source settings changed. Extract again to review or store data from these settings."
        )
    if active:
        result = saved["value"]
        report = result.report
        cols = st.columns(4)
        cols[0].metric("Fetched", f"{report['fetched']:,}")
        cols[1].metric("Accepted polygons", f"{report['accepted']:,}")
        cols[2].metric("Repaired geometries", f"{report['repaired']:,}")
        cols[3].metric("Rejected", len(report["rejected"]))
        st.write(
            f"**Coverage:** {'All matched features fetched and accepted' if report['complete_for_query'] else 'Partial sample, unknown total, or rejected records'} · Source matches: {report['number_matched']}"
        )
        st.caption(report["coverage_note"])
        if result.records:
            dates = sorted(
                {r["reference_date"] or "not supplied" for r in result.records}
            )
            st.write("Reference dates:", ", ".join(dates[:15]))
            frame = dataframe(result.records)
            table = frame.drop(
                columns=["geometry", "source_properties", "content_hash"]
            )
            st.dataframe(table, width="stretch", hide_index=True)
            with st.expander("Map preview (first 1,000 polygons)", expanded=True):
                preview = frame.head(1000).to_crs(4326)
                bounds = preview.total_bounds
                centre = [(bounds[1] + bounds[3]) / 2, (bounds[0] + bounds[2]) / 2]
                map_object = folium.Map(
                    location=centre, tiles="OpenStreetMap", zoom_start=10
                )
                geo = json.loads(
                    preview.drop(columns=["source_properties"]).to_json(drop_id=True)
                )
                folium.GeoJson(
                    geo,
                    style_function=lambda f: {
                        "color": "#166534",
                        "weight": 1.5,
                        "fillColor": "#22c55e",
                        "fillOpacity": 0.28,
                    },
                    tooltip=folium.GeoJsonTooltip(
                        fields=[
                            "source_id",
                            "zone_name",
                            "reference_date",
                            "land_value_eur_m2",
                            "area_m2",
                        ],
                        aliases=[
                            "Source ID",
                            "Zone",
                            "Reference date",
                            "EUR / m²",
                            "Zone area m²",
                        ],
                    ),
                ).add_to(map_object)
                map_object.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]])
                components.html(map_object.get_root().render(), height=500)
                st.caption(
                    "Map display uses EPSG:4326; validated polygons and GeoPackage use EPSG:25832. © OpenStreetMap contributors."
                )
            st.subheader("Download results")
            if st.button("Prepare export files"):
                with st.spinner("Preparing in-memory files…"):
                    st.session_state["exports"] = {
                        "signature": source.signature,
                        "report_time": report["started_at"],
                        "gpkg": geopackage_bytes(result.records),
                        "geojson": geojson_bytes(result.records),
                        "csv": csv_bytes(result.records),
                    }
            exports = st.session_state.get("exports")
            if (
                exports
                and exports["signature"] == source.signature
                and exports["report_time"] == report["started_at"]
            ):
                x, y, z = st.columns(3)
                x.download_button(
                    "GeoPackage · EPSG:25832",
                    exports["gpkg"],
                    "TASK-CRE-05-zones-EPSG25832.gpkg",
                    "application/geopackage+sqlite3",
                )
                y.download_button(
                    "CSV · attributes + projected WKT",
                    exports["csv"],
                    "TASK-CRE-05-zones.csv",
                    "text/csv",
                )
                z.download_button(
                    "GeoJSON · EPSG:4326",
                    exports["geojson"],
                    "TASK-CRE-05-zones-WGS84.geojson",
                    "application/geo+json",
                )
        st.download_button(
            "Download validation report",
            json.dumps(report, indent=2),
            "TASK-CRE-05-validation.json",
            "application/json",
        )
        if report["rejected"]:
            st.warning(
                "Rejected records are not loaded. Inspect their reasons and correct the source adapter before treating the run as complete."
            )
            st.dataframe(report["rejected"], width="stretch")

with database_tab:
    st.subheader("PostGIS staging")
    st.write(
        "Only the dedicated iris_staging.boris_zones table is writable by the application role."
    )
    if st.button("Check database & stored sources"):
        try:
            overview = database.overview()
            st.session_state["db_overview"] = overview
            save_report(overview, "reports/database_validation.json")
        except Exception:
            st.error(
                "Database connection failed. Check Docker logs and PGHOST / PGPORT / PGDATABASE / PGUSER / PGPASSWORD. No passwords are displayed."
            )
    if "db_overview" in st.session_state:
        overview = st.session_state["db_overview"]
        st.write("Connected user:", overview["user"])
        st.dataframe(overview["sources"], width="stretch", hide_index=True)
        with st.expander("Database version and permissions"):
            st.json({k: v for k, v in overview.items() if k != "sources"})
    saved = st.session_state.get("result")
    active = bool(saved and source and saved["signature"] == source.signature)
    ready = (
        active
        and bool(saved["value"].records)
        and not saved["value"].report["rejected"]
    )
    if st.button(
        "Store validated results in PostGIS", type="primary", disabled=not ready
    ):
        try:
            with st.spinner("Upserting validated polygons in one transaction…"):
                write_report = database.write_records(saved["value"].records)
            st.success(
                f"Committed: {write_report['inserted_or_updated']:,} inserted or updated; {write_report['unchanged']:,} unchanged."
            )
            st.json(write_report)
            st.session_state["db_overview"] = database.overview()
        except Exception:
            st.error(
                "Database write failed and was rolled back. Check the database logs and reports/database_write.json."
            )
    st.caption(
        "Press Store again on the same results to check idempotency: expected 0 changed, all unchanged. Brandenburg and NRW have separate source keys."
    )

with help_tab:
    st.markdown("""
**Workflow**
1. Choose Brandenburg for development, NRW for the assignment, or paste a custom public WFS URL and layer.
2. Check connection. Inspect the schema and set field mappings. WFS 2.0 and supported linear polygon encodings are required.
3. Extract 100 features first. Review values, dates, source IDs, area and rejection reasons.
4. Download the GeoPackage and inspect it in QGIS. Its CRS is EPSG:25832.
5. Store accepted records in PostGIS. Store the same results again to verify idempotency.
6. Increase the feature limit only after the sample is correct. Zero downloads all records matching the selected filter.

**Switching to NRW**
Choose the NRW preset and replace its URL when a working endpoint is supplied. Inspect exact layer names,
ID, date and value properties. Clear linked-geometry settings if polygons are embedded in each feature.
Changing only the URL is sufficient only when the two services share the same schema and encoding.

**Coverage**
Brandenburg is development evidence, not proof of NRW ingestion. A sample is not a full-state result.
Standard land values are not a complete property valuation, a GRZ/GFZ calculation or an ownership boundary.

**Exports**
GeoPackage: EPSG:25832 polygons and attributes. CSV: attributes and EPSG:25832 WKT.
GeoJSON: EPSG:4326 for interoperability. Download reports and source configuration with your submission.
""")
