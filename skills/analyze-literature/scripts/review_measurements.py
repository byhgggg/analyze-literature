"""Print measurements that merit source review from an existing SQLite index."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys


def review(database, include_all=False):
    """Yield one record per measurement without multiplying errors by evidence."""
    if not database.is_file():
        raise FileNotFoundError(f"Measurement database does not exist: {database}")
    uri = database.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        counts = {(paper_id, evidence_id): count for paper_id, evidence_id, count in db.execute("""
            SELECT paper_id, evidence_id, COUNT(*) FROM measurement_evidence
            GROUP BY paper_id, evidence_id
        """)}
        measurements = db.execute("""
            SELECT p.paper_id, p.paper_key, p.version, p.package_path,
                   m.measurement_id, m.subject, m.observable, m.kind, m.value, m.unit
            FROM measurements AS m JOIN papers AS p ON p.paper_id = m.paper_id
            ORDER BY p.paper_key, p.version, m.measurement_id
        """)
        for row in measurements:
            key = (row["paper_id"], row["measurement_id"])
            evidence = [dict(item) | {"same_evidence_count": counts[(row["paper_id"], item["evidence_id"])]}
                        for item in db.execute("""
                            SELECT e.evidence_id, e.locator, e.note
                            FROM measurement_evidence AS me
                            JOIN evidence AS e ON e.paper_id = me.paper_id
                                              AND e.evidence_id = me.evidence_id
                            WHERE me.paper_id = ? AND me.measurement_id = ?
                            ORDER BY e.evidence_id
                        """, key)]
            if not include_all and row["kind"] not in ("derived", "extracted") and not any(
                    item["same_evidence_count"] > 1 for item in evidence):
                continue
            uncertainties = [dict(error) for error in db.execute("""
                SELECT label, minus, plus FROM uncertainties
                WHERE paper_id = ? AND measurement_id = ? ORDER BY position
            """, key)]
            yield {field: row[field] for field in ("paper_key", "version", "package_path",
                                                   "measurement_id", "subject", "observable",
                                                   "kind", "value", "unit")} | {
                "uncertainties": uncertainties, "evidence": evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="existing measurements.sqlite file")
    parser.add_argument("--all", action="store_true", help="include every measurement")
    args = parser.parse_args()
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        for record in review(args.database, args.all):
            print(json.dumps(record, ensure_ascii=False))
    except (OSError, sqlite3.Error) as error:
        print(f"Cannot review measurements: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
