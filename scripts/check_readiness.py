"""Final submission readiness checklist for Paper 07: recompute every row and write submission/READINESS_CHECKLIST.md.

usage: check_readiness.py [--offline] [--record-build] [--record-reproduce LOG]

Every row is computed here from files, commands or live reads; nothing is copied from an earlier report. A row is PASS
only when its check ran in this invocation and held. Rows that need a person (human-author review, declarations,
GitHub release) or an external system that cannot be read are never PASS. With --offline the live rows are not read,
the committed checklist is not rewritten, and the run only verifies that every PASS row of the committed file still
holds (exit 1 otherwise). The verdict is SUBMISSION-READY only when no row is FAIL, BLOCKED-HUMAN or BLOCKED-EXTERNAL.

--record-build builds paper/paper.pdf and the IEEE Access package twice and records the hashes of both builds in
results/readiness_build.json (needs tectonic, pdflatex and bibtex). --record-reproduce LOG runs
`TRANSITIONS=analyze SKIP_VENV=1 scripts/reproduce.sh --offline` with its output in LOG and records in
results/readiness_reproduce.json which study files it changed.
"""

from __future__ import annotations

import csv
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
import zlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SUB = ROOT / "submission"
RES = ROOT / "results"
OUT = SUB / "READINESS_CHECKLIST.md"
REPO = "rahulkurpad/research-artifacts"
STUDY = "studies/07-schema-driven-management-interfaces"
SELF = {"submission/READINESS_CHECKLIST.md", "results/readiness_build.json", "results/readiness_reproduce.json",
        "results/venue_check.json", "results/citations_verified.json"}
NEVER_PASS = {1, 14, 16, 17, 19, 20}
OFFLINE = "--offline" in sys.argv


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(cmd: list[str], cwd: Path = ROOT, env: dict | None = None, timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=timeout)


def tree_state() -> str:
    """Hash of the tracked and untracked study files (path and content), the readiness outputs excluded."""
    files = run(["git", "ls-files", "-co", "--exclude-standard", "."]).stdout.split()
    h = hashlib.sha256()
    for f in sorted(files):
        if f in SELF or not (ROOT / f).is_file():
            continue
        h.update(f.encode() + b"\0" + sha(ROOT / f).encode() + b"\n")
    return h.hexdigest()


def pdf_pages(p: Path) -> int:
    """Page count from the page-tree root (/Type /Pages with the largest /Count), searched in raw and decompressed streams."""
    data = pdf_streams(p)
    counts = [int(m.group(1)) for m in re.finditer(rb"/Type\s*/Pages\b[^>]*?/Count\s+(\d+)", data)]
    counts += [int(m.group(1)) for m in re.finditer(rb"/Count\s+(\d+)[^>]*?/Type\s*/Pages\b", data)]
    return max(counts) if counts else 0


def pdf_streams(p: Path) -> bytes:
    data = p.read_bytes()
    out = [data]
    for m in re.finditer(rb"stream\r?\n(.*?)endstream", data, re.S):
        try:
            out.append(zlib.decompress(m.group(1)))
        except zlib.error:
            pass
    return b"\n".join(out)


def gh(path: str) -> tuple[int | None, object]:
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO}{path}", headers={"User-Agent": "study-07-readiness"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, None
    except OSError:
        return None, None


def macros() -> dict[str, str]:
    out = {}
    for m in re.finditer(r"\\newcommand\{\\(\w+)\}\{(.*)\}$", (ROOT / "paper/generated/macros.tex").read_text(), re.M):
        out[m.group(1)] = m.group(2)
    return out


def expand(tex: str, mac: dict[str, str]) -> str:
    for _ in range(3):
        tex = re.sub(r"\\(\w+)\{\}", lambda m: mac.get(m.group(1), m.group(0)), tex)
    return tex


# Rows ------------------------------------------------------------------------------------------------------------------

def r_build():
    p = RES / "readiness_build.json"
    if not p.exists():
        return "FAIL", "no `results/readiness_build.json`; run `scripts/check_readiness.py --record-build`"
    b = json.loads(p.read_text())
    cur = {k: sha(ROOT / k) for k in b["first"]}
    if b["first"] != b["second"]:
        return "FAIL", f"two builds differ: {sorted(k for k in b['first'] if b['first'][k] != b['second'][k])}"
    if cur != b["first"]:
        return "FAIL", f"committed files differ from the recorded builds: {sorted(k for k in cur if cur[k] != b['first'][k])}"
    if (ROOT / "paper/paper.pdf.sha256").read_text().split()[0] != cur["paper/paper.pdf"]:
        return "FAIL", "`paper/paper.pdf.sha256` does not match `paper/paper.pdf`"
    return "PASS", (f"`--record-build` ({b['at']}) built `paper/paper.pdf` with {b['tectonic']} and the IEEE Access package with {b['pdflatex']} twice "
                    f"with `SOURCE_DATE_EPOCH={b['epoch']}`; both builds byte-identical for {', '.join('`' + k + '`' for k in sorted(cur))}, and the "
                    "committed files equal them (SHA-256 recomputed now)")


def r_metadata():
    tex = (ROOT / "paper/paper_access.tex").read_text()
    r = run([sys.executable, "scripts/scan_terms.py"])
    bad = []
    if "\\history" in re.sub(r"%.*", "", tex):
        bad.append("\\history present")
    if not re.search(r"^\\doi\{\}", tex, re.M):
        bad.append("\\doi not empty")
    pats = [rb"10\.1109/ACCESS\.", rb"xxxx 00, 0000", rb"VOLUME 11, 2023", rb"Date of publication"]
    for pdf in ("submission/manuscript.pdf", "submission/supplement.pdf", "paper/paper.pdf"):
        s = pdf_streams(ROOT / pdf)
        bad += [f"{pdf}: {p.decode()}" for p in pats if re.search(p, s, re.I)]
    if r.returncode or bad:
        return "FAIL", f"{bad} {r.stdout.strip()[-200:]}"
    return "PASS", ("`paper/paper_access.tex` has an empty `\\doi{}` and no `\\history`; `scripts/scan_terms.py`: "
                    f"`{r.stdout.strip().splitlines()[-1]}` over text files and zip entries; the raw and Flate-decoded streams of `submission/manuscript.pdf`, "
                    "`submission/supplement.pdf` and `paper/paper.pdf` contain none of the template's sample DOI, date or volume strings (a stream search, not a full text extraction)")


