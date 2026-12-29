from dataclasses import dataclass
import json
from lxml import etree
from pyproj import CRS
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from shapely.geometry import Polygon, MultiPolygon, shape

GML = "http://www.opengis.net/gml/3.2"
XLINK = "http://www.w3.org/1999/xlink"
FES = "http://www.opengis.net/fes/2.0"
PARSER = dict(resolve_entities=False, no_network=True, load_dtd=False)


def xml_root(content):
    root = etree.fromstring(content, etree.XMLParser(**PARSER))
    if root.xpath("//*[local-name()='Exception' or local-name()='ServiceException']"):
        raise ValueError("WFS exception: " + " ".join(root.itertext()).strip()[:1500])
    return root


def local_name(element):
    return etree.QName(element).localname


def attributes(element):
    # Keep full paths and repeated values: no collisions between nested attributes.
    output = {}

    def walk(node, path):
        tag = local_name(node)
        if etree.QName(node).namespace in {
            GML,
            "http://www.opengis.net/gml",
        } and tag in {
            "Polygon",
            "MultiSurface",
            "MultiPolygon",
            "Surface",
            "Point",
            "Curve",
            "MultiGeometry",
        }:
            return
        path = f"{path}/{tag}" if path else tag
        value = node.get(f"{{{XLINK}}}href")
        if value is None and len(node) == 0:
            value = (node.text or "").strip() or None
        if value is not None:
            if path in output:
                if not isinstance(output[path], list):
                    output[path] = [output[path]]
                output[path].append(value)
            else:
                output[path] = value
        for child in node:
            if isinstance(child.tag, str):
                walk(child, path)

    for child in element:
        if isinstance(child.tag, str):
            walk(child, "")
    return output


def field(properties, name):
    if not name:
        return None
    if name in properties:
        return properties[name]
    local = name.split(":")[-1]
    matches = [v for k, v in properties.items() if k.split("/")[-1] == local]
    if len(matches) > 1:
        raise ValueError(f"Ambiguous field {name}; use its full attribute path")
    return matches[0] if matches else None


def ring_coordinates(ring):
    pos_list = ring.find(".//{*}posList")
    if pos_list is not None:
        ancestor_dims = pos_list.xpath(
            "ancestor-or-self::*[@srsDimension]/@srsDimension"
        )
        dimension = int(ancestor_dims[-1]) if ancestor_dims else 2
        values = [float(x) for x in (pos_list.text or "").split()]
        if len(values) % dimension:
            raise ValueError("Invalid GML coordinate dimensions")
        return [tuple(values[i : i + 2]) for i in range(0, len(values), dimension)]
    positions = ring.findall(".//{*}pos")
    if positions:
        return [tuple(float(x) for x in point.text.split()[:2]) for point in positions]
    coords = ring.find(".//{*}coordinates")
    if coords is not None:
        return [
            tuple(float(x) for x in pair.split(",")[:2]) for pair in coords.text.split()
        ]
    raise ValueError("Unsupported GML ring encoding; no linear positions")


def parse_geometry(element, fallback_crs=""):
    polygons = element.xpath(
        ".//*[local-name()='Polygon' or local-name()='PolygonPatch']"
    )
    if not polygons:
        return None, None
    # Never silently approximate curved boundaries.
    if element.xpath(
        ".//*[local-name()='Arc' or local-name()='ArcString' or local-name()='Circle']"
    ):
        raise ValueError("Curved GML requires an explicit curve handling adapter")
    parts, crs_names = [], set()
    for polygon in polygons:
        exterior = polygon.find("{*}exterior")
        if exterior is None:
            exterior = polygon.find("{*}outerBoundaryIs")
        if exterior is None:
            raise ValueError("Polygon has no exterior ring")
        interiors = polygon.findall("{*}interior") + polygon.findall(
            "{*}innerBoundaryIs"
        )
        parts.append(
            Polygon(
                ring_coordinates(exterior), [ring_coordinates(x) for x in interiors]
            )
        )
        srss = polygon.xpath("ancestor-or-self::*[@srsName]/@srsName")
        name = srss[-1] if srss else fallback_crs
        if not name:
            raise ValueError("Geometry CRS missing; configure documented fallback CRS")
        crs_names.add(CRS.from_user_input(str(name)).to_string())
    if len(crs_names) != 1:
        raise ValueError("Mixed CRS within one feature")
    crs_name = crs_names.pop()
    geometry = MultiPolygon(parts)
    crs = CRS.from_user_input(crs_name)
    if crs.axis_info and crs.axis_info[0].direction.lower() in {"north", "south"}:
        from shapely.ops import transform

        geometry = transform(lambda x, y: (y, x), geometry)
    return geometry, crs_name


@dataclass
class Feature:
    id: str
    properties: dict
    geometry: object = None
    crs: str | None = None
    error: str | None = None


@dataclass
class Page:
    features: list
    matched: int | None
    returned: int


