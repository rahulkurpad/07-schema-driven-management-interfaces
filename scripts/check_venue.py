"""Re-read the IEEE Access author rules this package relies on and record what each source said.

The live ieeeaccess.ieee.org pages refuse scripted requests, so each page is fetched live first and, when that fails,
from the Internet Archive's latest capture (the capture timestamp is recorded). For each rule a phrase is searched in
the page text and the surrounding sentence is stored. Writes results/venue_check.json. Needs network; no result of the
study depends on it. Usage: check_venue.py
"""

from __future__ import annotations

import html
import json
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGES = {
    "submission_guidelines": "https://ieeeaccess.ieee.org/authors/submission-guidelines/",
    "preparing_your_article": "https://ieeeaccess.ieee.org/authors/preparing-your-article/",
    "apc": "https://ieeeaccess.ieee.org/about/article-processing-charges/",
    "peer_review": "https://ieeeaccess.ieee.org/authors/stages-of-peer-review/",
}
RULES = [
    ("submission_guidelines", "files_40mb", r"40\s?MB"),
    ("submission_guidelines", "length_20_pages", r"20 pages"),
    ("submission_guidelines", "orcid", r"ORCID"),
    ("submission_guidelines", "biographies", r"biograph"),
    ("submission_guidelines", "keywords", r"keywords"),
    ("submission_guidelines", "template_and_pdf", r"template"),
    ("preparing_your_article", "ai_disclosure", r"artificial intelligence|AI-generated|generative AI"),
    ("preparing_your_article", "template_zip", r"ACCESS_latex_template_\d+[\w.-]*\.zip"),
    ("apc", "apc_amount", r"\$\s?[12],\d{3}"),
    ("peer_review", "single_anonymized", r"single[- ]anonymi[sz]ed|single[- ]blind"),
]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh) study-07-venue-check"}


def fetch(url: str) -> tuple[str | None, str, int | None]:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            return r.read().decode("utf-8", "replace"), "live", r.status
    except urllib.error.HTTPError as e:
        live = e.code
    except OSError:
        live = None
    try:
        with urllib.request.urlopen(urllib.request.Request(f"https://web.archive.org/web/2027id_/{url}", headers=UA), timeout=90) as r:
            m = re.search(r"/web/(\d{14})", r.geturl())
            return r.read().decode("utf-8", "replace"), f"archive {m.group(1) if m else 'unknown'}", live
    except OSError:
        return None, "unavailable", live


def text_of(page: str) -> str:
    page = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", page)
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page)))


def main() -> int:
    out: dict = {"read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"), "pages": {}, "rules": {}}
    texts, raw = {}, {}
    for k, url in PAGES.items():
        body, source, live = fetch(url)
        out["pages"][k] = {"url": url, "source": source, "live_status": live, "chars": len(body or "")}
        texts[k] = text_of(body) if body else ""
        raw[k] = body or ""
    for page, rule, pat in RULES:
        t = raw[page] if rule == "template_zip" else texts[page]
        m = re.search(pat, t, re.I)
        out["rules"][rule] = {"page": page, "found": bool(m), "context": t[max(0, m.start() - 160):m.end() + 160].strip() if m else ""}
    (ROOT / "results" / "venue_check.json").write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: (v["found"], v["context"][:140]) for k, v in out["rules"].items()}, indent=1))
    print(json.dumps(out["pages"], indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