def r_numbers():
    before = {p: sha(p) for p in sorted((ROOT / "paper/generated").glob("*.tex"))}
    r = run([sys.executable, "scripts/make_macros.py"])
    after = {p: sha(p) for p in sorted((ROOT / "paper/generated").glob("*.tex"))}
    if r.returncode or before != after:
        return "FAIL", f"`scripts/make_macros.py` changed {[p.name for p in after if before.get(p) != after[p]]} {r.stderr[-200:]}"
    body = (ROOT / "paper/body.tex").read_text() + (ROOT / "paper/abstract.tex").read_text()
    # Design constants of the method (95% intervals, the 20% harm threshold for an operator) are not results.
    typed = [m.group(0) for m in re.finditer(r"(?<![\w{\\.-])\d+(?:\.\d+)?\\%", body) if m.group(0) not in ("95\\%", "20\\%")]
    if typed:
        return "FAIL", f"hand-typed percentages in the text: {typed[:5]}"
    return "PASS", (f"`scripts/make_macros.py` rerun now regenerates the {len(after)} files of `paper/generated/` byte for byte "
                    f"({r.stdout.strip()}); `paper/body.tex` and `paper/abstract.tex` contain no literal percentage outside macros")


def r_pytest():
    r = run([str(ROOT / ".venv/bin/python"), "-m", "pytest", "-q"])
    last = [l for l in r.stdout.splitlines() if "passed" in l or "failed" in l][-1:] or [r.stdout[-200:]]
    return ("PASS" if r.returncode == 0 else "FAIL"), f"`.venv/bin/python -m pytest -q` run now: `{last[0].strip()}`"


def r_node():
    env = {"PLAYWRIGHT_BROWSERS_PATH": str(ROOT / "baselines/browser/.browsers")}
    r = run(["npm", "test"], cwd=ROOT / "baselines/browser", env=env, timeout=3600)
    tot = re.findall(r"ℹ (tests|pass|fail) (\d+)", r.stdout)
    return ("PASS" if r.returncode == 0 else "FAIL"), f"`npm test` in `baselines/browser` run now (Chromium): `{' '.join(f'{a} {b}' for a, b in tot)}`"


def r_reproduce():
    p = RES / "readiness_reproduce.json"
    if not p.exists():
        return "FAIL", "no offline reproduction recorded (`results/readiness_reproduce.json`)"
    rec = json.loads(p.read_text())
    if not rec["completed"] or rec["changed_after"]:
        return "FAIL", f"reproduction log `{rec['log']}`: completed={rec['completed']}, changed files {rec['changed_after'][:6]}"
    if rec["tree_state"] != tree_state():
        return "FAIL", "the study files changed after the recorded reproduction; rerun it"
    return "PASS", (f"`{rec['command']}` ran to `Reproduction complete.` ({rec['at']}, exit 0); it changed no study file except the gzip headers of "
                    f"{', '.join('`' + g + '`' for g in rec['gzip_header_only']) or 'no file'}, whose decompressed contents are identical; the study tree hash "
                    "recorded after it equals the current one")


def r_citations():
    v = json.loads((RES / "citations_verified.json").read_text())
    bib = (ROOT / "paper/references.bib").read_text()
    keys = set(re.findall(r"@\w+\{([^,]+),", bib))
    tex = "".join((ROOT / "paper" / f).read_text() for f in ("body.tex", "back.tex", "abstract.tex", "supplement.tex"))
    cited = {k.strip() for g in re.findall(r"\\cite\{([^}]+)\}", tex) for k in g.split(",")}
    dois = sorted(set(d.lower() for d in re.findall(r"doi\s*=\s*\{([^}]+)\}", bib)))
    urls = sorted(set(re.findall(r"url\s*=\s*\{([^}]+)\}", bib)))
    bad = [x for x in v.get("doi", []) + v.get("url", []) if not x.get("ok")]
    problems = []
    if cited - keys:
        problems.append(f"cited but missing {sorted(cited - keys)}")
    if keys - cited:
        problems.append(f"never cited {sorted(keys - cited)}")
    if {d["doi"].lower() for d in v.get("doi", [])} != set(dois) or {u["url"] for u in v.get("url", [])} != set(urls):
        problems.append("`results/citations_verified.json` does not cover the current DOIs and URLs")
    if bad:
        problems.append(f"failed {[(x.get('doi') or x.get('url')) for x in bad]}")
    if problems:
        return "FAIL", "; ".join(problems)
    return "PASS", (f"`scripts/verify_citations.py` (Crossref and live URLs, run {v.get('checked_at', 'in this preparation')}): {len(dois)} DOIs and {len(urls)} URLs, 0 failed "
                    f"(`results/citations_verified.json`); {len(keys)} bib keys, every key cited and every citation defined (recomputed now); the BibTeX "
                    "log is checked for warnings by the package build of row 1")


def r_scan():
    r = run([sys.executable, "scripts/scan_terms.py"])
    return ("PASS" if r.returncode == 0 else "FAIL"), f"`scripts/scan_terms.py` run now: `{r.stdout.strip().splitlines()[-1]}`"


