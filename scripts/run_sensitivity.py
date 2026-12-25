"""Mutation test of the markup checks: inject one known defect into correct markup and see whether the matching check notices."""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from schemaui.markup import covered_required_paths, error_checks, inject_defect, parse, structural_checks, truth_checks  # noqa: E402
from schemaui.corpus import load_units  # noqa: E402
from schemaui.instances import mutants, valid_instances  # noqa: E402
from schemaui.render import render_form  # noqa: E402
from schemaui.uimodel import compile_ui, fill, submit  # noqa: E402

DEFECTS = {
    "drop-label": ("name", "form"),
    "dup-id": ("ids", "form"),
    "drop-legend": ("groups", "form"),
    "unname-form": ("form", "form"),
    "drop-required": ("required", "form"),
    "drop-required-covered": ("required", "form"),
    "drop-describedby": ("errors", "error"),
    "drop-invalid": ("errors", "error"),
}


def metric(check: str, html: str, truth, tstate, errs) -> tuple[int, int]:
    el = parse(html)
    if check == "errors":
        return error_checks(el, [p for p, _ in errs])
    if check == "required":
        return truth_checks(truth, tstate, el)["required"]
    return structural_checks(el)[check]


def main() -> None:
    units = [u for u in load_units(singles=False, public=False)]
    forms = []
    for u in units[::6]:
        for k in (0, len(u.versions) - 1):
            forms.append((u.name, k, u.versions[k]))
    rows = []
    totals: dict[str, list[int]] = {d: [0, 0] for d in DEFECTS}
    for name, k, model in forms:
        valid, _ = valid_instances(model, 3, f"sens:{name}:{k}")
        bad = mutants(model, valid, 3, f"sens:{name}:{k}")
        if not valid or not bad:
            continue
        root, _ = compile_ui(model, "full")
        inst = valid[0]
        ok_html = render_form(root, fill(root, inst))
        tstate = fill(root, inst)
        b = bad[0][0]
        _, errs = submit(root, b)
        err_html = render_form(root, fill(root, b), errs) if errs else None
        for defect, (check, kind) in DEFECTS.items():
            html = ok_html if kind == "form" else err_html
            if html is None:
                continue
            if defect == "drop-required-covered":
                covered = covered_required_paths(root, tstate)
                if not covered:
                    continue
                broken = inject_defect(html, "drop-required", covered[0])
            else:
                broken = inject_defect(html, defect)
            if broken == html:
                continue
            base = metric(check, html, root, tstate, errs)
            after = metric(check, broken, root, tstate, errs)
            if base[1] == 0:
                continue
            totals[defect][0] += 1
            totals[defect][1] += after[0] < base[0] or (after[1] != base[1] and after[0] / max(after[1], 1) < base[0] / max(base[1], 1))
    for d, (n, hit) in totals.items():
        rows.append({"defect": d, "check": DEFECTS[d][0], "applicable_forms": n, "detected": hit, "detection_rate": hit / n if n else float("nan")})
    with open(ROOT / "results" / "checker_sensitivity.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)


if __name__ == "__main__":
    main()
