import test from "node:test";
import assert from "node:assert/strict";
import {
  compare,
  impacts,
  parseSections,
  simulate,
  trail,
  redline,
} from "../src/drafts.ts";
import { changeSet, comparisonDates, validDates } from "../src/changes.ts";

const original =
  "Agreement\n1.1 “Covered Product” means tools.\n2.1 Report each Covered Product.\n3.1 Subject to Section 2.1.\n4.1 All other terms apply.";
const revised = original.replace("tools", "widgets");
test("detect indirect dependencies, preserve exact evidence and ignore whitespace", () => {
  const c = compare(
    parseSections(original),
    parseSections(revised.replace("each ", "each   ")),
  );
  assert.deepEqual(
    c.changes.map((r) => r.id),
    ["1.1"],
  );
  const result = impacts(c, "1.1");
  assert.deepEqual(result.map(trail), ["§2.1 → §1.1", "§3.1 → §2.1 → §1.1"]);
  for (const { path } of result)
    for (const { start, offset, quote } of path)
      assert.equal(
        c.original[start].text.slice(offset, offset + quote.length),
        quote,
      );
  assert.equal(c.original.Preamble.text, "Agreement\n");
});
test("deleted definition retains earlier consumers and revised unresolved section links are visible", () => {
  const c = compare(
    parseSections(original),
    parseSections("2.1 Report each Covered Product.\n3.1 See Section 1.1."),
  );
  assert.equal(c.changes.find((r) => r.id === "1.1").status, "Removed");
  assert.equal(impacts(c, "1.1")[0].version, "Earlier");
  assert.equal(c.after.unresolved[0].end, "1.1");
});
test("walk paths within versions, bound cycles, avoid stitching across versions", () => {
  const c = compare(
    parseSections("1.1 Old\n2.1 Section 1.1\n3.1 No links"),
    parseSections("1.1 New\n2.1 None\n3.1 Section 2.1"),
  );
  assert.deepEqual(impacts(c, "1.1").map(trail), ["§2.1 → §1.1"]);
  const cycle = parseSections("1.1 See §2.1.\n2.1 See §1.1.");
  assert.equal(impacts(compare(cycle, {}), "1.1").length, 1);
});
test("definition placeholders and punctuation do not create false links", () => {
  const a = parseSections(
    '1.1 "[***]" means hidden.\n2.1 "[***]" means redacted.\n3.1 "A+B" means plus.\n4.1 [***] A+B',
  );
  const c = compare(a, {});
  assert.equal(impacts(c, "1.1").length, 0);
  assert.equal(impacts(c, "3.1").length, 1);
});
test("case simulation traces stored paths only and preserves reviewed source", () => {
  const sections = parseSections("1.1 Term\n2.1 Use\n3.1 See Section 1.1.");
  const data = {
    sections,
    paths: { 1.1: [{ start: "2.1", end: "1.1", kind: "USES_DEFINITION" }] },
  };
  const c = simulate(data, "1.1", "");
  assert.deepEqual(impacts(c, "1.1").map(trail), ["§2.1 → §1.1"]);
  assert.equal(sections["1.1"].text, "1.1 Term\n");
  assert.throws(() => simulate(data, "1.1", "2.1 Wrong"));
});
test("malformed, duplicate and oversized inputs fail explicitly", () => {
  for (const s of [
    "No sections",
    "1.1 A\n1.1 B",
    "2.1 " + "A".repeat(250000),
    "1.1 A\0",
  ])
    assert.throws(() => parseSections(s));
});
test("redline is reversible including blank edits, punctuation and bounded long inputs", () => {
  for (const [a, b] of [
    [original, revised],
    ["x", ""],
    ["", "a"],
    ["a 😀 and b", "a x and b!"],
    ["a ".repeat(2000), "b ".repeat(2000)],
  ]) {
    const runs = redline(a, b);
    assert.equal(
      runs
        .filter((r) => r.op !== "ins")
        .map((r) => r.text)
        .join(""),
      a,
    );
    assert.equal(
      runs
        .filter((r) => r.op !== "del")
        .map((r) => r.text)
        .join(""),
      b,
    );
  }
});
test("a new filing affects tracked findings even if the holder stays unchanged", () => {
  const before = { chain: [{ source: "license" }], holder: "Old" };
  const after = { ...before, report: { source: "filing", section: "Report" } };
  const changes = changeSet(before, after, [
    { trackHolder: true, status: "Reviewed" },
    { trackHolder: false, status: "Reviewed" },
  ]);
  assert.equal(changes.dependent.length, 1);
  assert.equal(changes.added.length, 1);
  assert.equal(changes.recheck.length, 0);
  assert.equal(changeSet(after, after, []).changed, false);
});
test("both cutoffs share one rights date and invalid comparisons are blocked", () => {
  const d = comparisonDates({ effective: "2021-12-31", cutoff: "2022-01-07" });
  assert.equal(d.baseline, "2021-12-31");
  assert.ok(validDates(d));
  assert.ok(!validDates({ ...d, baseline: "2022-01-08" }));
  assert.ok(!validDates({ ...d, cutoff: "2020-01-01" }));
});
test("numbered articles support grouped section references with exact offsets", () => {
  const sections = parseSections(
    "Section 1 Grant\nSection 2 Terms\nSection 3 Fees\nSection 4 See Sections 1, 2, and 3.",
  );
  const c = compare(sections, {});
  for (const id of ["1", "2", "3"]) {
    const dep = impacts(c, id)[0];
    assert.equal(dep.id, "4");
    const edge = dep.path[0];
    assert.ok(sections["4"].text.slice(edge.offset).startsWith(edge.quote));
  }
  assert.ok(
    !validDates({
      effective: "2021-02-29",
      baseline: "2021-11-28",
      cutoff: "2022-01-01",
    }),
  );
});
