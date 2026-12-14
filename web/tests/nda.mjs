import test from "node:test";
import assert from "node:assert/strict";
import { checkScreen, linkedPassages, schedule } from "../src/nda.ts";

function report() {
  const text = "X😀Y. B. C.";
  const chars = Array.from(text);
  return {
    text,
    model: "reader",
    source_sha256: "abc",
    provisions: [[0, "REFERENCES", 2]],
    links: 1,
    spans: [
      [0, 4],
      [5, 7],
      [8, 10],
    ].map(([start, end]) => ({
      start,
      end,
      quote: chars.slice(start, end).join(""),
      raw_start: 0,
      raw_end: 12,
    })),
    rows: Array.from({ length: 17 }, (_, index) => ({
      index,
      title: "Duty",
      claim: "A claim",
      verdict: "NotMentioned",
      confidence: 0.67,
      priority: true,
      hits: [0, 1, 2],
      links: [[0, "REFERENCES", 2]],
    })),
  };
}
test("Source preview respects Unicode offsets and detects drift", () => {
  const r = report();
  assert.equal(checkScreen(r), r);
  r.spans[0].end = 3;
  assert.throws(() => checkScreen(r), /source references/);
});
test("Follow incoming and outgoing links without changing the reader's three excerpts", () => {
  const r = report();
  r.text += " Exception.";
  r.spans.push({
    start: 11,
    end: 21,
    quote: "Exception.",
    raw_start: 14,
    raw_end: 24,
  });
  r.provisions.push([3, "EXCEPTION", 0]);
  r.links = 2;
  assert.equal(checkScreen(r), r);
  assert.deepEqual(
    linkedPassages(r, 0).map((x) => x.destination),
    [2, 3],
  );
  assert.deepEqual(linkedPassages(r, 3), [
    { from: 3, kind: "EXCEPTION", to: 0, destination: 0 },
  ]);
  assert.deepEqual(r.rows[0].hits, [0, 1, 2]);
  r.provisions[1][0] = 4;
  assert.throws(() => checkScreen(r));
});
test("Review rejects out-of-set links or repeated excerpts", () => {
  const r = report();
  r.rows[6].links[0][2] = 12;
  assert.throws(() => checkScreen(r));
  r.rows[6].links = [];
  r.rows[6].hits = [1, 1, 2];
  assert.throws(() => checkScreen(r));
});
test("CSV distinguishes a model suggestion, a human disposition and pending review", () => {
  const csv = schedule(
    report(),
    { 0: { decision: "Escalate", note: '=formula "test"', at: "2026-12-14" } },
    "+file",
  );
  assert.equal(csv.split("\r\n").length, 18);
  assert.ok(csv.includes('"\'+file"'));
  assert.ok(csv.includes('"\'=formula ""test"""'));
  assert.ok(csv.includes("Escalated"));
  assert.match(csv, /Pending/);
  assert.match(csv, /1 REFERENCES 3/);
  assert.match(csv, /X😀Y/);
});
import { restoreDecisions } from "../src/nda.ts";
test("Restore binds decisions to the exact screen and refuses collisions", () => {
  const r = report();
  const keep = {
    decision: "Escalate",
    note: "Need the signed amendment",
    at: "2026-12-14T00:00:00Z",
  };
  const contents = JSON.stringify({ report: r, reviews: { 2: keep } });
  assert.deepEqual(restoreDecisions(r, { 1: keep }, contents), {
    1: keep,
    2: keep,
  });
  assert.throws(
    () => restoreDecisions(r, { 2: { ...keep, note: "other" } }, contents),
    /conflict/,
  );
  assert.throws(
    () => restoreDecisions({ ...r, source_sha256: "def" }, {}, contents),
    /changed/,
  );
  assert.throws(
    () =>
      restoreDecisions(
        r,
        {},
        JSON.stringify({ report: r, reviews: { 2: { ...keep, note: "" } } }),
      ),
    /incomplete/,
  );
});
