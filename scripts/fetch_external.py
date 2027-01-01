"""Pin the external schemas that the SchemaStore versions reference, at the commit of each referring version.

A SchemaStore schema may reference another SchemaStore schema by URL (https://json.schemastore.org/<name>.json, or a
relative reference that resolves to one). The site serves the repository's src/schemas/json/ directory, so the content
a version referred to when it was committed is src/schemas/json/<name>.json at the same commit. For every distinct
commit of the 18 pinned files, this script takes the transitive closure of its external references at that version's
commit, downloads each referenced file once from raw.githubusercontent.com at that commit, and writes

* data/public/external/blobs.jsonl.gz: one row per distinct content (sha256, text), the exact file bytes;
* data/public/external/index.json: for each "<schema>@<commit>" with at least one external reference, a map from the
  absolute referenced document URL to the sha256 of its content, or null when the file does not exist at that commit
  (a broken upstream reference, kept as such).

Nothing is fetched at run time: schemaui.external reads only these files and checks every hash. A URL outside the
SchemaStore site is recorded as null and never fetched. data/public/external/manifest.json holds the SHA-256 of both
files. Usage: fetch_external.py [--manifest-only] (needs network unless --manifest-only; run once, committed).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.corpus import history_rows  # noqa: E402
from schemaui.external import OUT, base_uri, external_refs, schemastore_path  # noqa: E402

RAW = "https://raw.githubusercontent.com/schemastore/schemastore/{commit}/{path}"


def get(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"User-Agent": "schemaui-study-fetch/2.0"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            time.sleep(2 * (attempt + 1))
        except OSError:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"could not fetch {url}")


def write_manifest() -> None:
    index = json.loads((OUT / "index.json").read_text())
    manifest = {
        "blobs_sha256": hashlib.sha256((OUT / "blobs.jsonl.gz").read_bytes()).hexdigest(),
        "index_sha256": hashlib.sha256((OUT / "index.json").read_bytes()).hexdigest(),
        "versions": len(index), "documents": len({h for v in index.values() for h in v.values() if h}),
        "missing": sorted({u for v in index.values() for u, h in v.items() if h is None}),
        "source": "raw.githubusercontent.com/schemastore/schemastore/<referring commit>/src/schemas/json/<name>.json",
        "license": "Apache-2.0, data/public/licenses/schemastore-LICENSE",
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


def main() -> int:
    if "--manifest-only" in sys.argv:
        write_manifest()
        return 0
    prov = json.loads((ROOT / "data/public/provenance.json").read_text())
    blobs: dict[str, str] = {}
    cache: dict[tuple[str, str], str | None] = {}
    index: dict[str, dict[str, str | None]] = {}
    for entry in sorted(prov["schemastore"], key=lambda e: e["file"]):
        name = entry["file"][:-5]
        for r in history_rows(ROOT, entry):
            doc = json.loads(r["text"])
            todo = sorted(external_refs(doc, base_uri(doc, name)))
            if not todo:
                continue
            seen: dict[str, str | None] = {}
            while todo:
                url = todo.pop()
                if url in seen:
                    continue
                path = schemastore_path(url)
                if path is None:
                    seen[url] = None
                    continue
                key = (r["commit"], path)
                if key not in cache:
                    body = get(RAW.format(commit=r["commit"], path=path))
                    if body is None:
                        cache[key] = None
                    else:
                        json.loads(body)
                        h = hashlib.sha256(body).hexdigest()
                        blobs[h] = body.decode("utf-8")
                        cache[key] = h
                    time.sleep(0.05)
                seen[url] = cache[key]
                if cache[key] is not None:
                    sub = json.loads(blobs[cache[key]])
                    todo.extend(sorted(external_refs(sub, base_uri(sub, None, url)) - set(seen)))
            index[f"{name}@{r['commit']}"] = dict(sorted(seen.items()))
            print(name, r["commit"][:8], len(seen), sum(v is None for v in seen.values()), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(OUT / "blobs.jsonl.gz", "wb", mtime=0) as f:
        for h in sorted(blobs):
            f.write((json.dumps({"sha256": h, "text": blobs[h]}, sort_keys=True) + "\n").encode())
    (OUT / "index.json").write_text(json.dumps(index, indent=1, sort_keys=True) + "\n")
    write_manifest()
    print(f"{len(index)} versions with external references, {len(blobs)} distinct documents, {len(cache)} fetches")
    return 0


if __name__ == "__main__":
    sys.exit(main())