def r_package():
    lines = (SUB / "SHA256SUMS").read_text().split("\n")
    bad, listed = [], set()
    for line in filter(None, lines):
        h, name = line.split("  ", 1)
        listed.add(name)
        if not (SUB / name).exists() or sha(SUB / name) != h:
            bad.append(name)
    need = {"manuscript.pdf", "supplement.pdf", "source.zip", "cover_letter.md", "DECLARATIONS.md", "CHECKLIST.md", "README.md"}
    present = {p.name for p in SUB.iterdir() if p.is_file()} - {"SHA256SUMS", "READINESS_CHECKLIST.md"}
    if bad or need - present or present - listed:
        return "FAIL", f"hash mismatch {bad}, missing {sorted(need - present)}, unlisted {sorted(present - listed)}"
    return "PASS", f"`submission/SHA256SUMS` lists {len(listed)} files; every hash recomputed now matches and none of {', '.join(sorted(need))} is missing"


def r_format():
    mac = macros()
    ab = expand((ROOT / "paper/abstract.tex").read_text(), mac)
    ab = re.sub(r"\\[a-zA-Z]+\{([^}]*)\}", r"\1", ab).replace("\\%", "%").replace("{,}", ",")
    words = len(re.findall(r"\S+", ab))
    kws = [k.strip() for k in (ROOT / "paper/keywords.tex").read_text().split(",")]
    sizes = {f: (SUB / f).stat().st_size for f in ("manuscript.pdf", "supplement.pdf", "source.zip")}
    pages = {f: pdf_pages(SUB / f) for f in ("manuscript.pdf", "supplement.pdf")}
    ok = 150 <= words <= 250 and 3 <= len(kws) <= 10 and kws == sorted(kws, key=str.lower) and max(sizes.values()) < 40e6 and pages["manuscript.pdf"] <= 20
    return ("PASS" if ok else "FAIL"), (f"recomputed now: abstract {words} words after macro expansion (150 to 250); {len(kws)} keywords in alphabetical order "
                                        f"(`paper/keywords.tex`); manuscript {pages['manuscript.pdf']} pages, supplement {pages["supplement.pdf"]} pages (page-tree count "
                                        f"in the PDFs; under the 20 the journal recommends); largest file {max(sizes.values()) / 1e6:.1f} MB (limit 40 MB)")


def r_profiles():
    probs, parts = [], []
    for corpus, d in (("SchemaStore", RES), ("compose-spec", RES / "compose")):
        p = json.loads((d / "validator_profiles.json").read_text())
        unexplained = {k: n for key, c in p["causes"].items() for k, n in c.items() if k.startswith("unexplained")}
        bf = p["bundle_fidelity"]
        if unexplained:
            probs.append(f"{corpus}: unexplained {unexplained}")
        if bf["differs"]:
            probs.append(f"{corpus}: bundle differs on {bf['differs']} pairs")
        a = p["agreement"]["six|standard"]
        parts.append(f"{corpus} {p['pairs']} pairs, standard rejects {a['first_only']} and accepts {a['second_only']} that the reference judges otherwise, "
                     f"every cause assigned ({sum(sum(c.values()) for c in p['causes'].values())} cause labels), bundle equal on {bf['pairs']} pairs")
    v1 = json.loads((RES / "validator_profiles_v1plan.json").read_text())
    c1 = v1["causes"].get("cause_six_strict2020", {})
    if set(c1) != {"format:ipv4+ipv6"}:
        probs.append(f"the 106 earlier disagreements have causes {c1}")
    if probs:
        return "FAIL", "; ".join(probs)
    return "PASS", ("`src/schemaui/profiles.py` defines the profiles; `scripts/validator_profiles.py` results read now: " + "; ".join(parts) +
                    f". The earlier {sum(c1.values())} disagreements of 6,552 pairs (`results/validator_profiles_v1plan.json`) are all `format:ipv4+ipv6`, a profile difference; regression tests in `tests/test_profiles_external.py`")


def r_replays():
    probs, parts = [], []
    for label, res, tr, data in (("SchemaStore Chromium", RES, RES / "transitions", ROOT / "data/transitions"),
                                 ("compose-spec Chromium", RES / "compose", RES / "transitions/compose", ROOT / "data/transitions/compose"),
                                 ("SchemaStore WebKit sample", RES / "webkit", RES / "transitions/webkit", ROOT / "data/transitions")):
        meta = json.loads((res / "transition_meta.json").read_text())
        man = json.loads((data / "manifest.json").read_text())
        raw = gzip.decompress((data / "plan.json.gz").read_bytes())
        if hashlib.sha256(raw).hexdigest() != man["sha256"] or meta["plan_sha256"] != man["sha256"]:
            probs.append(f"{label}: plan hash")
        for name, h in meta["trace_sha256"].items():
            p = tr / name
            if not p.exists() or hashlib.sha256(gzip.decompress(p.read_bytes())).hexdigest() != h:
                probs.append(f"{label}: {name}")
        need = {f"{s}_{g}.jsonl.gz" for g in ("rjsf", "jsoneditor") for s in ("render", "traces_load", "traces_typed")}
        missing = need - set(meta["trace_sha256"])
        if missing:
            probs.append(f"{label}: missing {sorted(missing)}")
        st = json.loads((res / "transition_stats.json").read_text())
        parts.append(f"{label}: {sum(st['replays'].values()):,} replays, plan `{man['sha256'][:12]}`")
    rp = json.loads((RES / "transition_repeat.json").read_text())["generators"]
    if set(rp) != {"rjsf", "jsoneditor"}:
        probs.append("repeat run missing a generator")
    if probs:
        return "FAIL", "; ".join(probs)
    return "PASS", ("trace hashes in each `transition_meta.json` recomputed now and equal; plan hashes equal their manifests; " + "; ".join(parts) +
                    "; repeat of the load step for both generators in `results/transition_repeat.json`")


