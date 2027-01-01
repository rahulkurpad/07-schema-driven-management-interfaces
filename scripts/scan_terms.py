"""Scan this study's own files for terms that must not appear. Third-party snapshots, licence texts, the virtual environment and PDFs are skipped."""

from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".venv", "__pycache__", ".pytest_cache", "public", "licenses", "node_modules", ".browsers", "dist"}
SKIP_FILES = {"scan_terms.py", "check_readiness.py", "LICENSE", "LICENSE-DATA", "LICENSE-TEXT", "requirements.lock", "package-lock.json"}
TEXT_SUFFIX = {".py", ".md", ".tex", ".bib", ".csv", ".json", ".sh", ".toml", ".in", ".txt", ".yaml", ".yml", ".gitignore"}
PATTERNS = {
    "unrelated project names": "|".join(("ber" + "ryessa", "sd" + "ma", "ne" + "bula", "spatial data " + "management")),
    "unrelated vendor names": "|".join(("ama" + "zon", r"\b" + "aw" + r"s\b", "bra" + "zil", "apo" + "llo", "mid" + "way")),
    "non-inclusive terms": r"\bmaster\b|\bslave\b|whitelist|blacklist|whiteday|blackday",
    "review-level labels": r"\bL[5-8]\b",
    "template sample publication metadata": "|".join((r"10\.1109/ACCESS\.", r"xxxx 00, 0000", r"date of (?:current version|publication)", r"VOLUME\s+11,\s*2023")),
}


def main() -> int:
    hits = 0
    for path in sorted(ROOT.rglob("*")):
        rel = path.relative_to(ROOT)
        if not path.is_file() or any(p in SKIP_DIRS for p in rel.parts) or path.name in SKIP_FILES:
            continue
        if path.suffix not in TEXT_SUFFIX and path.name != ".gitignore":
            continue
        if path.name.endswith(".gz"):
            continue
        text = path.read_text(errors="replace")
        for label, pat in PATTERNS.items():
            for m in re.finditer(pat, text, flags=re.IGNORECASE):
                line = text.count("\n", 0, m.start()) + 1
                print(f"{rel}:{line}: {label}: {m.group(0)}")
                hits += 1
    for z in sorted(ROOT.rglob("*.zip")):
        rel = z.relative_to(ROOT)
        if any(p in SKIP_DIRS for p in rel.parts) or ".ieeeaccess" in rel.parts:
            continue
        with zipfile.ZipFile(z) as zf:
            for name in zf.namelist():
                if Path(name).suffix not in TEXT_SUFFIX and not name.endswith(".bbl"):
                    continue
                text = zf.read(name).decode("utf-8", errors="replace")
                for label, pat in PATTERNS.items():
                    for m in re.finditer(pat, text, flags=re.IGNORECASE):
                        print(f"{rel}!{name}: {label}: {m.group(0)}")
                        hits += 1
    print(f"{hits} hits")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
