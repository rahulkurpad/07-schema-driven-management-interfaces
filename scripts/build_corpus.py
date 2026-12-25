"""Build the controlled schema-evolution corpus: 120 chains (6 base models x 20 seeds x 8 steps) and the single-operator matrix."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.evolve import OPS, apply_op, build_chain  # noqa: E402
from schemaui.models import DOMAINS  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--length", type=int, default=8)
    ap.add_argument("--single-seeds", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "data/synthetic"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    chains, singles = [], []
    for name, factory in DOMAINS.items():
        base = factory()
        for seed in range(a.seeds):
            vers = build_chain(base, seed, a.length)
            chains.append({"domain": name, "seed": seed, "versions": [
                {"index": v["index"], "op": v["op"], "family": v["family"], "doc": v["model"].doc, "entry": v["model"].entry} for v in vers]})
        for op, (_, fam) in OPS.items():
            seen = set()
            for s in range(a.single_seeds):
                new = apply_op(base, op, f"{name}:single:{s}")
                if new is None:
                    continue
                key = new.digest_json()
                if key in seen:
                    continue
                seen.add(key)
                singles.append({"domain": name, "op": op, "family": fam, "seed": s,
                                "old": {"doc": base.doc, "entry": base.entry}, "new": {"doc": new.doc, "entry": new.entry}})
    corpus = {"chains": chains, "single_ops": singles}
    text = json.dumps(corpus, sort_keys=True, separators=(",", ":"))
    (out / "corpus.json").write_text(text)
    manifest = {
        "sha256": hashlib.sha256(text.encode()).hexdigest(),
        "chains": len(chains),
        "chain_versions": sum(len(c["versions"]) for c in chains),
        "single_op_pairs": len(singles),
        "operators": {op: fam for op, (_, fam) in OPS.items()},
        "base_models": list(DOMAINS),
        "seeds": a.seeds, "chain_length": a.length, "single_seeds": a.single_seeds,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: v for k, v in manifest.items() if k != "operators"}))


if __name__ == "__main__":
    main()
