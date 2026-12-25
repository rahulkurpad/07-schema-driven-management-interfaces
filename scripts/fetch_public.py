"""Pin public schemas: SchemaStore commit histories and one Swagger Petstore OpenAPI document.

Sources, both Apache-2.0:
  SchemaStore/schemastore  src/schemas/json/<file>, every commit that touched the file from 2021-01-01 to 2025-12-01
  swagger-api/swagger-petstore  src/main/resources/openapi.yaml at a pinned commit

Two steps.
  plan:   python scripts/fetch_public.py plan --clone PATH
          Reads the commit list of each file from a local (blobless) clone of SchemaStore and writes
          data/public/history_plan.json. Run once by the author; the plan is committed.
  fetch:  python scripts/fetch_public.py
          Downloads the raw file at each planned commit, checks it is JSON, and writes one gzip JSON-lines bundle per
          schema to data/public/history/<schema>.jsonl.gz (fields: commit, date, sha256, text, the exact file bytes
          decoded as UTF-8) plus data/public/provenance.json. Bundles that already exist and match the plan are kept.
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "public"
PLAN = OUT / "history_plan.json"
SINCE, UNTIL = "2021-01-01", "2025-12-01"
FILES = [
    "github-workflow", "package", "tsconfig", "dependabot-2.0", "prettierrc", "cloudbuild", "pyproject", "compilerconfig",
    "lerna", "github-action", "pre-commit-config", "helmfile", "eslintrc", "stylelintrc", "cargo", "appveyor", "travis", "codecov",
]
PETSTORE_COMMIT = "5cb909fc7780bc708151bce0014939acba8b212a"


def get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "schemaui-study-fetch/2.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except OSError:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"could not fetch {url}")


def git(clone: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(clone), *args], check=True, capture_output=True, text=True).stdout


def build_plan(clone: Path) -> None:
    plan: dict = {"since": SINCE, "until": UNTIL, "head": git(clone, "rev-parse", "HEAD").strip(), "files": {}}
    for name in FILES:
        path = f"src/schemas/json/{name}.json"
        commits = []
        for line in git(clone, "log", f"--since={SINCE}", f"--until={UNTIL}", "--format=%H %cs", "--", path).splitlines():
            sha, date = line.split()
            commits.append({"commit": sha, "date": date})
        before = git(clone, "log", f"--until={SINCE}", "-1", "--format=%H %cs", "--", path).split()
        if before:
            commits.append({"commit": before[0], "date": before[1]})
        commits.sort(key=lambda c: (c["date"], c["commit"]))
        # git log is newest first, so ties on a date keep a stable order only after resolving by parent order
        order = git(clone, "rev-list", "--reverse", "--topo-order", plan["head"], "--", path).split()
        pos = {c: i for i, c in enumerate(order)}
        commits.sort(key=lambda c: pos.get(c["commit"], -1))
        plan["files"][name] = commits
    PLAN.write_text(json.dumps(plan, indent=1, sort_keys=True) + "\n")
    print({k: len(v) for k, v in plan["files"].items()})


def fetch_bundle(name: str, commits: list[dict]) -> Path:
    dest = OUT / "history" / f"{name}.jsonl.gz"
    if dest.exists():
        with gzip.open(dest, "rt") as f:
            have = [json.loads(line)["commit"] for line in f]
        if have == [c["commit"] for c in commits]:
            return dest
    rows = []
    for c in commits:
        body = get(f"https://raw.githubusercontent.com/schemastore/schemastore/{c['commit']}/src/schemas/json/{name}.json")
        json.loads(body)
        rows.append({"commit": c["commit"], "date": c["date"], "sha256": hashlib.sha256(body).hexdigest(), "text": body.decode("utf-8")})
        time.sleep(0.1)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(dest, "wb", mtime=0) as raw:
        for r in rows:
            raw.write((json.dumps(r, sort_keys=True) + "\n").encode())
    return dest


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("step", nargs="?", default="fetch", choices=["plan", "fetch"])
    ap.add_argument("--clone", type=Path)
    a = ap.parse_args()
    if a.step == "plan":
        build_plan(a.clone)
        return
    plan = json.loads(PLAN.read_text())
    (OUT / "licenses").mkdir(parents=True, exist_ok=True)
    prov: dict = {"schemastore": [], "petstore": {}, "plan": {"since": plan["since"], "until": plan["until"], "head": plan["head"]}}
    for name, commits in plan["files"].items():
        dest = fetch_bundle(name, commits)
        prov["schemastore"].append({"file": f"{name}.json", "commits": len(commits), "bundle": str(dest.relative_to(ROOT)),
                                    "bundle_sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
                                    "first_commit": commits[0]["commit"], "last_commit": commits[-1]["commit"]})
    body_path = OUT / "petstore-openapi.yaml"
    if not body_path.exists():
        body_path.write_bytes(get(f"https://raw.githubusercontent.com/swagger-api/swagger-petstore/{PETSTORE_COMMIT}/src/main/resources/openapi.yaml"))
    body = body_path.read_bytes()
    prov["petstore"] = {"commit": PETSTORE_COMMIT, "path": str(body_path.relative_to(ROOT)), "sha256": hashlib.sha256(body).hexdigest(),
                        "url": f"https://github.com/swagger-api/swagger-petstore/blob/{PETSTORE_COMMIT}/src/main/resources/openapi.yaml"}
    for lname, url in {
        "schemastore-LICENSE": "https://raw.githubusercontent.com/schemastore/schemastore/HEAD/LICENSE",
        "swagger-petstore-LICENSE": f"https://raw.githubusercontent.com/swagger-api/swagger-petstore/{PETSTORE_COMMIT}/LICENSE",
    }.items():
        d = OUT / "licenses" / lname
        if not d.exists():
            d.write_bytes(get(url))
    (OUT / "provenance.json").write_text(json.dumps(prov, indent=1, sort_keys=True) + "\n")
    print(f"{len(prov['schemastore'])} schema histories, petstore {PETSTORE_COMMIT[:8]}")


if __name__ == "__main__":
    main()
