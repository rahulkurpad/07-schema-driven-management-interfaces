"""Load experiment units from the committed corpus and the pinned public snapshots."""

from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path

import yaml

from .experiment import Unit
from .refs import Model

ROOT = Path(__file__).resolve().parent.parent.parent


def load_units(root: Path = ROOT, chains: bool = True, singles: bool = True, public: bool = True) -> list[Unit]:
    units: list[Unit] = []
    if chains or singles:
        corpus = json.loads((root / "data/synthetic/corpus.json").read_text())
        if chains:
            for c in corpus["chains"]:
                name = f"{c['domain']}#{c['seed']}"
                vers = [Model(c["domain"], v["doc"], v["entry"]) for v in c["versions"]]
                units.append(Unit("chain", name, vers, [v["op"] for v in c["versions"]], [v["family"] for v in c["versions"]]))
        if singles:
            for s in corpus["single_ops"]:
                name = f"{s['domain']}:{s['op']}:{s['seed']}"
                old = Model(s["domain"], s["old"]["doc"], s["old"]["entry"])
                new = Model(s["domain"], s["new"]["doc"], s["new"]["entry"])
                units.append(Unit("single", name, [old, new], [None, s["op"]], [None, s["family"]], markup=False))
    if public:
        units += public_units(root)
    return units


SNAPSHOT_DATES = ["2021-01-01", "2021-07-01", "2022-01-01", "2022-07-01", "2023-01-01", "2023-07-01", "2024-01-01", "2024-07-01",
                  "2025-01-01", "2025-07-01", "2025-12-01"]


def history_rows(root: Path, entry: dict) -> list[dict]:
    """All pinned commits of one SchemaStore file, oldest first. Each row has commit, date, sha256 and the file text."""
    path = root / entry["bundle"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != entry["bundle_sha256"]:
        raise ValueError(f"hash mismatch for {entry['bundle']}")
    with gzip.open(path, "rt") as f:
        rows = [json.loads(line) for line in f]
    for r in rows:
        if hashlib.sha256(r["text"].encode("utf-8")).hexdigest() != r["sha256"]:
            raise ValueError(f"hash mismatch for {entry['file']}@{r['commit']}")
    return rows


def public_units(root: Path = ROOT) -> list[Unit]:
    """One unit per SchemaStore file: the last pinned commit on or before each snapshot date, identical content merged."""
    prov = json.loads((root / "data/public/provenance.json").read_text())
    units: list[Unit] = []
    for entry in sorted(prov["schemastore"], key=lambda e: e["file"]):
        rows = history_rows(root, entry)
        versions: list[Model] = []
        last = None
        for d in SNAPSHOT_DATES:
            eligible = [r for r in rows if r["date"] <= d]
            if not eligible or eligible[-1]["sha256"] == last:
                continue
            last = eligible[-1]["sha256"]
            name = entry["file"][:-5]
            versions.append(Model(name, json.loads(eligible[-1]["text"]), "#", f"{name}@{eligible[-1]['commit']}"))
        units.append(Unit("public", entry["file"][:-5], versions, [None] * len(versions), [None] * len(versions)))
    pet = prov["petstore"]
    body = (root / pet["path"]).read_bytes()
    if hashlib.sha256(body).hexdigest() != pet["sha256"]:
        raise ValueError("hash mismatch for petstore")
    doc = yaml.safe_load(body)
    for name in sorted(doc["components"]["schemas"]):
        units.append(Unit("openapi", f"petstore:{name}", [Model(name, doc, f"#/components/schemas/{name}")], [None], [None]))
    return units
