# Notice and attribution

Code in this study: Copyright 2026 Rahul Kurpad, Apache-2.0 (`LICENSE`). Data, results, text and figures: CC BY 4.0 (`LICENSE-DATA`, `LICENSE-TEXT`).

## Third-party data (unmodified copies, Apache-2.0)

| Source | Files | Pinned at | Licence and notice |
| --- | --- | --- | --- |
| SchemaStore, https://github.com/SchemaStore/schemastore, "Copyright 2015-Current Mads Kristensen and Contributors" | `data/public/history/*.jsonl.gz` (exact file text per commit) | commit lists in `data/public/history_plan.json`, SHA-256 of each file in the bundles and of each bundle in `data/public/provenance.json` | `data/public/licenses/schemastore-LICENSE`, `schemastore-NOTICE` |
| Compose Specification, https://github.com/compose-spec/compose-spec | `data/public/history/compose-spec.jsonl.gz` (exact text of `schema/compose-spec.json` per commit) | commit list in `data/public/compose_plan.json`, read from the clone at the `head` it records; SHA-256 of each file and of the bundle in `data/public/provenance.json`; two commits whose file was not valid JSON upstream are listed there and left out | `data/public/licenses/compose-spec-LICENSE` (Apache-2.0) |
| SchemaStore documents referenced by the 18 files | `data/public/external/blobs.jsonl.gz` (exact file text), `index.json` (per referring commit: URL to SHA-256) | each document at the commit of the file that refers to it, from raw.githubusercontent.com; SHA-256 of both files in `data/public/external/manifest.json` | as SchemaStore above |
| Swagger Petstore, https://github.com/swagger-api/swagger-petstore (its OpenAPI file states the contact apiteam@swagger.io and licence Apache 2.0) | `data/public/petstore-openapi.yaml` | commit 5cb909fc7780bc708151bce0014939acba8b212a | `data/public/licenses/swagger-petstore-LICENSE` (the upstream file names no copyright holder) |

The file texts are exact copies checked against their SHA-256 on every load. They were not modified. Individual SchemaStore schemas have many contributors, and I relied on the repository-level licence. Results derived from them are CC BY 4.0 only in my own contribution; this does not relicense the snapshots.

## Third-party software used by the baseline (not redistributed)

`baselines/rjsf/package-lock.json` pins @rjsf/core, @rjsf/utils, @rjsf/validator-ajv8 (Apache-2.0), Ajv, ajv-draft-04 and ajv-formats (MIT), React and React DOM (MIT). `npm ci` installs them; `node_modules/` is not tracked.

`baselines/browser/package-lock.json` pins the same rjsf, Ajv and React versions plus @json-editor/json-editor 2.17.4 (MIT), esbuild 0.28.2 (MIT) and Playwright 1.66.1 (Apache-2.0). `npx playwright install chromium-headless-shell` downloads Playwright's Chromium headless shell (build 1260, Chromium 161.0.8219.4; BSD-style Chromium licence and its third-party notices ship with the download) into `baselines/browser/.browsers/`. `npx playwright install webkit` downloads Playwright's WebKit build (2413, WebKit 27.2; its licence and notices ship with the download) for the second-engine sample. The bundled pages in `baselines/browser/dist/` are built locally by `npm run build`. None of these is tracked or redistributed.

The Python package `regress` 2026.9.1 (MIT, https://github.com/crate-py/regress), pinned in `requirements.lock`, provides ECMA-262 regular expressions for the `standard` validation profile; it is installed, not redistributed.
