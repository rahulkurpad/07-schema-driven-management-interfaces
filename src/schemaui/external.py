"""Pinned external references of the SchemaStore versions: a registry for the validators and a bundler for the browser.

SchemaStore schemas reference other SchemaStore schemas by URL. scripts/fetch_external.py pinned, for every referring
version, the referenced files at that version's own repository commit (data/public/external/). This module never
fetches anything: it reads the pinned files, checks every hash, and offers two views of the same content.

* registry(key): a referencing.Registry holding every pinned document of the version under its URL (and its $id), for
  jsonschema. Each document keeps its own dialect.
* bundle(doc, key): one self-contained document for generators that resolve only local pointers (react-jsonschema-form
  and JSON Editor without network access). Each external document is copied under the root's definitions container
  (definitions up to draft-07, $defs from 2019-09) as "__ext<N>"; its $schema and $id are dropped and every reference in
  the copy is rewritten to a local pointer. A reference to a file that did not exist at the commit stays as it was, so
  it fails in the generator exactly as it does upstream.

The bundle is an adapter of the harness, not of the generator: a generator that cannot use the pinned content because
of its own reference model is a generator limitation, a mount that failed only because the harness gave it no content
was a harness limitation. bundle_fidelity in scripts/validator_profiles.py checks that the reference validator gives
the same verdict on the bundle as on the registry.
"""

from __future__ import annotations

import copy
import gzip
import hashlib
import json
from functools import lru_cache
from pathlib import Path
from urllib.parse import urldefrag, urljoin, urlsplit

import referencing
import referencing.jsonschema

ROOT = Path(__file__).resolve().parent.parent.parent
OUT = ROOT / "data" / "public" / "external"
HOSTS = {"json.schemastore.org", "www.schemastore.org", "schemastore.org"}


def schemastore_path(url: str) -> str | None:
    """Repository path of a SchemaStore site URL (src/schemas/json/<name>.json), or None for any other URL."""
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or u.netloc not in HOSTS:
        return None
    name = u.path.rsplit("/", 1)[-1]
    if not name.endswith(".json") or not name[:-5] or "/" in name:
        return None
    return f"src/schemas/json/{name}"


def _id_of(doc) -> str | None:
    if not isinstance(doc, dict):
        return None
    for k in ("$id", "id"):
        v = doc.get(k)
        if isinstance(v, str) and urlsplit(v).scheme in ("http", "https"):
            return urldefrag(v)[0]
    return None


def base_uri(doc, name: str | None, url: str | None = None) -> str:
    """Base URI of a document: its absolute $id (or draft-04 id), else the URL it was fetched from, else its site URL."""
    return _id_of(doc) or url or f"https://json.schemastore.org/{name}.json"


def external_refs(doc, base: str) -> set[str]:
    """Absolute URLs (without fragment) of every $ref in doc that leaves the document."""
    out: set[str] = set()
    own = {urldefrag(base)[0]}

    def walk(x, b):
        if isinstance(x, dict):
            sub = _id_of(x)
            if sub and x is not doc:
                b = sub
                own.add(sub)
            r = x.get("$ref")
            if isinstance(r, str) and not r.startswith("#"):
                out.add(urldefrag(urljoin(b, r))[0])
            for v in x.values():
                walk(v, b)
        elif isinstance(x, list):
            for v in x:
                walk(v, b)

    walk(doc, base)
    return out - own


@lru_cache(maxsize=1)
def _store() -> tuple[dict[str, dict], dict[str, dict]]:
    if not (OUT / "index.json").exists():
        return {}, {}
    manifest = json.loads((OUT / "manifest.json").read_text())
    for name, key in (("index.json", "index_sha256"), ("blobs.jsonl.gz", "blobs_sha256")):
        if hashlib.sha256((OUT / name).read_bytes()).hexdigest() != manifest[key]:
            raise ValueError(f"data/public/external/{name} differs from its manifest")
    index = json.loads((OUT / "index.json").read_text())
    blobs: dict[str, dict] = {}
    with gzip.open(OUT / "blobs.jsonl.gz", "rt") as f:
        for line in f:
            row = json.loads(line)
            if hashlib.sha256(row["text"].encode("utf-8")).hexdigest() != row["sha256"]:
                raise ValueError(f"external blob hash mismatch {row['sha256']}")
            blobs[row["sha256"]] = json.loads(row["text"])
    return index, blobs


def key_of(name: str, commit: str) -> str:
    return f"{name}@{commit}"