def parse_page(content, source):
    if content.lstrip().startswith(b"{"):
        data = json.loads(content)
        if data.get("type") != "FeatureCollection":
            raise ValueError("Expected GeoJSON FeatureCollection")
        crs = (
            data.get("crs", {}).get("properties", {}).get("name") or source.geojson_crs
        )
        features = []
        for item in data.get("features", []):
            try:
                geometry = shape(item["geometry"]) if item.get("geometry") else None
                features.append(
                    Feature(
                        str(item.get("id") or ""),
                        item.get("properties") or {},
                        geometry,
                        crs,
                    )
                )
            except Exception as error:
                features.append(
                    Feature(
                        str(item.get("id") or ""),
                        item.get("properties") or {},
                        error=str(error),
                    )
                )
        matched = data.get("numberMatched", data.get("totalFeatures"))
    else:
        root = xml_root(content)
        if local_name(root) != "FeatureCollection":
            raise ValueError("Response is not a WFS FeatureCollection")
        members = root.xpath(
            "./*[local-name()='member' or local-name()='featureMember']/*"
        )
        members += root.xpath("./*[local-name()='featureMembers']/*")
        features = []
        for element in members:
            identifier = (
                element.get(f"{{{GML}}}id")
                or element.get("{http://www.opengis.net/gml}id")
                or element.get("fid")
                or ""
            )
            props = attributes(element)
            try:
                geometry, crs = parse_geometry(element, source.fallback_crs)
                features.append(Feature(identifier, props, geometry, crs))
            except Exception as error:
                features.append(Feature(identifier, props, error=str(error)))
        matched = root.get("numberMatched") or root.get("numberOfFeatures")
        returned = root.get("numberReturned")
        if returned and int(returned) != len(features):
            raise ValueError("Parsed count differs from numberReturned")
    return Page(
        features, int(matched) if str(matched).isdigit() else None, len(features)
    )


class Client:
    def __init__(self, source):
        self.source = source
        self.namespaces = {}
        self.session = requests.Session()
        retries = Retry(
            total=3,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            respect_retry_after_header=False,
        )
        self.session.mount("https://", HTTPAdapter(max_retries=retries))
        self.session.mount("http://", HTTPAdapter(max_retries=retries))

    def close(self):
        self.session.close()

    def request(self, params):
        params = {"service": "WFS", "version": "2.0.0", **params}
        response = self.session.get(self.source.url, params=params, timeout=(15, 90))
        response.raise_for_status()
        if not response.content.lstrip().startswith(b"{"):
            xml_root(response.content)
        return response.content

    def capabilities(self):
        content = self.request({"request": "GetCapabilities"})
        root = xml_root(content)
        versions = root.xpath("//*[local-name()='ServiceTypeVersion']/text()")
        if root.get("version") != "2.0.0" and "2.0.0" not in versions:
            raise ValueError("This adapter requires WFS 2.0.0")
        layers = []
        for node in root.iter():
            self.namespaces.update({k: v for k, v in node.nsmap.items() if k})
        for item in root.xpath("//*[local-name()='FeatureType']"):

            def value(name):
                nodes = item.xpath(f"./*[local-name()='{name}']/text()")
                return nodes[0] if nodes else ""

            layers.append(
                {
                    "layer": value("Name"),
                    "title": value("Title"),
                    "crs": value("DefaultCRS"),
                }
            )
        return layers, content

    def describe(self):
        return self.request(
            {"request": "DescribeFeatureType", "typeNames": self.source.layer}
        )

    def filter_xml(self):
        if not self.source.filter_value:
            return None
        if not self.source.filter_field:
            raise ValueError("Set the filter property")
        root = etree.Element(f"{{{FES}}}Filter", nsmap={**self.namespaces, "fes": FES})
        equal = etree.SubElement(root, f"{{{FES}}}PropertyIsEqualTo")
        etree.SubElement(equal, f"{{{FES}}}ValueReference").text = (
            self.source.filter_field
        )
        etree.SubElement(equal, f"{{{FES}}}Literal").text = self.source.filter_value
        return etree.tostring(root, encoding="unicode")

    def page(self, start, count):
        params = {
            "request": "GetFeature",
            "typeNames": self.source.layer,
            "startIndex": start,
            "count": count,
            "srsName": "urn:ogc:def:crs:EPSG::25832",
        }
        if self.source.output_format:
            params["outputFormat"] = self.source.output_format
        if self.source.sort_field:
            params["sortBy"] = self.source.sort_field
        if self.filter_xml():
            params["filter"] = self.filter_xml()
        content = self.request(params)
        return parse_page(content, self.source), content

    def linked_geometries(self, ids):
        output = {}
        for start in range(0, len(ids), 30):
            batch = ids[start : start + 30]
            params = {
                "request": "GetFeature",
                "typeNames": self.source.geometry_layer,
                "resourceId": ",".join(batch),
                "srsName": "urn:ogc:def:crs:EPSG::25832",
            }
            page = parse_page(self.request(params), self.source)
            for feature in page.features:
                if feature.id in output:
                    raise ValueError("Duplicate linked geometry ID")
                output[feature.id] = feature
        return output
