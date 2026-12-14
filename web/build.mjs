// Pre-render the same landing component for fast first paint on static hosts and localhost.
import { build } from "vite";
import {
  readFile,
  writeFile,
  mkdir,
  copyFile,
  unlink,
  readdir,
} from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { execFileSync } from "node:child_process";
import { createElement } from "react";
import { renderToString } from "react-dom/server";

const root = fileURLToPath(new URL(".", import.meta.url));
const standalone = process.argv.includes("--site");
const outDir = resolve(root, standalone ? "../results/dealtrace-site" : "dist");
const base = standalone ? "./" : "/";
const config = {
  root,
  envDir: false,
  logLevel: "error",
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
};
const ssr = await build({
  ...config,
  publicDir: false,
  build: { ssr: "src/Landing.tsx", write: false },
});
const probe = resolve(root, ".landing-" + process.pid + ".mjs");
let markup;
try {
  await writeFile(probe, ssr.output.find((x) => x.isEntry).code, {
    flag: "wx",
  });
  const { default: Landing } = await import(pathToFileURL(probe).href);
  markup = renderToString(createElement(Landing, { standalone })).replace(
    /<link [^>]+>/g,
    "",
  );
} finally {
  await unlink(probe);
}
await build({
  ...config,
  base,
  mode: standalone ? "site" : "production",
  publicDir: false,
  build: { outDir, emptyOutDir: true },
});
const assets = await readdir(resolve(outDir, "assets"));
markup = markup.replaceAll('="/assets/', '="' + base + "assets/");
for (const match of markup.matchAll(
  /(?:src|srcSet)="[^"]*?assets\/([^"]+)"/g,
)) {
  if (!assets.includes(match[1])) throw Error("Unresolved artwork " + match[1]);
}
if (markup.includes("/src/") || markup.includes("data:image"))
  throw Error("Unresolved landing artwork");
const index = resolve(outDir, "index.html");
const html = await readFile(index, "utf8");
await writeFile(
  index,
  html.replace(
    '<div id="root"></div>',
    () => '<div id="root">' + markup + "</div>",
  ),
);
for (const [part, files] of [
  ["demo", ["index.html"]],
  ["browser", ["index.html", "dealtrace-personal.zip"]],
]) {
  await mkdir(resolve(outDir, part), { recursive: true });
  for (const name of files) {
    const file = resolve(root, "../results/dealtrace-" + part, name);
    try {
      await copyFile(file, resolve(outDir, part, name));
    } catch (error) {
      if (standalone || error.code !== "ENOENT") throw error;
      console.warn(
        "Missing " + part + " package. Run make site after V6 setup.",
      );
    }
  }
}
if (standalone) {
  const archive = resolve(outDir, "../dealtrace-site.zip");
  await unlink(archive).catch((e) => {
    if (e.code !== "ENOENT") throw e;
  });
  execFileSync(
    "python3",
    ["-m", "zipfile", "-c", archive, "index.html", "assets", "browser", "demo"],
    { cwd: outDir },
  );
  execFileSync("python3", ["-m", "zipfile", "-t", archive]);
}
console.log("Built " + outDir + " with the pre-rendered landing page.");
