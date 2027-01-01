Dear Editor,

I submit "Measuring Silent Failures in Schema-Generated Forms: An Outcome Taxonomy and Replay Method for Schema Evolution" for consideration in IEEE Access as a Research Article.

Generated management forms are widely used on the argument that they cannot drift from the schema. The manuscript tests that argument with a measurement method rather than a new tool. The method samples valid instances from each schema version, mutates them into single-fault invalid instances, enters them into a form, and classifies the result against a reference validator. The outcome taxonomy separates a form that rejects valid data, one that alters data, and one that stores invalid data. A replay step loads records saved under the previous version into the next one, and the reference validator is checked against a second validator.

The method is applied to a prototype generator, two idealised hand-maintenance baselines and react-jsonschema-form, on 120 synthetic evolution chains and on 480 real commit transitions of 18 public SchemaStore files. A browser replay then drives react-jsonschema-form and JSON Editor in a local headless Chromium, with every action traced: 155 records on 20 small schemas entered through keyboard, pointer and selection events, and all 480 SchemaStore and 83 Compose Specification transitions, where sampled records are opened in the forms of both versions under plans frozen before the replay, with referenced schemas pinned at their commits and a quarter of the transitions repeated in WebKit. Every validator verdict names its validation profile, and every disagreement between profiles is traced to a named cause. Among the results: a form frozen at the first version mishandles more than half of valid records after eight edits; about a quarter of the standard constraint keyword occurrences in the public schemas are not enforced by the prototype's most capable level; on the public schemas the reference validator and Ajv disagree only on format keywords, and a draft-aware profile disagrees with the reference only on formats it does not assert; the browser replay exposes losses that no data-level run shows, such as untouched checkboxes that store no false; and on the real transitions JSON Editor silently changes most stale records into valid ones while react-jsonschema-form rejects most records, valid or not. The manuscript states what it does not show: one prototype, configuration schemas from two repositories, sampled instances, browser replays limited to the schema versions each generator can mount, and no accessibility evaluation.

The code, corpus, pinned public histories, raw results and a one-command reproduction script form the replication package, which I upload as supplementary material together with a one-page supplement. Kiro, an AI coding assistant, generated code and drafted text under my direction; the Acknowledgment discloses this as IEEE requires, and I am responsible for the content.

The manuscript is original, has not been published and is not under review elsewhere.

Sincerely,
Rahul Kurpad
Independent researcher
rahul.kurpad@gmail.com
ORCID 0009-0007-1478-9881