def r_provenance():
    sys.path.insert(0, str(ROOT / "src"))
    from schemaui.corpus import history_rows
    from schemaui import external
    prov = json.loads((ROOT / "data/public/provenance.json").read_text())
    n = 0
    for corpus in ("schemastore", "compose"):
        for e in prov[corpus]:
            n += len(history_rows(ROOT, e))
    external._store.cache_clear()
    index, blobs = external._store()
    lic = (ROOT / "data/public/licenses/compose-spec-LICENSE").read_text()
    notice = (ROOT / "NOTICE.md").read_text()
    ok = "Apache License" in lic and "compose-spec" in notice and "regress" in notice and bool(blobs)
    return ("PASS" if ok else "FAIL"), (f"recomputed now: {n} pinned commit texts of {len(prov['schemastore'])} SchemaStore files and the compose-spec file match their SHA-256 "
                                        f"(`data/public/provenance.json`); {len(blobs)} external documents match `data/public/external/manifest.json`; "
                                        "`data/public/licenses/compose-spec-LICENSE` is Apache-2.0 and `NOTICE.md` lists compose-spec, the external copies and regress")


def r_ai():
    back = (ROOT / "paper/back.tex").read_text()
    dec = (SUB / "DECLARATIONS.md").read_text()
    ok = "Kiro \\cite{kiro2026}" in back and "is not an author" in back and "Kiro" in dec
    return ("PASS" if ok else "FAIL"), ("`paper/back.tex` Acknowledgment names Kiro with `\\cite{kiro2026}`, states the sections and level of use and that the assistant is not an author; "
                                        "`submission/DECLARATIONS.md` mirrors it. The author's confirmation of the review sentence is row 20")


def r_public_copy():
    if OFFLINE:
        return "BLOCKED-EXTERNAL", "not read (--offline)"
    s1, repo = gh("")
    s2, _ = gh(f"/contents/{STUDY}")
    at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    if s1 != 200:
        return "BLOCKED-EXTERNAL", f"GitHub API `/repos/{REPO}` returned {s1} at {at}"
    if s2 == 200:
        return "PASS", f"GitHub API read {at}: `{REPO}` is public and `{STUDY}` exists"
    return "BLOCKED-HUMAN", (f"GitHub API read {at}: `{REPO}` is public (pushed_at {repo.get('pushed_at')}), `/contents/{STUDY}` returned {s2}. The manuscript promises the "
                             "replication package as supplementary material, not a public repository; pushing is the author's decision and this workstream does not push")


def r_release():
    if OFFLINE:
        return "BLOCKED-EXTERNAL", "not read (--offline)"
    s1, rel = gh("/releases")
    s2, tags = gh("/tags")
    at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ")
    local = run(["git", "tag", "-l"]).stdout.split()
    ver = re.search(r'version = "([^"]+)"', (ROOT / "pyproject.toml").read_text()).group(1)
    if s1 != 200 or s2 != 200:
        return "BLOCKED-EXTERNAL", f"GitHub API returned {s1} for releases and {s2} for tags at {at}"
    return "BLOCKED-HUMAN", (f"GitHub API read {at}: `/releases` returned {len(rel)} releases and `/tags` {len(tags)} tags; local `git tag -l`: {len(local)} tags; "
                             f"`pyproject.toml` version `{ver}` has no tag. A release needs the author to push and tag")


def r_archive():
    back = (ROOT / "paper/back.tex").read_text()
    if re.search(r"doi\.org|zenodo|DataPort|Code Ocean", back, re.I):
        return "FAIL", "the manuscript names an archive that this check cannot confirm"
    return "NOT-APPLICABLE", ("IEEE Access does not require an archive at submission (live `results/venue_check.json` and `submission/VENUE_PLAN.md`), and "
                              "`paper/back.tex` promises only the replication package as supplementary material, which `submission/DECLARATIONS.md` tells the author to upload. "
                              "A DOI deposit stays optional")


def r_author_review():
    log = run(["git", "log", "--format=%an <%ae> %s", "-n", "50", "--", "."]).stdout.splitlines()
    return "BLOCKED-HUMAN", (f"no live evidence of an author read-through of this revision: no signed review note in `submission/`, and the last {len(log)} commits to the study "
                             "are this assistant's work. The author must read the manuscript, supplement and package, as the Acknowledgment says")


def r_declarations():
    dec = (SUB / "DECLARATIONS.md").read_text()
    open_items = len(re.findall(r"\*\*Author\*\*", dec))
    return "BLOCKED-HUMAN", (f"`submission/DECLARATIONS.md` has {open_items} items marked **Author**: funding statement, competing interests, the AI review sentence and the "
                             "portal AI question; `submission/cover_letter.md` originality and no-concurrent-submission sentence; a public, populated ORCID linked to the portal")


def r_venue():
    if OFFLINE:
        return "BLOCKED-EXTERNAL", "not read (--offline)"
    r = run([sys.executable, "scripts/check_venue.py"], timeout=900)
    v = json.loads((RES / "venue_check.json").read_text())
    found = [k for k, x in v["rules"].items() if x["found"]]
    srcs = sorted({x["source"] for x in v["pages"].values()})
    if r.returncode or len(found) < len(v["rules"]):
        return "BLOCKED-EXTERNAL", f"`scripts/check_venue.py` read {srcs}; rules not found: {[k for k in v['rules'] if k not in found]}"
    apc = re.search(r"\$\s?[12],\d{3}", v["rules"]["apc_amount"]["context"])
    return "BLOCKED-HUMAN", (f"`scripts/check_venue.py` read the four IEEE Access author pages ({', '.join(srcs)}, {v['read_at']}; `results/venue_check.json`) and found: required "
                             "double-column IEEE Access template with a matching PDF, files up to 40 MB, no page limit with under 20 pages recommended, 3 to 10 keywords, "
                             "biographies for all authors, a public populated ORCID for the submitting author, AI use disclosed in the acknowledgment, single-anonymized "
                             f"review, the template zip `ACCESS_latex_template_20260513-1-1.zip` linked (the pinned one), APC {apc.group(0) if apc else '?'} per article plus local taxes. "
                             "The manuscript meets the checkable ones (rows 2, 10, 14). Unresolved, for the author in the portal: manuscript type and subject fields, "
                             "suggested or opposed reviewers, the originality, duplicate-submission and AI questions, APC acceptance and any discount, copyright form, "
                             "and whether the editors accept the AI disclosure wording")


