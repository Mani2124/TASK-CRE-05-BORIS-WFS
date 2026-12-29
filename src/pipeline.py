from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import math
from shapely import make_valid, force_2d
from shapely.geometry import MultiPolygon
from shapely.ops import transform, unary_union
from pyproj import CRS, Transformer
from .wfs import Client, field


def polygon_parts(geometry):
    if geometry.geom_type == "Polygon":
        return [geometry]
    if hasattr(geometry, "geoms"):
        return [part for item in geometry.geoms for part in polygon_parts(item)]
    return []


def clean_geometry(geometry, crs):
    if geometry is None or geometry.is_empty:
        raise ValueError("Missing or empty geometry")
    original_valid = geometry.is_valid
    geometry = make_valid(force_2d(geometry))
    parts = polygon_parts(geometry)
    if not parts:
        raise ValueError("No polygon component after make_valid")
    geometry = unary_union(parts)
    transformer = Transformer.from_crs(CRS.from_user_input(crs), 25832, always_xy=True)
    geometry = make_valid(transform(transformer.transform, geometry))
    geometry = MultiPolygon(polygon_parts(unary_union(polygon_parts(geometry))))
    if geometry.is_empty or not geometry.is_valid:
        raise ValueError("Invalid repaired polygon")
    if not math.isfinite(geometry.area) or geometry.area <= 0:
        raise ValueError("Nonpositive or nonfinite area")
    if not all(math.isfinite(x) for x in geometry.bounds):
        raise ValueError("Nonfinite coordinates")
    return geometry, not original_valid


def value_decimal(value):
    if value is None or value == "":
        return None
    if isinstance(value, list):
        raise ValueError("Multiple land values: configure an unambiguous property")
    try:
        result = Decimal(str(value).strip().replace(",", "."))
    except InvalidOperation as error:
        raise ValueError(f"Invalid numeric land value: {value}") from error
    if not result.is_finite() or result < 0:
        raise ValueError("Land value must be finite and nonnegative")
    return str(result)


def reference_id(value):
    if isinstance(value, list):
        if len(value) != 1:
            raise ValueError("Multiple geometry links require a source adapter")
        value = value[0]
    if not value:
        raise ValueError("Missing geometry reference")
    value = str(value)
    if value.startswith("urn:adv:oid:"):
        return value.removeprefix("urn:adv:oid:")
    if value.startswith("#"):
        return value[1:]
    # Never fetch arbitrary xlink URLs; resource IDs go to the configured endpoint only.
    if "://" in value:
        raise ValueError("HTTP geometry reference needs an explicit source adapter")
    return value


def convert(feature, source, linked):
    if feature.error:
        raise ValueError(feature.error)
    identifier = (
        feature.id
        if source.id_field == "__feature_id__"
        else field(feature.properties, source.id_field)
    )
    if not identifier or isinstance(identifier, list):
        raise ValueError("Missing or ambiguous stable feature ID")
    geometry, crs = feature.geometry, feature.crs
    geometry_source_id = None
    if geometry is None and source.geometry_layer:
        geometry_source_id = reference_id(
            field(feature.properties, source.geometry_link)
        )
        other = linked.get(geometry_source_id)
        if other is None:
            raise ValueError("Referenced zone polygon not returned")
        if other.error:
            raise ValueError(other.error)
        geometry, crs = other.geometry, other.crs
    geometry, repaired = clean_geometry(geometry, crs)
    date = field(feature.properties, source.date_field)
    name = field(feature.properties, source.name_field)
    if isinstance(date, list) or isinstance(name, list):
        raise ValueError("Date or name mapping is ambiguous")
    properties = {**feature.properties, "_geometry_source_id": geometry_source_id}
    record = {
        "source_key": source.key,
        "source_label": source.label,
        "source_url": source.url,
        "source_layer": source.layer,
        "source_id": str(identifier),
        "reference_date": str(date or ""),
        "zone_name": str(name) if name is not None else None,
        "land_value_eur_m2": value_decimal(
            field(feature.properties, source.value_field)
        ),
        "source_properties": properties,
        "geometry": geometry,
        "area_m2": geometry.area,
    }
    content = {k: v for k, v in record.items() if k not in {"geometry", "source_label"}}
    content["geometry_wkb"] = geometry.wkb_hex
    record["content_hash"] = hashlib.sha256(
        json.dumps(
            content, sort_keys=True, ensure_ascii=False, allow_nan=False
        ).encode()
    ).hexdigest()
    return record, repaired


