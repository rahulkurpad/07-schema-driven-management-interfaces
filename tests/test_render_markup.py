from schemaui.markup import error_checks, inject_defect, parse, structural_checks, truth_checks
from schemaui.instances import mutants, valid_instances
from schemaui.render import render_form
from schemaui.uimodel import compile_ui, fill, submit


def forms(model):
    valid, _ = valid_instances(model, 3, "r")
    root, _ = compile_ui(model, "full")
    return root, valid[0], fill(root, valid[0])


def test_full_form_passes_all_checks(model):
    root, inst, st = forms(model)
    el = parse(render_form(root, st))
    for name, (p, t) in {**structural_checks(el), **truth_checks(root, st, el)}.items():
        assert p == t, name


def test_error_state_is_announced(model):
    valid, _ = valid_instances(model, 3, "r")
    bad = mutants(model, valid, 3, "r")
    root, _ = compile_ui(model, "full")
    for x, _ in bad:
        _, errs = submit(root, x)
        if errs:
            ok, tot = error_checks(parse(render_form(root, fill(root, x), errs)), [p for p, _ in errs])
            assert ok == tot


def test_defect_injection_is_detected(model):
    root, inst, st = forms(model)
    html = render_form(root, st)
    for defect, check in (("drop-label", "name"), ("dup-id", "ids"), ("drop-legend", "groups"), ("unname-form", "form")):
        broken = inject_defect(html, defect)
        if broken != html:
            p0, t0 = structural_checks(parse(html))[check]
            p1, t1 = structural_checks(parse(broken))[check]
            assert p1 < t1 or p1 < p0


def test_text_level_exposes_no_constraints(model):
    root, inst, st = forms(model)
    text, _ = compile_ui(model, "text")
    el = parse(render_form(text, fill(text, inst)))
    p, t = truth_checks(root, st, el)["constraints"]
    assert p == 0 and t > 0


def test_html_escapes_labels():
    from schemaui.refs import Model

    m = Model("t", {"type": "object", "properties": {"a": {"type": "string", "title": "<b>x</b>"}}})
    root, _ = compile_ui(m, "full")
    html = render_form(root, fill(root, {"a": "v"}))
    assert "<b>x</b>" not in html and "&lt;b&gt;" in html
