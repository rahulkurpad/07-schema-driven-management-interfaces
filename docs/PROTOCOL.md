# Analysis plan

Written while the study was being built, after pilot runs on a subset of the corpus. It is not a pre-registration. Design decisions made after seeing pilot or first-run results are listed in `DEVLOG.md`.

## Questions

1. Which outcomes do generated forms produce, and which are silent? How does the prototype's feature ladder change them?
2. How does an existing generator (react-jsonschema-form) compare, and how far can the reference validator be trusted (agreement with Ajv)?
3. How fast does a hand-maintained form diverge from an evolving schema compared with regenerating it, and what happens to records saved under the previous version?
4. Do the synthetic edits resemble real schema commits, and how well do cheap compatibility rules predict sampled breakage on them?

A secondary measurement is how much schema structure reaches static markup. It is not an accessibility evaluation.

## Primary measures

* Exact, rejected valid, altered, stored invalid, rejected invalid (see the paper's outcome taxonomy).
* Stale stored: record valid under version k-1, invalid under k, accepted by the form of k and stored invalid.
* Validator agreement: oracle verdict against Ajv verdict on every instance of the rjsf runs.
* Classifier precision and recall against sampled observation, on single edits, chains and real commit transitions.

## Units and statistics

Cluster = one evolution chain (or one public schema). 95% percentile bootstrap over clusters (2000 resamples). Paired comparisons by chain with a bootstrap interval on the difference and the count of base models with the pooled sign. Wilson intervals for the per-step drift curve and for classifier precision and recall. Analysis seed 20261223. No $p$ values.

## Expectations written before the full run (no result is claimed from them)

* Stored invalid input falls monotonically from text-only to full.
* Frozen forms get worse with each edit; refreshing every three versions limits but does not remove the error.
* Edits that loosen a schema hurt a frozen form through rejected valid input; edits that tighten it hurt through stored invalid input.

## Transition browser replay (added after the external review)

The rules below were fixed in `scripts/build_transition_plan.py` and `scripts/run_transitions.py`, and the plan with its SHA-256 (`data/transitions/manifest.json`) was written, before the first transition replay. This section was written while the replay was running, before any outcome was read. No record, class or rule was changed after outcomes were seen. It is not a pre-registration.

* **Population.** All 480 transitions between consecutive distinct contents of the 18 pinned SchemaStore files. A complete replay, not a sample of transitions.
* **Records.** Per transition, 20 valid instances of the old version and 20 of the new version from the seeded sampler, with the seeds of the compatibility analysis (`hist:<schema>:<k>:old` and `:new`). Each is labelled by the reference validator under both versions: *both* (valid under both), *stale* (old record, invalid under the new version) or *new-only* (new record, invalid under the old version). The labels never depend on a generator. Load set: per side the first three *both* records and the first three records of the other class. Typed set: per side the first record of each class.
* **Replays.** Every record into the form of its own version (control) and of the other version: old records into the new form (backward migration), new records into the old form (forward, a form not yet regenerated). Load mode opens the record as the form's initial data and clicks Submit with a trusted click; typed mode enters it through input events with the frozen adapters of `baselines/browser/replay.mjs`, unchanged.
* **Support rule.** A schema version is supported by a generator when it mounts in an empty form without a page error within 15 s. A transition is replayed for a generator only when both versions are supported; otherwise it is an *unsupported transition*, counted by the side that failed.
* **Outcomes.** As in the paper's taxonomy, classified by the reference validator under the version of the form: exact, altered, rejected valid, not entered (typed only), rejected invalid, altered to valid, stored invalid, plus runtime failure (page error, no submit result) and timeout (the harness budget of 60 s per load replay or 180 s per typed replay ran out; not a generator outcome). Silent loss: accepted, and the stored value lost or changed at least one value of the record.
* **Primary estimands.** For *both* records: the migration failure rate, the share of records handled exactly in their own version's form and not exactly in the other version's form, per direction; and the asymmetry, backward minus forward. For *stale* and *new-only* records: stored invalid, altered to valid and rejected rates in the other version's form.
* **Statistics.** Ratios of sums with 95% percentile bootstrap intervals that resample whole schema histories (18 clusters, 2000 resamples, seed 20261225). No $p$ values.
* **Validators.** Every record also carries the verdict of a second Python validator with jsonschema's full format checker and the `format-nongpl` libraries (`schemaui.formatoracle`), and each replay records the generator's own validator on the raw record. Agreement is reported; nothing is classified by them, and the reference validator is not changed to match either.

## Third round (validation profiles, external references, second corpus, second engine)

Fixed in the scripts before the rerun whose results are reported; see `DEVLOG.md` item 19.

* **Profiles.** `six` (reference, classifies every outcome), `standard`, `strict2020`, rjsf native, JSON Editor native (`schemaui.profiles`). Agreement and the cause of every disagreement with the reference are reported per pair (`results/validator_profiles.*`, `results/compose/validator_profiles.*`). Causes come from counterfactual switches applied to the reference, smallest set first.
* **External references.** Resolved from the pinned copies of the referring commit (`data/public/external/`); the browser receives the bundled schema. No fetch at run time.
* **Support.** Unchanged rule (mount in an empty form within 15 s without a page error). Each failed mount is labelled schema, harness or generator limitation by fixed rules (`limitation` in `scripts/run_transitions.py`, using the 120 s probe for timeouts).
* **Second corpus.** compose-spec, same plan rules and seeds scheme, its own 1-cluster results; reported separately.
* **Second engine.** WebKit, transitions with k mod 4 = 1, every version rendered; replay-by-replay outcome agreement with Chromium.
* **Classifier.** Original rules and `classify_v2`, each against the sampled label and against sampled-or-witness.