def documents(key: str | None) -> dict[str, dict | None]:
    """Pinned documents of one version: absolute URL -> parsed document, or None for a file absent at that commit."""
    if key is None:
        return {}
    index, blobs = _store()
    return {url: (copy.deepcopy(blobs[h]) if h else None) for url, h in index.get(key, {}).items()}


def missing(key: str | None) -> list[str]:
    return sorted(u for u, d in documents(key).items() if d is None)


@lru_cache(maxsize=512)
def registry(key: str | None) -> referencing.Registry:
    """Registry of the pinned documents of one version (empty for a version without external references)."""
    reg = referencing.Registry()
    for url, doc in documents(key).items():
        if doc is None:
            continue
        res = referencing.Resource.from_contents(doc, default_specification=referencing.jsonschema.DRAFT7)
        reg = reg.with_resource(url, res)
        sid = _id_of(doc)
        if sid and sid != url:
            reg = reg.with_resource(sid, res)
    return reg.crawl()


def _container(root: dict) -> str:
    s = str(root.get("$schema", ""))
    return "$defs" if ("2019-09" in s or "2020-12" in s) else "definitions"


def _nested_id(x, base: str) -> str | None:
    """Absolute identifier a subschema declares: any $id resolved against base, or an absolute draft-04 id."""
    if not isinstance(x, dict):
        return None
    v = x.get("$id")
    if isinstance(v, str) and v and not v.startswith("#"):
        return urldefrag(urljoin(base, v))[0]
    return _id_of(x)


def _esc(token) -> str:
    return str(token).replace("~", "~0").replace("/", "~1")


def bundle(doc: dict, key: str | None, name: str) -> dict:
    """Self-contained copy of doc with the pinned external documents inlined and every reference made local.

    Every resource (the root, each external document and each subschema with its own absolute $id) is mapped to its
    JSON pointer in the bundle; every $ref that resolves into one of them is rewritten to that pointer, and the nested
    identifiers are then removed so that a generator resolving pointers from the root finds the same subschema."""
    docs = {u: d for u, d in documents(key).items() if d is not None}
    if not docs:
        return doc
    out = copy.deepcopy(doc)
    cont = _container(out)
    slot = {u: f"__ext{i}" for i, u in enumerate(sorted(docs))}
    trees = [(out, "", base_uri(doc, name))]
    for u in sorted(docs):
        trees.append((copy.deepcopy(docs[u]), f"/{cont}/{slot[u]}", base_uri(docs[u], None, u)))
    ids: dict[str, str] = {}
    for u in sorted(docs):
        ids.setdefault(u, f"/{cont}/{slot[u]}")
    for tree, prefix, base in trees:
        ids.setdefault(urldefrag(base)[0], prefix)

    def collect(x, ptr, b, top):
        if isinstance(x, dict):
            sub = _nested_id(x, b)
            if sub and not top:
                ids.setdefault(sub, ptr)
                b = sub
            for k, v in x.items():
                collect(v, f"{ptr}/{_esc(k)}", b, False)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                collect(v, f"{ptr}/{i}", b, False)

    for tree, prefix, base in trees:
        collect(tree, prefix, base, True)

    def rewrite(x, b, top):
        if isinstance(x, dict):
            sub = _nested_id(x, b)
            if sub and not top:
                b = sub
            r = x.get("$ref")
            if isinstance(r, str):
                target, frag = urldefrag(urljoin(b, r))
                if target in ids and (frag == "" or frag.startswith("/")):
                    x["$ref"] = "#" + ids[target] + frag
            for v in x.values():
                rewrite(v, b, False)
        elif isinstance(x, list):
            for v in x:
                rewrite(v, b, False)

    def strip(x, top):
        if isinstance(x, dict):
            if not top and _nested_id(x, "https://x.invalid/"):
                for k in ("$id", "id"):
                    if isinstance(x.get(k), str) and not x[k].startswith("#"):
                        x.pop(k)
            for v in x.values():
                strip(v, False)
        elif isinstance(x, list):
            for v in x:
                strip(v, False)

    for tree, _, base in trees:
        rewrite(tree, base, True)
    for tree, _, _ in trees:
        strip(tree, True)
    defs = out.setdefault(cont, {})
    for (tree, prefix, _), u in zip(trees[1:], sorted(docs)):
        if isinstance(tree, dict):
            for k in ("$schema", "$id", "id"):
                if isinstance(tree.get(k), str):
                    tree.pop(k)
        defs[slot[u]] = tree
    return out
