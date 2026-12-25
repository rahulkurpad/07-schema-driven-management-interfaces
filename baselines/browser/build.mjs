// Bundles the two generator pages into dist/ as classic scripts, so they load from file:// without a server.
import { build } from "esbuild";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";

const ver = (p) => JSON.parse(readFileSync(new URL(`node_modules/${p}/package.json`, import.meta.url))).version;
mkdirSync(new URL("dist/", import.meta.url), { recursive: true });
for (const [name, entry] of [["rjsf", "src/rjsf-app.jsx"], ["jsoneditor", "src/jsoneditor-app.js"]]) {
  await build({
    entryPoints: [entry], bundle: true, format: "iife", outfile: `dist/${name}.js`, jsx: "automatic",
    define: { "process.env.NODE_ENV": '"production"' }, minify: false, legalComments: "eof",
    logLevel: "warning",
  });
  const js = readFileSync(`dist/${name}.js`, "utf8")
    .replace("__RJSF_VERSION__", ver("@rjsf/core")).replace("__JSONEDITOR_VERSION__", ver("@json-editor/json-editor"));
  writeFileSync(`dist/${name}.js`, js);
  writeFileSync(`dist/${name}.html`, `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>${name}</title></head>` +
    `<body><main id="app"></main><script src="${name}.js"></script></body></html>\n`);
}
console.log("built dist/rjsf.html dist/jsoneditor.html");