@dataclass
class Result:
    records: list
    report: dict


def save_report(report, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")


def extract(
    source,
    limit=100,
    page_size=100,
    progress=None,
    report_path="reports/extraction.json",
):
    if limit < 0 or page_size < 1:
        raise ValueError("Limit must be >=0; page size must be >0")
    client = Client(source)
    records = []
    report = {
        "task": "TASK-CRE-05",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source": source.as_dict(),
        "limit": limit,
        "requested_page_size": page_size,
        "fetched": 0,
        "accepted": 0,
        "repaired": 0,
        "rejected": [],
        "pages": 0,
        "number_matched": None,
        "status": "running",
        "complete_for_query": False,
        "coverage_note": "Counts apply to the selected layer and filter, not necessarily the whole state. Live source changes may affect pagination.",
    }
    seen = set()
    page_signatures = set()
    try:
        layers, capabilities = client.capabilities()
        if source.layer not in {x["layer"] for x in layers}:
            raise ValueError(
                "Layer is not advertised. Use the exact name from Check connection."
            )
        folder = Path(report_path).parent
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "capabilities.xml").write_bytes(capabilities)
        (folder / "schema.xsd").write_bytes(client.describe())
        start = 0
        while True:
            count = min(page_size, limit - start) if limit else page_size
            page, raw = client.page(start, count)
            if report["pages"] == 0:
                report["number_matched"] = page.matched
                (
                    folder / "input_sample.xml"
                    if not raw.lstrip().startswith(b"{")
                    else folder / "input_sample.geojson"
                ).write_bytes(raw)
            elif (
                page.matched is not None
                and report["number_matched"] is not None
                and page.matched != report["number_matched"]
            ):
                raise ValueError(
                    "Source hit count changed during paging; restart the extraction"
                )
            if not page.features:
                break
            page_signature = hashlib.sha256(
                json.dumps(
                    [
                        {
                            "id": f.id,
                            "properties": f.properties,
                            "geometry": (
                                f.geometry.wkb_hex if f.geometry is not None else None
                            ),
                        }
                        for f in page.features
                    ],
                    sort_keys=True,
                    default=str,
                ).encode()
            ).hexdigest()
            if page_signature in page_signatures:
                raise ValueError("Repeated WFS page; pagination may have been ignored")
            page_signatures.add(page_signature)
            if len(page.features) > count:
                raise ValueError("Service ignored requested page size")
            linked = {}
            if source.geometry_layer:
                ids = []
                for feature in page.features:
                    if feature.geometry is None and not feature.error:
                        try:
                            ids.append(
                                reference_id(
                                    field(feature.properties, source.geometry_link)
                                )
                            )
                        except ValueError:
                            pass  # convert() records the specific rejection
                if ids:
                    linked = client.linked_geometries(list(dict.fromkeys(ids)))
            report["pages"] += 1
            for feature in page.features:
                report["fetched"] += 1
                identifier = (
                    feature.id
                    if source.id_field == "__feature_id__"
                    else field(feature.properties, source.id_field)
                )
                if identifier:
                    if str(identifier) in seen:
                        raise ValueError(
                            "Duplicate source ID across pages. Paging is unstable or IDs are not unique."
                        )
                    seen.add(str(identifier))
                try:
                    record, repaired = convert(feature, source, linked)
                    records.append(record)
                    report["repaired"] += int(repaired)
                except (ValueError, TypeError) as error:
                    report["rejected"].append(
                        {"source_id": str(identifier or ""), "reason": str(error)}
                    )
            report["accepted"] = len(records)
            start += len(page.features)
            if progress:
                progress(report.copy())
            matched = report["number_matched"]
            if matched is not None and start >= matched:
                break
            if limit and start >= limit:
                break
            # A short page may be a server cap, so continue until EOF or matched count.
        expected = report["number_matched"]
        report["complete_for_query"] = (
            expected is not None
            and report["fetched"] == expected
            and not report["rejected"]
        )
        if expected is not None and not limit and report["fetched"] != expected:
            raise ValueError("Full download count differs from source numberMatched")
        report["status"] = (
            "completed_with_rejections" if report["rejected"] else "completed"
        )
        report["paging_note"] = (
            "Explicit sort configured"
            if source.sort_field
            else "Server default order; hit-count and duplicate checks used. No snapshot isolation guarantee."
        )
        return Result(records, report)
    except Exception as error:
        report["status"] = "failed"
        report["error"] = str(error)
        raise
    finally:
        client.close()
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        save_report(report, report_path)
