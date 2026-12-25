"""Tally unsupported keywords in the last snapshot of each public schema. Writes results/public_unsupported_keywords.json."""

from __future__ import annotations

import collections
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.corpus import load_units  # noqa: E402
from schemaui.schema_util import UNSUPPORTED  # noqa: E402
from schemaui.uimodel import compile_ui  # noqa: E402


def main() -> None:
    tot: collections.Counter = collections.Counter()
    for u in load_units(chains=False, singles=False):
        if u.study == "public":
            _, comp = compile_ui(u.versions[-1], "full")
            for k, v in comp.kw_present.items():
                if k in UNSUPPORTED:
                    tot[k] += v
    out = dict(tot.most_common())
    (ROOT / "results" / "public_unsupported_keywords.json").write_text(json.dumps(out, indent=1) + "\n")
    print(out)


if __name__ == "__main__":
    main()
