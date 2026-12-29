import json
from dataclasses import replace
from pathlib import Path
import geopandas as gpd
import pytest
from shapely.geometry import Polygon, Point
from src.config import Source, NRW
from src.wfs import parse_page, Client, Feature, Page
from src.pipeline import clean_geometry, convert, extract
from src.export import geopackage_bytes, geojson_bytes

FIXTURES = Path(__file__).parent / "fixtures"


def records():
    source = Source()
    values = parse_page((FIXTURES / "brandenburg_values.gml").read_bytes(), source)
    geometries = parse_page(
        (FIXTURES / "brandenburg_geometry.gml").read_bytes(), source
    )
    linked = {feature.id: feature for feature in geometries.features}
    return [convert(feature, source, linked)[0] for feature in values.features]


def test_real_source_join():
    rows = records()
    assert len(rows) == 3
    assert all(r["geometry"].is_valid and r["geometry"].area > 0 for r in rows)
    assert all(r["land_value_eur_m2"] is not None for r in rows)
    assert all(r["reference_date"] == "2026-01-01" for r in rows)
    assert all(r["source_properties"]["_geometry_source_id"] for r in rows)


def test_invalid_polygon_repaired_without_filling_holes():
    crossed = Polygon([(0, 0), (100, 100), (0, 100), (100, 0), (0, 0)])
    result, repaired = clean_geometry(crossed, 25832)
    assert repaired and result.is_valid and result.area == 5000
    donut = Polygon(
        [(0, 0), (100, 0), (100, 100), (0, 100)],
        holes=[[(10, 10), (20, 10), (20, 20), (10, 20)]],
    )
    result, _ = clean_geometry(donut, 25832)
    assert result.area == 9900


def test_project_to_metres():
    polygon = Polygon([(7, 51), (7.001, 51), (7.001, 51.001), (7, 51.001)])
    result, _ = clean_geometry(polygon, 4326)
    assert 5000 < result.area < 10000
    assert result.bounds[0] > 100000


@pytest.mark.parametrize("geometry", [None, Point(7, 51), Polygon()])
def test_missing_or_nonpolygon_rejected(geometry):
    with pytest.raises(ValueError):
        clean_geometry(geometry, 25832)


def test_crs_exports_and_windows_safe_repeat():
    rows = records()
    for _ in range(2):
        data = geopackage_bytes(rows)
        import io

        frame = gpd.read_file(io.BytesIO(data))
        assert frame.crs.to_epsg() == 25832
        assert len(frame) == 3
        assert frame["source_id"].is_unique
    content = json.loads(geojson_bytes(rows))
    coordinate = content["features"][0]["geometry"]["coordinates"][0][0][0]
    assert 10 < coordinate[0] < 16 and 50 < coordinate[1] < 55


def test_source_separation_and_content_stability():
    assert Source().key != replace(Source(), url=NRW).key
    assert Source().key == replace(Source(), label="Renamed").key
    assert [r["content_hash"] for r in records()] == [
        r["content_hash"] for r in records()
    ]


def test_exception_xml_is_an_error():
    content = b"<ExceptionReport><Exception><ExceptionText>Bad layer</ExceptionText></Exception></ExceptionReport>"
    with pytest.raises(ValueError, match="Bad layer"):
        parse_page(content, Source())


def test_missing_link_rejected():
    source = Source()
    feature = parse_page(
        (FIXTURES / "brandenburg_values.gml").read_bytes(), source
    ).features[0]
    with pytest.raises(ValueError, match="not returned"):
        convert(feature, source, {})


def test_namespace_filter_escaped():
    client = Client(replace(Source(), filter_value="2026<&"))
    client.namespaces = {"br": "http://www.adv-online.de/namespaces/adv/br/3.0"}
    text = client.filter_xml()
    assert "xmlns:br=" in text and "&lt;&amp;" in text
    client.close()


def test_http_404_not_retried_as_valid_response(monkeypatch):
    import requests

    client = Client(Source())
    response = requests.Response()
    response.status_code = 404
    response.url = NRW
    monkeypatch.setattr(client.session, "get", lambda *a, **k: response)
    with pytest.raises(requests.HTTPError):
        client.request({"request": "GetCapabilities"})
    client.close()


def test_repeated_page_stops_and_reports_failure(monkeypatch, tmp_path):
    source = replace(Source(), geometry_layer="", filter_value="")
    geometry = Polygon(
        [(400000, 5700000), (400100, 5700000), (400100, 5700100), (400000, 5700100)]
    )
    feature = Feature(
        "same-id",
        {"stichtag": "2026-01-01", "bodenrichtwert": "100"},
        geometry,
        "EPSG:25832",
    )
    monkeypatch.setattr(
        Client, "capabilities", lambda self: ([{"layer": source.layer}], b"<ok/>")
    )
    monkeypatch.setattr(Client, "describe", lambda self: b"<schema/>")
    monkeypatch.setattr(
        Client, "page", lambda *a: (Page([feature], 2, 1), b"<FeatureCollection/>")
    )
    report = tmp_path / "run.json"
    with pytest.raises(ValueError, match="Duplicate source ID|Repeated WFS page"):
        extract(source, 0, 1, report_path=report)
    data = json.loads(report.read_text())
    assert data["status"] == "failed" and not data["complete_for_query"]


def test_input_without_id_is_rejected():
    source = replace(Source(), geometry_layer="")
    with pytest.raises(ValueError, match="stable feature ID"):
        convert(Feature("", {}, Point(0, 0), "EPSG:25832"), source, {})


def test_gml_latitude_longitude_authority_order():
    content = b"""<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2" xmlns:t="urn:test" numberReturned="1" numberMatched="1"><wfs:member><t:zone gml:id="one"><t:geom><gml:Polygon srsName="urn:ogc:def:crs:EPSG::4326"><gml:exterior><gml:LinearRing><gml:posList>51 7 51 7.01 51.01 7.01 51.01 7 51 7</gml:posList></gml:LinearRing></gml:exterior></gml:Polygon></t:geom></t:zone></wfs:member></wfs:FeatureCollection>"""
    feature = parse_page(content, Source()).features[0]
    assert feature.geometry.bounds == (7, 51, 7.01, 51.01)