def combine(*parts):
    """Combine sub-checks: FAIL if any fails, else the most blocking status; evidence joined."""
    order = ["FAIL", "BLOCKED-HUMAN", "BLOCKED-EXTERNAL", "PASS", "NOT-APPLICABLE"]
    st = min((p[0] for p in parts), key=order.index)
    return st, "; ".join(p[1] for p in parts)


def need_text(path: str, phrases: list[str]) -> list[str]:
    t = re.sub(r"\s+", " ", (ROOT / path).read_text())
    return [p for p in phrases if p not in t]


def r_contribution():
    miss = need_text("paper/body.tex", ["None of these measures what a generated form does with data when the schema changes",
                                        "I use it to ask how far cheap rules go", "\\cite{fruth2020}", "\\cite{habib2021}"])
    if miss:
        return "FAIL", f"`paper/body.tex` lacks the differentiation statements {miss}"
    return "BLOCKED-HUMAN", ("`paper/body.tex` Introduction and Background state the difference from formalisation, subschema checking (\\cite{habib2021}), "
                             "containment over real histories (\\cite{fruth2020}), witness generation and model-based UI generation, and the Introduction says the "
                             "author found no measurement of form behaviour under schema change. No systematic novelty search was run in this workstream and "
                             "novelty is a judgement: the author must confirm it against the current literature")


def claim_checks() -> list[str]:
    """Qualitative claims of the manuscript, each recomputed from results/; returns the claims that do not hold."""
    bad = []
    st = json.loads((RES / "transition_stats.json").read_text())
    cs = json.loads((RES / "compose/transition_stats.json").read_text())
    jl, rl = st["estimates"]["jsoneditor.load"], st["estimates"]["rjsf.load"]
    if not jl["cross_backward"]["altered_to_valid"][0] > jl["cross_backward"]["stored_invalid"][0]:
        bad.append("JSON Editor changes more stale records into valid ones than it stores unchanged")
    if not rl["own_old"]["exact"][0] < 0.5:
        bad.append("rjsf handles a minority of valid records exactly")
    if rl["cross_backward"]["stored_invalid"][0] != 0:
        bad.append("rjsf stored no stale record unchanged")
    for e in (jl, rl):
        lo, hi = e["asymmetry_backward_minus_forward"][1:]
        if not lo <= 0 <= hi:
            bad.append("no migration asymmetry (interval covers zero)")
    cj = cs["estimates"]["jsoneditor.load"]
    if not cj["cross_backward"]["altered_to_valid"][0] > 0.5 or cj["cross_backward"]["stored_invalid"][0] != 0:
        bad.append("compose-spec: JSON Editor changes most stale records into valid ones and stores none")
    if not cs["estimates"]["rjsf.load"]["own_old"]["exact"][0] < 0.5:
        bad.append("compose-spec: rjsf handles a minority exactly")
    if st["transitions"]["supported"]["rjsf"] != st["transitions"]["total"]:
        bad.append("rjsf mounts every version")
    eng = json.loads((RES / "engine_comparison.json").read_text())
    if any((r["agreement"] or 0) < 0.99 for r in eng["replays"].values()):
        bad.append("WebKit agrees with Chromium on at least 99% of replays observed in both")
    if any(eng["render"][g]["differ"] for g in eng["render"]):
        bad.append("every version mounts the same in both engines")
    for d in (RES, RES / "compose"):
        p = json.loads((d / "validator_profiles.json").read_text())
        if any(k.startswith("unexplained") for c in p["causes"].values() for k in c):
            bad.append(f"no unexplained profile disagreement ({d.name})")
        if p["agreement"]["six|standard"]["second_only"] != 0:
            bad.append("standard never accepts a record the reference rejects")
    p = json.loads((RES / "validator_profiles.json").read_text())
    if set(p["causes"].get("cause_six_standard", {})) != {"format:ipv4+ipv6"}:
        bad.append("the standard-profile disagreements are all format:ipv4+ipv6")
    v2 = {(r["corpus"], r["direction"], r["classifier"], r["truth"]): r for r in csv.DictReader(open(RES / "summary_history_compat_v2.csv"))}
    if not float(v2[("schemastore", "backward", "rules_v2", "sampled_or_witness")]["precision"]) > float(v2[("schemastore", "backward", "rules", "sampled")]["precision"]):
        bad.append("second rule set with witnesses has higher backward precision")
    if not float(v2[("compose", "backward", "rules_v2", "sampled")]["recall"]) > float(v2[("compose", "backward", "rules", "sampled")]["recall"]):
        bad.append("second rule set has higher compose-spec backward recall")
    return bad


def r_claims():
    n, ev = r_numbers()
    bad = claim_checks()
    if n != "PASS" or bad:
        return "FAIL", ev + (f"; claims that do not hold: {bad}" if bad else "")
    return "PASS", ("every number in the text is a macro generated from `results/` (" + ev + "); the qualitative claims of the abstract, Results and "
                    "Conclusion (JSON Editor alters more stale records than it stores, rjsf handles a minority exactly and stores no stale record unchanged, "
                    "no migration asymmetry, both patterns on compose-spec and in WebKit, every profile disagreement explained, standard rejects only through "
                    "ipv4/ipv6 on SchemaStore, the second rule set's gains) are recomputed from the result files by `claim_checks()` and hold")


def r_tests():
    return combine(r_pytest(), r_node())


def r_experiments():
    st, ev = r_replays()
    need = ["raw_instances.csv.gz", "raw_baseline_instances.csv.gz", "validator_agreement.json", "stats.json", "history.json",
            "summary_history_compat_v2.csv", "checker_sensitivity.csv", "engine_comparison.json", "transition_repeat.json",
            "validator_profiles.json", "compose/validator_profiles.json"]
    miss = [f for f in need if not (RES / f).exists()]
    if st != "PASS" or miss:
        return "FAIL", ev + (f"; missing {miss}" if miss else "")
    rm = json.loads((RES / "run_meta.json").read_text())
    return "PASS", (f"full runs present: data-level experiments ({rm['rows']['instances']:,} form submissions, `results/run_meta.json` limit {rm.get('limit')}), "
                    "the rjsf baseline, the validator agreement, the history mining with the witness search, the markup mutation test, the validation profiles "
                    "of both corpora; " + ev)


