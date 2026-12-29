import argparse
import json
from pathlib import Path
from .config import Source
from .pipeline import extract, save_report
from .export import geopackage_bytes, csv_bytes
from .database import write_records, overview


def main():
    parser = argparse.ArgumentParser(
        description="TASK-CRE-05 reproducible WFS ingestion"
    )
    parser.add_argument("command", choices=["extract", "validate-db"])
    parser.add_argument("--config", default="source.example.json")
    parser.add_argument(
        "--limit", type=int, default=100, help="0 = all matching features"
    )
    parser.add_argument("--page-size", type=int, default=100)
    parser.add_argument("--write-db", action="store_true")
    args = parser.parse_args()
    if args.command == "validate-db":
        report = overview()
        save_report(report, "reports/database_validation.json")
        print(json.dumps(report, indent=2))
        if any(
            s["invalid"] or s["wrong_srid"] or s["empty"] for s in report["sources"]
        ):
            raise SystemExit("Database validation failed")
        return
    source = Source(**json.loads(Path(args.config).read_text(encoding="utf-8")))
    result = extract(
        source,
        args.limit,
        args.page_size,
        lambda r: print(f"Fetched {r['fetched']}; accepted {r['accepted']}"),
    )
    if result.records:
        Path("reports/zones_EPSG25832.gpkg").write_bytes(
            geopackage_bytes(result.records)
        )
        Path("reports/zones.csv").write_bytes(csv_bytes(result.records))
    if result.report["rejected"]:
        raise SystemExit(
            "Rejected features; inspect reports/extraction.json before loading"
        )
    if args.write_db:
        print(write_records(result.records))
    print(json.dumps(result.report, indent=2))


if __name__ == "__main__":
    main()
