# Schema mapping

Target: `iris_staging.boris_zones`. Geometry: `MultiPolygon`, EPSG:25832.

| Target column | Brandenburg mapping / meaning |
|---|---|
| source_key | SHA-256 prefix of normalized endpoint + layer; source isolation |
| source_label | User-facing state/source description |
| source_url | Configured base WFS endpoint |
| source_layer | Value layer name |
| source_id | `gml:id` of `br:BR_Bodenrichtwert` (the value record, not the linked polygon ID) |
| reference_date | `stichtag`; source text retained |
| zone_name | `bodenrichtwertzoneName` |
| land_value_eur_m2 | `bodenrichtwert`, finite nonnegative decimal; source unit must be verified |
| source_properties | Original flattened path attributes in JSONB, including reference to polygon ID |
| geom | Polygon from `br:BR_BodenrichtwertFlaeche`, joined using `gehoertZu`, repaired and projected |
| area_m2 | Area of repaired projected polygon; not a parcel valuation |
| content_hash | Deterministic data and geometry hash used to skip unchanged updates |
| ingested_at | Database timestamp on insert or changed upsert |

The primary key is `(source_key, source_id, reference_date)`. Geometry IDs are preserved in `source_properties._geometry_source_id`. There is no assumption that a zone name is unique. Multiple dates are not dissolved, and different sources are not merged by proximity. Each returned WFS feature ID must be unique within an extraction; repeats are treated as a paging/source-key error.

Nested attributes are flattened as paths (for example `gemeinde/AX_Gemeindekennzeichen/gemeinde`). Repeated values remain lists. Full paths can be used in the mapping controls to avoid ambiguous leaf names. The original XML structure is represented by these paths, not a byte-for-byte XML copy; the first downloaded page is retained separately as evidence.

NRW target mapping must be verified against a working DescribeFeatureType before real loading. The dashboard does not infer a compatible NRW schema from Brandenburg.