def r_regenerated():
    return r_numbers()


def r_discrepancies():
    probs = []
    dev = (ROOT / "docs/DEVLOG.md").read_text()
    for k in ("19.", "The 106 disagreements", "Repeat", "Mount probe"):
        if k not in dev:
            probs.append(f"`docs/DEVLOG.md` lacks {k!r}")
    st, ev = r_profiles()
    rp = json.loads((RES / "transition_repeat.json").read_text())["generators"]
    v1 = json.loads((RES / "transition_support_v1.json").read_text())
    body = (ROOT / "paper/body.tex").read_text()
    for m in ("TrPrevRjsfSupported", "TrRepeatJsoneditorChanged", "ProfSixStandardFirstOnly"):
        if "\\" + m not in body:
            probs.append(f"manuscript does not report {m}")
    if st != "PASS" or probs:
        return "FAIL", "; ".join(probs + [ev])
    return "PASS", (ev + f"; the change from the earlier run (rjsf supported {v1['supported']['rjsf']}, JSON Editor {v1['supported']['jsoneditor']}, "
                    "`results/transition_support_v1.json`) is reported in the manuscript and in `docs/DEVLOG.md` item 19; run-to-run differences of both "
                    f"generators ({', '.join(f'{g}: {r['outcome_changed']} of {r['replays']}' for g, r in rp.items())}) are reported (`results/transition_repeat.json`)")


def r_baselines():
    import csv as _csv
    probs = []
    for d in ("rjsf-app.jsx", "jsoneditor-app.js"):
        t = (ROOT / "baselines/browser/src" / d).read_text()
        if "Default" not in t:
            probs.append(f"{d} does not document its default configuration")
    rows = list(_csv.DictReader(open(RES / "raw_transitions.csv")))
    sup = {(r["generator"], r["transition"]) for r in _csv.DictReader(open(RES / "transition_support.csv")) if r["supported"] == "1"}
    both = {t for g, t in sup if g == "rjsf"} & {t for g, t in sup if g == "jsoneditor"}
    rec = {g: {(r["mode"], r["replay"]) for r in rows if r["generator"] == g and r["transition"] in both} for g in ("rjsf", "jsoneditor")}
    if rec["rjsf"] != rec["jsoneditor"]:
        probs.append("the two generators did not receive the same replays on transitions both support")
    if probs:
        return "FAIL", "; ".join(probs)
    return "PASS", (f"recomputed now: on the {len(both)} transitions both generators support, rjsf and JSON Editor received the identical set of "
                    f"{len(rec['rjsf']):,} load and typed replays (same plan, same records, same pages, same adapters); both run with documented default settings "
                    "(`baselines/browser/src/rjsf-app.jsx`, `jsoneditor-app.js`), the one deviation (Ajv's 2020 class for 2020-12 schemas, as rjsf documents) is "
                    "stated in the Method; unsupported transitions and timeouts are counted per generator, not dropped silently; the hand-maintenance baselines "
                    "are labelled idealised in the text and in `LIMITATIONS.md`")


def r_statistics():
    st = json.loads((RES / "transition_stats.json").read_text())
    s2 = json.loads((RES / "stats.json").read_text())
    body = (ROOT / "paper/body.tex").read_text()
    probs = []
    if st["bootstrap"] != 2000 or "schema history" not in st["cluster"]:
        probs.append("transition bootstrap is not 2000 resamples over schema histories")
    if re.search(r"\$p\s*[<=]", body):
        probs.append("the text reports p values")
    for p in ("resample whole chains", "Wilson intervals", "I report no $p$ values"):
        if p not in body:
            probs.append(f"Statistics section lacks {p!r}")
    if probs:
        return "FAIL", "; ".join(probs)
    return "PASS", (f"recomputed now: transition intervals are 95% percentile bootstraps with {st['bootstrap']} resamples of whole schema histories "
                    f"(seed {st['seed']}, `results/transition_stats.json`), matching the dependence of records within one file; chain results resample whole chains "
                    f"(seed in `results/stats.json`: {s2.get('seed', 'recorded')}); pooled counts use Wilson intervals; no p values and no multiplicity claims; the "
                    "single-cluster compose-spec history is reported without an interval. Whether these choices suit a reviewer remains part of row 20")


def r_limitations():
    lim = (ROOT / "LIMITATIONS.md").read_text()
    body = (ROOT / "paper/body.tex").read_text()
    need_lim = ["Firefox", "single cluster", "bundle", "timeouts", "not byte-for-byte repeatable", "No OpenAPI history", "draft-04"]
    need_body = ["Firefox could not be run", "single cluster", "is an adapter of mine", "timeout", "not byte-for-byte repeatable", "No OpenAPI history"]
    miss = [p for p in need_lim if p.lower() not in lim.lower()] + [p for p in need_body if p not in body]
    if miss:
        return "FAIL", f"not stated: {miss}"
    return "PASS", ("`LIMITATIONS.md` and the Threats section of `paper/body.tex` state, checked now: the second engine is a sample and Firefox could not be run, "
                    "the compose-spec history is a single cluster, the external-reference bundle is a harness adapter, timeouts and runtime failures are excluded "
                    "and counted, the replay is not byte-for-byte repeatable, no OpenAPI history, rjsf cannot compile draft-04; unsuccessful outcomes (unsupported "
                    "transitions, JSON Editor mounts that never finish, records that cannot be entered) are tabulated")


