"""Build the IEEE Access submission package in submission/.

* submission/source/ and source.zip: the LaTeX source of the manuscript (paper_access.tex and the files it inputs,
  generated tables and macros, figures, references.bib and the BibTeX output paper_access.bbl). The IEEE Access
  template is not redistributed; source/BUILD.txt names the pinned template and its SHA-256.
* submission/manuscript.pdf: built from source/ with the IEEE Access template and pdflatex + bibtex.
* submission/supplement.pdf: supplementary tables (paper/supplement.tex, tectonic).
* submission/SHA256SUMS: hashes of every file in submission/ except source/, SHA256SUMS itself and READINESS_CHECKLIST.md,
  which scripts/check_readiness.py writes after the package is built.

Needs pdflatex and bibtex (env PDFLATEX, BIBTEX) with the TeX Live packages listed in BUILD_PACKAGES, tectonic
(env TECTONIC), and the template zip, which is fetched once into paper/.ieeeaccess/ (not tracked) and checked
against TEMPLATE_SHA256. The build fails on any LaTeX error, undefined reference or undefined citation.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPER = ROOT / "paper"
SUB = ROOT / "submission"
SRC = SUB / "source"
CACHE = PAPER / ".ieeeaccess"
TECTONIC = os.environ.get("TECTONIC", "tectonic")
PDFLATEX = os.environ.get("PDFLATEX", "pdflatex")
BIBTEX = os.environ.get("BIBTEX", "bibtex")
EPOCH = os.environ.get("SOURCE_DATE_EPOCH", "1797984000")
ZIP_DATE = (2026, 12, 24, 0, 0, 0)

TEMPLATE_NAME = "ACCESS_latex_template_20260513"
TEMPLATE_URLS = [
    "https://ieeeaccess.ieee.org/wp-content/uploads/2026/05/ACCESS_latex_template_20260513-1-1.zip",
    "https://web.archive.org/web/20261029062140if_/https://ieeeaccess.ieee.org/wp-content/uploads/2026/05/ACCESS_latex_template_20260513-1-1.zip",
]
TEMPLATE_SHA256 = "60c7efc9db8ac9e8bdb31c550ad4e03cb6f258a878ececc0bc690b6203e45a67"
TEMPLATE_SKIP = {"access.tex", "access.pdf", "access.log", "access.aux", "fig1.png", "equation3.png",
                 "author1.png", "author2.png", "author3.png"}
BUILD_PACKAGES = "cite xkeyval dvips amsmath amsfonts booktabs tools pgf xcolor hyperref url psnfss times courier helvetic"
MAIN = "paper_access"
INPUTS = ["paper_access.tex", "preamble.tex", "abstract.tex", "keywords.tex", "body.tex", "back.tex", "references.bib"]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def template_zip() -> Path:
    CACHE.mkdir(exist_ok=True)
    z = CACHE / f"{TEMPLATE_NAME}.zip"
    if z.exists() and sha256(z) == TEMPLATE_SHA256:
        return z
    for url in TEMPLATE_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                data = r.read()
        except Exception as e:  # the publisher's site may refuse scripted downloads; try the next copy
            print(f"template fetch failed from {url}: {type(e).__name__}", file=sys.stderr)
            continue
        if hashlib.sha256(data).hexdigest() == TEMPLATE_SHA256:
            z.write_bytes(data)
            return z
        print(f"template from {url} has a different SHA-256", file=sys.stderr)
    sys.exit(f"IEEE Access template not available; place {TEMPLATE_NAME}.zip (SHA-256 {TEMPLATE_SHA256}) in {CACHE}")


def run(cmd: list[str], cwd: Path) -> None:
    env = {**os.environ, "SOURCE_DATE_EPOCH": EPOCH, "FORCE_SOURCE_DATE": "1"}
    r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, errors="replace")
    if r.returncode != 0 and cmd[0] != BIBTEX:
        sys.exit(f"{' '.join(cmd)} failed:\n{r.stdout[-3000:]}")


def assemble_source() -> None:
    if SRC.exists():
        shutil.rmtree(SRC)
    (SRC / "generated").mkdir(parents=True)
    (SRC / "figures").mkdir()
    for name in INPUTS:
        text = (PAPER / name).read_text()
        if name == "preamble.tex":
            text = text.replace("\\graphicspath{{../results/figures/}}", "\\graphicspath{{figures/}}")
        (SRC / name).write_text(text)
    body = (PAPER / "body.tex").read_text()
    for f in sorted(set(re.findall(r"\\includegraphics(?:\[[^\]]*\])?\{([^}]+)\}", body))):
        shutil.copy(ROOT / "results" / "figures" / f, SRC / "figures" / f)
    for f in sorted((PAPER / "generated").glob("*.tex")):
        shutil.copy(f, SRC / "generated" / f.name)
    (SRC / "BUILD.txt").write_text(
        f"Main file: {MAIN}.tex. Build with the IEEE Access LaTeX template {TEMPLATE_NAME} (SHA-256 {TEMPLATE_SHA256}),\n"
        "downloaded from https://ieeeaccess.ieee.org/authors/preparing-your-article/ and unzipped next to these files:\n"
        f"pdflatex {MAIN}; bibtex {MAIN}; pdflatex {MAIN}; pdflatex {MAIN}. {MAIN}.bbl is included for builds without BibTeX.\n")


def build_manuscript() -> None:
    with tempfile.TemporaryDirectory(prefix="access-build-") as tmp:
        b = Path(tmp)
        with zipfile.ZipFile(template_zip()) as z:
            for info in z.infolist():
                name = Path(info.filename).name
                if info.is_dir() or not name or name in TEMPLATE_SKIP:
                    continue
                (b / name).write_bytes(z.read(info))
        shutil.copytree(SRC, b, dirs_exist_ok=True)
        run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", MAIN], b)
        run([BIBTEX, MAIN], b)
        for _ in range(2):
            run([PDFLATEX, "-interaction=nonstopmode", "-halt-on-error", MAIN], b)
        log = (b / f"{MAIN}.log").read_text(errors="replace")
        bad = re.findall(r"(?m)^(?:! .*|LaTeX Warning: (?:Reference|Citation) .* undefined.*)$", log)
        blg = (b / f"{MAIN}.blg").read_text(errors="replace")
        if bad or re.search(r"(?m)^(?:Warning--|I couldn't|Repeated entry)", blg):
            sys.exit("manuscript build problems:\n" + "\n".join(bad) + blg[-1500:])
        # Overfull boxes over 1 pt in paragraphs; a box whose content is empty ("[]") is the class's own title-page box.
        over, empty = [], 0
        for m in re.finditer(r"Overfull \\hbox \((\d+\.\d+)pt too wide\) in paragraph at lines (\d+)--\d+\n(.*)\n", log):
            if float(m.group(1)) <= 1.0:
                continue
            if m.group(3).strip() in ("[]", "[]  "):
                empty += 1
            else:
                over.append(f"{float(m.group(1)):.1f}pt line {m.group(2)}")
        (ROOT / "results" / "build_overfull.json").write_text(json.dumps({"manuscript": over, "empty_class_boxes": empty}, indent=1) + "\n")
        shutil.copy(b / f"{MAIN}.pdf", SUB / "manuscript.pdf")
        shutil.copy(b / f"{MAIN}.bbl", SRC / f"{MAIN}.bbl")


def build_supplement() -> None:
    with tempfile.TemporaryDirectory(prefix="supp-build-") as tmp:
        b = Path(tmp)
        shutil.copytree(SRC, b, dirs_exist_ok=True)
        shutil.copy(PAPER / "supplement.tex", b / "supplement.tex")
        env = {**os.environ, "SOURCE_DATE_EPOCH": EPOCH}
        subprocess.run([TECTONIC, "supplement.tex"], cwd=b, check=True, env=env, capture_output=True)
        shutil.copy(b / "supplement.pdf", SUB / "supplement.pdf")


def write_zip_and_sums() -> None:
    zpath = SUB / "source.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in sorted(SRC.rglob("*")):
            if p.is_file():
                zi = zipfile.ZipInfo(str(p.relative_to(SRC)), date_time=ZIP_DATE)
                zi.compress_type = zipfile.ZIP_DEFLATED
                z.writestr(zi, p.read_bytes())
    files = sorted(p for p in SUB.iterdir() if p.is_file() and p.name not in ("SHA256SUMS", "READINESS_CHECKLIST.md"))
    lines = [f"{sha256(p)}  {p.name}" for p in files]
    (SUB / "SHA256SUMS").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


def main() -> None:
    assemble_source()
    build_manuscript()
    build_supplement()
    write_zip_and_sums()


if __name__ == "__main__":
    main()
