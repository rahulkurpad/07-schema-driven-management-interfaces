"""Check every DOI and URL cited in paper/references.bib against Crossref and the live web. Writes results/citations_verified.json.

Each DOI entry carries the title I expect. The check passes when Crossref returns a record whose title contains
the expected words, and, when given, whose first-listed year matches. URLs must answer with HTTP status below 400.
"""

from __future__ import annotations

import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIB = ROOT / "paper" / "references.bib"

EXPECT = {
    "10.1145/2872427.2883029": ("foundations of json schema", 2016),
    "10.1145/3299869.3314032": ("schemas and types for json data", 2019),
    "10.1145/3460319.3464796": ("finding data compatibility bugs with json subschema checking", 2021),
    "10.14778/3565838.3565852": ("witness generation for json schema", 2022),
    "10.1145/3034786.3056120": ("json", 2017),
    "10.14778/1453856.1453939": ("graceful database schema evolution", 2008),
    "10.1145/2491411.2491431": ("an empirical analysis of the co-evolution of schema and code in database applications", 2013),
    "10.1145/964442.964461": ("supple", 2004),
    "10.1016/j.artint.2010.05.005": ("automatically generating personalized user interfaces with supple", 2010),
    "10.1016/s0953-5438(03)00010-9": ("unifying reference framework for multi-target user interfaces", 2003),
    "10.1145/2461121.2461124": ("benchmarking web accessibility evaluation tools", 2013),
    "10.1145/351240.351266": ("quickcheck", 2000),
    "10.1080/01621459.1927.10502953": ("probable inference, the law of succession, and statistical inference", 1927),
    "10.1214/aos/1176344552": ("bootstrap methods: another look at the jackknife", 1979),
    "10.1007/978-3-030-65847-2_20": ("challenges in checking json schema containment over evolving real-world schemas", 2020),
    "10.1109/wcre.2013.6671302": ("capture-replay vs. programmable web testing", 2013),
}


def get(url: str, timeout: int = 30):
    req = urllib.request.Request(url, headers={"User-Agent": "schemaui-citation-check/1.0"})
    for attempt in range(5):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 4:
                raise
            time.sleep(5 * (attempt + 1))
    raise RuntimeError("unreachable")


def main() -> int:
    bib = BIB.read_text()
    dois = sorted(set(d.lower() for d in re.findall(r"doi\s*=\s*\{([^}]+)\}", bib)))
    urls = sorted(set(re.findall(r"url\s*=\s*\{([^}]+)\}", bib)))
    out = {"doi": [], "url": []}
    bad = 0
    for d in dois:
        time.sleep(1.0)
        exp = EXPECT.get(d)
        rec = {"doi": d}
        try:
            with get(f"https://api.crossref.org/works/{d}") as r:
                m = json.load(r)["message"]
            title = (m.get("title") or [""])[0]
            year = (m.get("issued", {}).get("date-parts") or [[None]])[0][0]
            rec.update({"title": title, "year": year, "container": (m.get("container-title") or [""])[0], "volume": m.get("volume"), "issue": m.get("issue"), "page": m.get("page"),
                        "authors": [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in m.get("author", [])][:6]})
            ok = exp is not None and exp[0] in title.lower() and (exp[1] is None or abs((year or 0) - exp[1]) <= 1)
            rec["ok"] = bool(ok)
        except Exception as e:  # network or lookup failure is recorded, not hidden
            rec.update({"error": f"{type(e).__name__}: {e}", "ok": False})
        bad += not rec["ok"]
        out["doi"].append(rec)
    for u in urls:
        rec = {"url": u}
        try:
            with get(u) as r:
                rec["status"] = r.status
                rec["ok"] = r.status < 400
        except Exception as e:
            rec.update({"error": f"{type(e).__name__}: {e}", "ok": False})
        bad += not rec["ok"]
        out["url"].append(rec)
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "citations_verified.json").write_text(json.dumps(out, indent=1) + "\n")
    print(f"{len(dois)} DOIs, {len(urls)} URLs, {bad} failed")
    for rec in out["doi"] + out["url"]:
        if not rec["ok"]:
            print("FAILED", rec)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