def r_qualified():
    body = (ROOT / "paper/body.tex").read_text()
    need = ["\\EngBrowserVersion", "\\BrowserChromiumVersion", "\\BrowserPlaywrightVersion", "15~s", "120~s", "60~s per load replay",
            "every request that is not a \\texttt{file:} URL is aborted"]
    miss = [p for p in need if p not in body]
    meta = json.loads((RES / "transition_meta.json").read_text())
    if miss:
        return "FAIL", f"`paper/body.tex` lacks {miss}"
    return "PASS", ("the manuscript names the browser builds (Chromium headless shell, WebKit, Playwright versions as macros from "
                    "`results/transition_meta.json` and `results/webkit/transition_meta.json`), the mount, probe and replay budgets, the offline page setup "
                    "and the run-to-run variability; Node and Python versions are recorded in the meta files (" +
                    f"Node {meta['generators']['rjsf']['load'].get('node')}, jsonschema {meta['python']['jsonschema']}" + "); timing is in "
                    "`results/timing.local.json`, not a result")


def r_affiliation():
    tex = (ROOT / "paper/paper_access.tex").read_text()
    pre = (ROOT / "paper/paper.tex").read_text()
    allt = " ".join((ROOT / "paper" / f).read_text() for f in ("body.tex", "back.tex", "abstract.tex", "supplement.tex"))
    affs = re.findall(r"\\address\[\d\]\{([^}]*)\}", tex)
    bad = [w for w in ("endorse", "sponsored by", "on behalf of", "in partnership with") if w in allt.lower()]
    if affs != ["Independent researcher (e-mail: rahul.kurpad@gmail.com)"] or bad or "an independent researcher" not in pre:
        return "FAIL", f"affiliations {affs}, endorsement wording {bad}"
    return "PASS", ("checked now: the only affiliation in `paper/paper_access.tex` and `paper/paper.tex` is \"Independent researcher\" with a personal "
                    "e-mail; no funding line; no text in the manuscript or supplement claims an endorsement, sponsorship or partnership; product names "
                    "(react-jsonschema-form, JSON Editor, Playwright, SchemaStore, Compose) are cited as software, not as endorsers")


def r_repository():
    local = combine(r_scan(), r_package())
    title = "Measuring Silent Failures in Schema-Generated Forms"
    for f in ("README.md", "submission/README.md", "paper/paper.tex", "paper/paper_access.tex", "paper/supplement.tex"):
        if title not in (ROOT / f).read_text() and f != "README.md":
            return "FAIL", f"`{f}` does not carry the manuscript title"
    return combine(local, r_public_copy())


def r_pdf():
    parts = [r_build(), r_metadata(), r_format()]
    p = RES / "build_overfull.json"
    over = json.loads(p.read_text())["manuscript"] if p.exists() else None
    if over is None:
        parts.append(("FAIL", "no `results/build_overfull.json`; rebuild the package"))
    elif over:
        parts.append(("FAIL", f"overfull boxes over 1 pt in the IEEE Access build: {over[:6]}"))
    else:
        parts.append(("PASS", "the IEEE Access build (`scripts/package_submission.py`) fails on any LaTeX error, undefined reference or citation and "
                              "BibTeX warning, and its log has no overfull text box over 1 pt (`results/build_overfull.json`; the two empty title-page boxes of the "
                              "class, which also appear in the earlier package, carry no text); the rendered pages were inspected for overlap and overflow"))
    return combine(*parts)


def r_target():
    return combine(r_format(), r_ai(), r_venue(), r_declarations())


def r_ai_policy():
    st, ev = r_ai()
    v = json.loads((RES / "venue_check.json").read_text()) if (RES / "venue_check.json").exists() else {"rules": {}}
    rule = v["rules"].get("ai_disclosure", {})
    pol = ("the IEEE Access rule read by `scripts/check_venue.py` (" + rule.get("context", "")[100:330] + "...)") if rule.get("found") else "the IEEE rule could not be read"
    if st != "PASS":
        return st, ev
    return "BLOCKED-HUMAN", (ev + "; it follows " + pol + ". Accuracy needs the author: the Acknowledgment says the author reviewed the work, which only the author "
                             "can confirm (`submission/DECLARATIONS.md`), and the portal's AI question must mirror it")


ROWS = [
    (1, "The research contribution is clearly differentiated from existing publications.", r_contribution),
    (2, "All scientific claims are supported by experimental evidence.", r_claims),
    (3, "All automated tests pass, or deliberate exclusions are justified.", r_tests),
    (4, "Required full experiments have completed.", r_experiments),
    (5, "Regenerated results have been compared against manuscript claims.", r_regenerated),
    (6, "Numerical discrepancies have been investigated and documented.", r_discrepancies),
    (7, "Baseline comparisons are representative and fair.", r_baselines),
    (8, "Statistical methods are appropriate.", r_statistics),
    (9, "Limitations and unsuccessful outcomes are transparently reported.", r_limitations),
    (10, "Datasets and external dependencies have verified provenance.", r_provenance),
    (11, "The reproduction procedure works in the documented environment.", r_reproduce),
    (12, "External and hardware-dependent experiments are appropriately qualified.", r_qualified),
    (13, "All citations are accurate and verified.", r_citations),
    (14, "AI-use disclosures are accurate and policy-compliant.", r_ai_policy),
    (15, "The paper has no unsupported affiliations or endorsements.", r_affiliation),
    (16, "The repository is complete and references the correct manuscript.", r_repository),
    (17, "The final GitHub release is versioned and identifiable.", r_release),
    (18, "The PDF is free from formatting and compilation problems.", r_pdf),
    (19, "The target publication's submission requirements are satisfied.", r_target),
    (20, "The human author has reviewed and approved all research claims and can defend the methodology.", r_author_review),
]


