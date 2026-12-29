"""Run explicitly against the local Compose database. Uses the restricted app role."""

import json
from src.database import write_records, overview, connection
from src.pipeline import save_report
from tests.test_pipeline import records


def main():
    rows = records()
    # Distinct source namespace keeps the captured development fixture identifiable.
    for row in rows:
        row["source_key"] = "smoke-test-fixture"
        row["source_label"] = "Brandenburg fixture — database smoke test"
    first = write_records(rows, "reports/smoke_first_write.json")
    second = write_records(rows, "reports/smoke_second_write.json")
    assert second["inserted_or_updated"] == 0
    assert second["unchanged"] == len(rows)
    with connection() as conn:
        count, invalid, wrong = conn.execute(
            """SELECT count(*),
        count(*) FILTER(WHERE NOT ST_IsValid(geom)),
        count(*) FILTER(WHERE ST_SRID(geom)<>25832)
        FROM iris_staging.boris_zones WHERE source_key='smoke-test-fixture'"""
        ).fetchone()
        assert count == len(rows) and invalid == 0 and wrong == 0
    # Prove a changed existing record is updated, then restore the captured fixture.
    import hashlib

    changed = {
        **rows[0],
        "land_value_eur_m2": "999.25",
        "content_hash": hashlib.sha256(b"database-smoke-changed-record").hexdigest(),
    }
    update = write_records([changed], "reports/smoke_update.json")
    assert update["inserted_or_updated"] == 1
    with connection() as conn:
        value = conn.execute(
            """SELECT land_value_eur_m2 FROM iris_staging.boris_zones
        WHERE source_key=%s AND source_id=%s AND reference_date=%s""",
            (changed["source_key"], changed["source_id"], changed["reference_date"]),
        ).fetchone()[0]
        assert str(value) == "999.25"
    write_records(rows, "reports/smoke_restore.json")
    # Verify an attempted out-of-schema CREATE is denied; the statement cannot succeed with this role.
    denied = False
    try:
        with connection() as conn:
            conn.execute("CREATE TABLE public.iris_permission_probe (id integer)")
            raise AssertionError(
                "App role unexpectedly has CREATE in public"
            )  # transaction rolls back
    except __import__("psycopg").errors.InsufficientPrivilege:
        denied = True
    assert denied
    result = {
        "status": "passed",
        "first_write": first,
        "repeat_write": second,
        "stored_fixture_rows": count,
        "invalid": invalid,
        "wrong_srid": wrong,
        "public_write_denied": denied,
        "changed_record_update": update,
        "database": overview(),
    }
    save_report(result, "reports/database_smoke.json")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
