from datetime import datetime, timezone
import psycopg
from psycopg.types.json import Jsonb
from .pipeline import save_report

UPSERT = """
INSERT INTO iris_staging.boris_zones AS existing
(source_key,source_label,source_url,source_layer,source_id,reference_date,
 zone_name,land_value_eur_m2,source_properties,geom,area_m2,content_hash)
VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,ST_GeomFromWKB(%s,25832),%s,%s)
ON CONFLICT(source_key,source_id,reference_date) DO UPDATE SET
 source_label=EXCLUDED.source_label, zone_name=EXCLUDED.zone_name,
 land_value_eur_m2=EXCLUDED.land_value_eur_m2,
 source_properties=EXCLUDED.source_properties, geom=EXCLUDED.geom,
 area_m2=EXCLUDED.area_m2, content_hash=EXCLUDED.content_hash,ingested_at=now()
WHERE existing.content_hash IS DISTINCT FROM EXCLUDED.content_hash
"""


def connection():
    # Use standard PG* environment variables; never display connection passwords.
    return psycopg.connect("", connect_timeout=10)


def write_records(records, report_path="reports/database_write.json"):
    if not records:
        raise ValueError("No polygons to store")
    keys = [(r["source_key"], r["source_id"], r["reference_date"]) for r in records]
    if len(keys) != len(set(keys)):
        raise ValueError("Duplicate primary keys in input")
    report = {
        "attempted": len(records),
        "status": "failed",
        "time": datetime.now(timezone.utc).isoformat(),
    }
    try:
        values = [
            (
                r["source_key"],
                r["source_label"],
                r["source_url"],
                r["source_layer"],
                r["source_id"],
                r["reference_date"],
                r["zone_name"],
                r["land_value_eur_m2"],
                Jsonb(r["source_properties"]),
                r["geometry"].wkb,
                r["area_m2"],
                r["content_hash"],
            )
            for r in records
        ]
        with connection() as conn:
            with conn.cursor() as cursor:
                cursor.executemany(UPSERT, values)
                changed = cursor.rowcount
        report.update(
            status="committed",
            inserted_or_updated=changed,
            unchanged=len(records) - changed,
        )
        return report
    except Exception as error:
        report["error_type"] = type(error).__name__
        raise
    finally:
        save_report(report, report_path)


def overview():
    with connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("""SELECT source_label,source_url,source_layer,
            count(*) AS polygons,count(DISTINCT source_id) AS unique_source_ids,
            min(reference_date) AS first_date,max(reference_date) AS last_date,
            count(*) FILTER(WHERE NOT ST_IsValid(geom)) AS invalid,
            count(*) FILTER(WHERE ST_SRID(geom)<>25832) AS wrong_srid,
            count(*) FILTER(WHERE ST_IsEmpty(geom)) AS empty
            FROM iris_staging.boris_zones GROUP BY 1,2,3 ORDER BY 1""")
            rows = [
                dict(zip([c.name for c in cursor.description], row))
                for row in cursor.fetchall()
            ]
            cursor.execute("""SELECT current_user,version(),PostGIS_Full_Version(),
            has_schema_privilege(current_user,'public','CREATE'),
            has_schema_privilege(current_user,'iris_staging','CREATE')""")
            user, version, postgis, public_create, staging_create = cursor.fetchone()
        return {
            "user": user,
            "postgres": version,
            "postgis": postgis,
            "can_create_public": public_create,
            "can_create_staging": staging_create,
            "sources": rows,
        }