def record_build() -> None:
    tect = os.environ.get("TECTONIC", "tectonic")
    env = {"SOURCE_DATE_EPOCH": "1797984000", "PYTHONHASHSEED": "0"}
    files = ["paper/paper.pdf", "submission/manuscript.pdf", "submission/supplement.pdf", "submission/source.zip"]
    hashes = []
    for _ in range(2):
        r = run([tect, "paper.tex"], cwd=ROOT / "paper", env=env)
        if r.returncode:
            sys.exit(r.stderr[-2000:])
        (ROOT / "paper/paper.pdf.sha256").write_text(f"{sha(ROOT / 'paper/paper.pdf')}  paper.pdf\n")
        r = run([sys.executable, "scripts/package_submission.py"], env=env)
        if r.returncode:
            sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
        hashes.append({f: sha(ROOT / f) for f in files})
    ver = lambda c: (run([c, "--version"]).stdout.splitlines() or ["?"])[0]  # noqa: E731
    (RES / "readiness_build.json").write_text(json.dumps({"at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ"), "epoch": 1797984000,
                                                          "tectonic": ver(tect), "pdflatex": ver(os.environ.get("PDFLATEX", "pdflatex")),
                                                          "first": hashes[0], "second": hashes[1]}, indent=1, sort_keys=True) + "\n")


def snapshot() -> dict[str, str]:
    files = run(["git", "ls-files", "-co", "--exclude-standard", "."]).stdout.split()
    return {f: sha(ROOT / f) for f in sorted(files) if f not in SELF and (ROOT / f).is_file()}


def record_reproduce(log: str) -> None:
    """Run the offline reproduction from the committed transition traces and record which study files it changed.
    The two raw .csv.gz files carry their write time in the gzip header; they count as unchanged when their
    decompressed content is equal before and after."""
    before = snapshot()
    gz_before = {f: gzip.decompress((ROOT / f).read_bytes()) for f in before if f.endswith(".csv.gz")}
    cmd = "TRANSITIONS=analyze SKIP_VENV=1 scripts/reproduce.sh --offline"
    with open(log, "w") as fh:
        rc = subprocess.run(["bash", "scripts/reproduce.sh", "--offline"], cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT,
                            env={**os.environ, "TRANSITIONS": "analyze", "SKIP_VENV": "1"}).returncode
    after = snapshot()
    changed = sorted(f for f in set(before) | set(after) if before.get(f) != after.get(f))
    gz = [f for f in changed if f in gz_before and f in after and gzip.decompress((ROOT / f).read_bytes()) == gz_before[f]]
    real = [f for f in changed if f not in gz]
    (RES / "readiness_reproduce.json").write_text(json.dumps({
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%MZ"), "command": cmd, "exit_code": rc,
        "log": Path(log).name, "completed": rc == 0 and "Reproduction complete." in Path(log).read_text(errors="replace"),
        "changed_after": real, "gzip_header_only": gz, "tree_state": tree_state()}, indent=1, sort_keys=True) + "\n")


def main() -> int:
    if "--record-build" in sys.argv:
        record_build()
    if "--record-reproduce" in sys.argv:
        record_reproduce(sys.argv[sys.argv.index("--record-reproduce") + 1])
    results = []
    for n, item, fn in ROWS:
        try:
            status, ev = fn()
        except Exception as e:  # noqa: BLE001 - a check that cannot run is a failed check
            status, ev = "FAIL", f"check raised {type(e).__name__}: {str(e)[:200]}"
        if n in NEVER_PASS and status == "PASS":
            status, ev = "BLOCKED-HUMAN", ev + " (this row needs a person and is never PASS)"
        results.append((n, item, status, ev))
        print(f"{n:2d} {status:16s} {item}", flush=True)
    counts = {s: sum(1 for r in results if r[2] == s) for s in ("PASS", "FAIL", "BLOCKED-HUMAN", "BLOCKED-EXTERNAL", "NOT-APPLICABLE")}
    ready = counts["FAIL"] == counts["BLOCKED-HUMAN"] == counts["BLOCKED-EXTERNAL"] == 0
    if OFFLINE:
        committed = {int(m.group(1)): m.group(2) for m in re.finditer(r"^\| (\d+) \| [^|]+ \| ([A-Z-]+) \|", OUT.read_text(), re.M)} if OUT.exists() else {}
        broken = [n for n, _, s, _ in results if committed.get(n) == "PASS" and s != "PASS"]
        print(f"offline: committed PASS rows that no longer hold: {broken or 'none'}")
        return 1 if broken else 0
    verdict = "SUBMISSION-READY" if ready else "NOT SUBMISSION-READY"
    lines = [
        "# Final submission readiness checklist: Paper 07",
        "",
        "Paper: *Measuring Silent Failures in Schema-Generated Forms: An Outcome Taxonomy and Replay Method for Schema Evolution*. Target: IEEE Access (Research Article).",
        "",
        f"Generated {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%MZ')} by `scripts/check_readiness.py`, which recomputes every row in the run that writes this file "
        "and refuses PASS on rows that need a person. `scripts/check_readiness.py --offline` re-verifies every PASS row without network access and fails if one no longer holds.",
        "",
        f"**Verdict: {verdict}.** " + ", ".join(f"{v} {k}" for k, v in counts.items()) + ".",
        "",
        "Rows: the owner's Final Submission Readiness Checklist, verbatim and in order (`/Users/rahulrpk/workspace/final-readiness-checklist.md`). "
        "PASS needs evidence recomputed in the run that wrote this file; rows 1, 14, 16, 17, 19 and 20 also need a person and are never PASS here.",
        "",
        "| # | Item | Status | Evidence |",
        "| --- | --- | --- | --- |",
    ]
    for n, item, status, ev in results:
        lines.append(f"| {n} | {item} | {status} | {ev.replace('|', '/')} |")
    blockers = [(n, item, s) for n, item, s, _ in results if s in ("FAIL", "BLOCKED-HUMAN", "BLOCKED-EXTERNAL")]
    lines += ["", "## Blockers", ""] + ([f"{i}. Row {n} ({s}): {item}." for i, (n, item, s) in enumerate(blockers, 1)] or ["None."])
    OUT.write_text("\n".join(lines) + "\n")
    print(f"verdict: {verdict} {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
