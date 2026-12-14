import { readFileSync } from "node:fs";
import assert from "node:assert/strict";
import { loadReader, screenText, parseText, sha } from "./src/portable.ts";
import { checkScreen, restoreDecisions, schedule } from "./src/nda.ts";
const dir = new URL("../.cache/portable/", import.meta.url);
const read = (name) => readFileSync(new URL(name, dir));
const payload = read("reader.gz");
const model = await loadReader(payload);
let n = 0,
  max = 0;
for (const item of JSON.parse(read("examples.json"))) {
  const { report, probabilities } = await screenText(
    Buffer.from(item.raw),
    model,
    await sha(payload),
  );
  checkScreen(report);
  assert.deepEqual(report.spans, item.spans);
  assert.deepEqual(report.provisions, item.provisions);
  assert.deepEqual(
    report.rows.map((r) => r.hits),
    item.hits,
  );
  for (let j = 0; j < 17; j++) {
    for (let k = 0; k < 3; k++)
      max = Math.max(
        max,
        Math.abs(item.probabilities[j][k] - probabilities[j][k]),
      );
    n++;
  }
  assert.deepEqual(
    restoreDecisions(report, {}, JSON.stringify({ report, reviews: {} })),
    {},
  );
  assert.ok(schedule(report, {}, "test.txt").includes("Reader fingerprint"));
}
assert.ok(max < 0.0001, "Reader disagreement " + max);
assert.throws(() => parseText(Buffer.from([255])));
assert.throws(() => parseText(Buffer.from("only one sentence")));
assert.throws(() => parseText(Buffer.from("one. two. \0")));
console.log(
  n,
  "browser findings match Python with the same lightweight retrieval. Largest probability difference",
  max,
);
