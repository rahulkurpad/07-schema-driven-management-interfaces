# Limitations

* One generator written by the author, and a sampler and operators written by the same person. Full-level agreement on synthetic chains is a consistency check. The public histories and react-jsonschema-form are the independent evidence.
* Instances are sampled from schemas and mutated at random sites. No real user or production data.
* The oracle is one Python library with six format functions shared with the generator. Ajv disagrees on formats outside those six (for example `ipv6`, `byte`), so formats are under-counted among stored invalid inputs. Patterns use Python regular expressions.
* The agreement check covers the instances of the rjsf runs only; schema versions that Ajv cannot compile (external references) are dropped.
* Markup checks are static structure and constraint exposure checks, not an accessibility evaluation. No keyboard, focus, contrast, zoom or screen-reader testing, no accessibility tool, and no claim of WCAG conformance. The `required` check inspects only leaves present in the filled instance. One renderer produces all markup, so structural checks pass at every level.
* Edit operators are equally likely. The real-commit mix (18 files, 480 transitions) differs, mainly in unsupported keywords and annotations; single-edit results are reweighted but chains are not.
* Six base models underlie all synthetic results.
* The real histories come from one repository (SchemaStore) and cover configuration schemas; commit granularity differs from release granularity. The sampler visits few deep optional positions of public schemas.
* The large rjsf run is headless with data supplied directly and uses default settings. The first browser replay (rjsf and JSON Editor) covers 20 schemas and 155 records per generator. The transition replay covers all 480 SchemaStore transitions but not the synthetic chains, uses sampled records rather than real configuration files, and runs in one engine (Chromium headless shell).
* Transition replay scope: only transitions whose two versions mount in a generator are replayed (374 for rjsf, 362 for JSON Editor); files with external references are missing. rjsf's default validator cannot compile the draft-04 files, which dominates its rejections. The load mode sets the record as initial data and skips typing; the typed mode is limited by what the adapters can enter, and replays that exceed the harness budget are counted as timeouts and excluded from the rates.
* The transition replay is not byte-for-byte repeatable: a second run of the rjsf load step changed the outcome of 24 of 5,222 replays (0.5%), all but one between a generator outcome and a timeout or a Submit button not clickable within 3 s while large schemas mounted on a busy machine (`results/transition_repeat.json`).
* A second Python validator asserts every draft 2020-12 format; its checks are the upstream libraries', not complete grammars (`email` needs only an `@`, `regex` is Python syntax). It is reported next to the reference, which is not changed to match it or Ajv.
* The replay adapters are mine. Native `select` elements are set with Playwright's `selectOption` (script-dispatched events, marked in the traces); an untouched checkbox is left untouched; `null` is entered as an empty field. Another entry policy would change some outcome classes.
* The browser replay enters data with keyboard and pointer input. It is not an accessibility test: no keyboard-only operation, focus order or assistive technology was tested and no accessibility tool was run.
* The frozen and periodically refreshed forms are idealised stand-ins for hand maintenance. No maintenance effort was measured.
* The compatibility classifier is rule-based. Its measured precision is a lower bound because the observed label comes from a sample.
* Empty strings are never sampled.
* The analysis plan was not pre-registered; see `docs/DEVLOG.md`.
