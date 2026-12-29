import io
import json
import geopandas as gpd
import pyogrio


def dataframe(records):
    items = []
    for record in records:
        item = {**record}
        item["source_properties"] = json.dumps(
            item["source_properties"], ensure_ascii=False
        )
        if item["land_value_eur_m2"] is not None:
            item["land_value_eur_m2"] = float(item["land_value_eur_m2"])
        items.append(item)
    if not items:
        raise ValueError("No accepted polygons to export")
    return gpd.GeoDataFrame(items, geometry="geometry", crs=25832)


def geopackage_bytes(records):
    # In-memory GDAL output avoids Windows TemporaryDirectory / SQLite file locks.
    buffer = io.BytesIO()
    pyogrio.write_dataframe(
        dataframe(records), buffer, driver="GPKG", layer="land_value_zones"
    )
    return buffer.getvalue()


def geojson_bytes(records):
    # RFC 7946 GeoJSON uses longitude/latitude. Use GeoPackage for EPSG:25832.
    return dataframe(records).to_crs(4326).to_json(drop_id=True).encode("utf-8")


def csv_bytes(records):
    frame = dataframe(records)
    frame["geometry_wkt_epsg25832"] = frame.geometry.to_wkt()
    return frame.drop(columns="geometry").to_csv(index=False).encode("utf-8-sig")
