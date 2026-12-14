import { build } from "vite";
import { createHash } from "node:crypto";
import { readFile, mkdir, writeFile, unlink } from "node:fs/promises";
import { execFileSync } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import { resolve } from "node:path";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import assert from "node:assert/strict";

const root = fileURLToPath(new URL(".", import.meta.url));
const portable = process.argv.includes("--portable");
const output = resolve(
  root,
  portable ? "../results/dealtrace-browser" : "../results/dealtrace-demo",
);
const text = (p) => readFile(resolve(root, p), "utf8");
const hash = (value) => createHash("sha256").update(value).digest("hex");

// Use the pinned fictional example and aggregate study for both builds.
const inputs = {
  "../dealtrace/nda/example.txt":
    "c0133c84f6cd67d2f742b80a982ea659873e09481dc4cc652127c6a1cb9f0b92",
  "../results/v6-example.json":
    "73539e0fe17abaad447f8c19d3022b1509a6d0c075c18e7b7d760483d88f6234",
  "../results/v6-scorecard.html":
    "eb14601afb85a4ad84456c9678d9e015343a04781ff9fc4d6746674bff9cd939",
};
async function verifyInputs() {
  for (const [file, expected] of Object.entries(inputs))
    assert.equal(
      hash(await text(file)),
      expected,
      "Review changed public demo input before packaging " + file,
    );
}
await verifyInputs();
const common = {
  root,
  configFile: false,
  envDir: false,
  publicDir: false,
  logLevel: "warn",
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
};

// Render a test copy with the same React components before shipping the browser build.
const ssr = await build({
  ...common,
  build: { ssr: portable ? "src/Portable.tsx" : "src/Demo.tsx", write: false },
});
const probe = resolve(root, ".demo-check-" + process.pid + ".mjs");
try {
  await writeFile(probe, ssr.output.find((item) => item.isEntry).code, {
    flag: "wx",
  });
  const { default: Demo } = await import(pathToFileURL(probe).href);
  const html = renderToStaticMarkup(createElement(Demo));
  if (portable) {
    assert.match(html, /Review an NDA without uploading it/);
    assert.match(html, /Try a fictional NDA/);
  } else {
    assert.match(html, /single archival copy/);
    assert.match(html, /return or destroy/);
    assert.match(html, /17 reviewed/);
    assert.match(html, /Save &amp; continue/);
  }
  const scores = renderToStaticMarkup(
    createElement(Demo, { initialScores: true }),
  );
  assert.match(scores, /86\.43%/);
  assert.match(scores, /83\.71%/);
  assert.match(scores, /<iframe/);
  assert.match(scores, /Fresh validation/);
  assert.match(scores, /Test replay/);
} finally {
  await unlink(probe);
}
const [result] = await build({
  ...common,
  build: {
    write: false,
    lib: {
      entry: portable ? "portable-entry.tsx" : "demo-entry.tsx",
      formats: ["es"],
      fileName: "demo",
    },
  },
});
const { output: assets } = result;
const js = assets.find((item) => item.isEntry);
const style = assets.find((item) => item.fileName.endsWith(".css"));
assert.equal(assets.length, 2, "Unexpected external assets");
assert.equal(js.imports.length + js.dynamicImports.length, 0);
if (portable) {
  assert.doesNotMatch(
    js.code,
    /\/api\/|HYDRADB_API_KEY|XMLHttpRequest|ship\.key/,
  );
  assert.equal(js.code.match(/\bfetch\s*\(/g)?.length, 1);
  assert.match(js.code, /fetch\(["']\/personal["']/);
} else
  assert.doesNotMatch(
    js.code,
    /\/api\/|localhost:|127\.0\.0\.1|\bfetch\s*\(|\bXMLHttpRequest\b/,
  );
assert.match(js.code, /Fresh validation/);
assert.match(js.code, /2091/);
assert.doesNotMatch(style.source, /url\((?!["']?data:)|@import\b/i);
await verifyInputs();
const packages = [
  "react",
  "react-dom",
  "scheduler",
  "@phosphor-icons/react",
  "@fontsource-variable/dm-sans",
  "@fontsource/source-serif-4",
];
const notices = await Promise.all(
  packages.map(
    async (name) =>
      name + "\n" + (await text("node_modules/" + name + "/LICENSE")),
  ),
);
let weights = "";
if (portable) {
  const payload = await readFile(resolve(root, "../.cache/portable/reader.gz"));
  weights = `<script type="application/octet-stream" id="portable-weights" data-sha="${hash(payload)}">${payload.toString("base64")}</script>`;
}
const page = `<!doctype html>
<html lang="en"><head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; frame-src 'self' about:; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">
<title>DealTrace · NDA review${portable ? " on this device" : " demo"}</title>
<link rel="icon" href="data:,">
<style>${style.source}</style>
</head><body style="margin:0">
<div id="root"></div>
<noscript>Enable JavaScript to ${portable ? "run the reader on this device" : "explore this saved, fictional NDA"}.</noscript>
${weights}
<script type="module">${js.code.replace(/<\/script/gi, "<\\/script")}</script>
<!--${notices.join("\n\n").replaceAll("--", "—")}-->
</body></html>`;
await mkdir(output, { recursive: true });
await writeFile(resolve(output, "index.html"), page);
if (portable)
  execFileSync("python3", [resolve(root, "../scripts/pack_personal.py")], {
    stdio: "inherit",
  });
else {
  execFileSync(
    "python3",
    [
      "-c",
      [
        "from pathlib import Path",
        "from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED",
        "data = Path('index.html').read_bytes()",
        "name = '../dealtrace-demo.zip'",
        "with ZipFile(name, 'w') as z: z.writestr(ZipInfo('index.html'), data, compress_type=ZIP_DEFLATED)",
        "with ZipFile(name) as z: assert z.namelist()==['index.html'] and z.read('index.html')==data",
      ].join("\n"),
    ],
    { cwd: output },
  );
  const devDemo = resolve(root, "public/demo");
  await mkdir(devDemo, { recursive: true });
  await writeFile(resolve(devDemo, "index.html"), page);
}
console.log(
  "Verified static demo",
  Buffer.byteLength(page),
  "bytes",
  hash(page),
);
