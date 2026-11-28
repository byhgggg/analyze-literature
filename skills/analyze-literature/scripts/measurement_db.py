"""Build a new SQLite index of explicitly transcribed measurements in paper packages."""
import argparse
from collections import Counter
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import sys

import collection_record
import paper_package
from publication_stage import staging_directory
from paper_record import require


SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;
CREATE TABLE papers (
    paper_id INTEGER PRIMARY KEY, paper_key TEXT NOT NULL, version TEXT NOT NULL,
    title TEXT NOT NULL, source TEXT NOT NULL, access TEXT NOT NULL, coverage TEXT NOT NULL,
    package_path TEXT NOT NULL, manifest_sha256 TEXT NOT NULL, UNIQUE (paper_key, version)
);
CREATE TABLE evidence (
    paper_id INTEGER NOT NULL REFERENCES papers, evidence_id TEXT NOT NULL,
    kind TEXT NOT NULL, locator TEXT NOT NULL, note TEXT NOT NULL,
    PRIMARY KEY (paper_id, evidence_id)
);
CREATE TABLE measurements (
    paper_id INTEGER NOT NULL REFERENCES papers, measurement_id TEXT NOT NULL,
    subject TEXT NOT NULL, observable TEXT NOT NULL, kind TEXT NOT NULL,
    value REAL NOT NULL, unit TEXT NOT NULL, PRIMARY KEY (paper_id, measurement_id)
);
CREATE TABLE uncertainties (
    paper_id INTEGER NOT NULL, measurement_id TEXT NOT NULL, position INTEGER NOT NULL,
    label TEXT NOT NULL, minus REAL NOT NULL CHECK (minus >= 0), plus REAL NOT NULL CHECK (plus >= 0),
    PRIMARY KEY (paper_id, measurement_id, position),
    FOREIGN KEY (paper_id, measurement_id) REFERENCES measurements (paper_id, measurement_id)
);
CREATE TABLE measurement_evidence (
    paper_id INTEGER NOT NULL, measurement_id TEXT NOT NULL, evidence_id TEXT NOT NULL,
    PRIMARY KEY (paper_id, measurement_id, evidence_id),
    FOREIGN KEY (paper_id, measurement_id) REFERENCES measurements (paper_id, measurement_id),
    FOREIGN KEY (paper_id, evidence_id) REFERENCES evidence (paper_id, evidence_id)
);
CREATE INDEX by_observable ON measurements (observable, subject);
"""


def manifests(entry):
    if entry.name == "package.json":
        yield entry.resolve()
        return
    require(entry.name == "collection.json", f"Expected package.json or collection.json: {entry}")
    entry = paper_package.member(entry.parent, entry.name)
    data = collection_record.read_json(entry)
    sources = collection_record.validate(data, entry.parent, packages_only=True)
    if collection_record.resource_marker(entry.parent):
        collection_record.verify_package(data, sources, entry)
    yield from (source.record for source in sources.values())


def insert_paper(db, manifest, location):
    record, measurements = paper_package.load_research(manifest)
    paper = record["paper"]
    digest = paper_package.fingerprint(manifest)["sha256"]
    previous = db.execute("SELECT manifest_sha256 FROM papers WHERE paper_key=? AND version=?",
                          (paper["key"], paper["version"])).fetchone()
    if previous is not None:
        require(previous[0] == digest, f"Conflicting packages for {paper['key']} {paper['version']}")
        return
    try:
        reference = Path(os.path.relpath(manifest, location)).as_posix()
    except ValueError:  # Windows drives can be different.
        reference = manifest.as_uri()
    paper_id = db.execute("""INSERT INTO papers (paper_key,version,title,source,access,coverage,package_path,manifest_sha256)
                             VALUES (?,?,?,?,?,?,?,?)""",
                          (paper["key"], paper["version"], paper["title"], paper["source"], paper["access"],
                           paper["coverage"], reference, digest)).lastrowid
    db.executemany("INSERT INTO evidence VALUES (?,?,?,?,?)",
                   ((paper_id, e["id"], e["kind"], e["at"], e["note"]) for e in record["evidence"]))
    for m in measurements:
        key = (paper_id, m["id"])
        db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?)",
                   (*key, m["subject"], m["observable"], m["kind"], float(m["value"]), m["unit"]))
        db.executemany("INSERT INTO uncertainties VALUES (?,?,?,?,?,?)",
                       ((*key, pos, u["label"], float(u["minus"]), float(u["plus"]))
                        for pos, u in enumerate(m["uncertainties"], 1)))
        db.executemany("INSERT INTO measurement_evidence VALUES (?,?,?)",
                       ((*key, eid) for eid in m["evidence"]))


def build(destination, entries):
    require(not destination.exists() and not destination.is_symlink(), f"Destination already exists: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    paths = dict.fromkeys(path for entry in entries for path in manifests(entry))
    with staging_directory(destination.parent, ".measurement-") as stage:
        staged = stage / "index.sqlite"
        with closing(sqlite3.connect(staged)) as db:
            db.executescript(SCHEMA)
            with db:
                for path in paths:
                    insert_paper(db, path, destination.parent.resolve())
            count = db.execute("SELECT COUNT(*) FROM measurements").fetchone()[0]
            papers = db.execute("SELECT COUNT(*) FROM papers").fetchone()[0]
        if os.name == "nt":
            staged.rename(destination)
        else:
            os.link(staged, destination)
    return papers, count


def verify_collection_database(database, manifests):
    """Reconstruct the collection at this database location and compare public tables by edition."""
    require(database.is_file(), f"Missing collection database: {database}")
    uri = database.resolve().as_uri() + "?mode=ro"
    try:
        with closing(sqlite3.connect(":memory:")) as expected, closing(sqlite3.connect(uri, uri=True)) as actual:
            expected.executescript(SCHEMA)
            for path in manifests:
                insert_paper(expected, path, database.parent.resolve())
            require(actual.execute("PRAGMA integrity_check").fetchall() == [("ok",)], "SQLite integrity check failed")
            require(not actual.execute("PRAGMA foreign_key_check").fetchall(), "SQLite foreign key check failed")
            for table in ("papers", "evidence", "measurements", "uncertainties", "measurement_evidence"):
                columns = [c[1] for c in expected.execute(f"PRAGMA table_info({table})") if c[1] != "paper_id"]
                rest = ", ".join(f"t.{column}" for column in columns)
                query = (f"SELECT p.paper_key, p.version, {rest} FROM {table} AS t "
                         "LEFT JOIN papers AS p ON p.paper_id = t.paper_id")
                require(Counter(expected.execute(query)) == Counter(actual.execute(query)),
                        f"Delivered SQLite table differs from collection packages: {table}")
    except sqlite3.Error as error:
        raise ValueError(f"Invalid collection database {database}: {error}") from error


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="new SQLite file")
    parser.add_argument("sources", nargs="+", type=Path, help="one or more package.json / collection.json paths")
    args = parser.parse_args()
    try:
        papers, count = build(args.destination, args.sources)
    except (OSError, ValueError, OverflowError, sqlite3.Error) as error:
        print(f"Cannot build measurement index: {error}", file=sys.stderr)
        return 1
    print(f"Indexed {count} measurements across {papers} paper versions.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
