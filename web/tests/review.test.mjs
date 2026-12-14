import test from "node:test";
import assert from "node:assert/strict";
import { buildFindings, parseLedger, record, csv } from "../src/review.ts";

const grant = {
  src: "a",
  dst: "b",
  name: "First firm",
  section: "Grant",
  source: "license",
  note: "original",
  when: "2020-01-01",
  available: "2020-02-02",
};
const data = {
  chain: [grant],
  holder: "First firm",
  sha: "original",
  review: ["14.6", "1.27", "1.19"],
  urls: { license: "file" },
  sections: Object.fromEntries(
    ["2.1", "14.6", "1.27", "1.19", "2.6"].map((id) => [
      id,
      { label: id, text: "Clause " + id },
    ]),
  ),
  paths: {
    1.27: [
      { start: "14.6", end: "2.6" },
      { start: "2.6", end: "1.27" },
    ],
  },
};
const dates = { effective: "2021-01-01", cutoff: "2021-01-02" };
const ledger = buildFindings(data, {}).reduce(
  (l, f) =>
    record(
      l,
      f,
      {
        decision: "Reviewed",
        trackHolder: f.trackHolder,
        owner: "A",
        due: "",
        note: "",
      },
      data,
      dates,
    ),
  {},
);
function recheck(d) {
  return buildFindings(d, ledger)
    .filter((f) => f.status === "Recheck")
    .map((f) => f.id);
}
test("unrelated edits do not invalidate every decision", () => {
  assert.deepEqual(
    recheck({
      ...data,
      sha: "revision",
      sections: { ...data.sections, 9.1: { text: "extra" } },
    }),
    [],
  );
  assert.deepEqual(
    recheck({
      ...data,
      sections: { ...data.sections, 2.6: { text: "updated" } },
    }),
    ["1.27"],
  );
});
test("a filing can reopen dependent findings even without a new licensee", () => {
  const revised = { ...data, report: { ...grant, note: "filing" } };
  assert.deepEqual(recheck(revised), ["2.1", "14.6"]);
  assert.equal(buildFindings(revised, ledger)[0].additions.length, 1);
  assert.equal(
    buildFindings({ ...data, chain: [], holder: null }, ledger)[0].exclusions,
    1,
  );
  assert.deepEqual(recheck(data), []);
});
test("review storage validates before overwrite", () => {
  assert.deepEqual(parseLedger(JSON.stringify(ledger)), ledger);
  assert.throws(() => parseLedger('{"2.1":[{}]}'));
  assert.throws(() => parseLedger('{"__proto__":[]}'));
});
test("CSV quotes notes, neutralizes spreadsheet formulas and preserves newlines", () => {
  assert.equal(csv([["=SUM(A1)", 'a"b\nc']]), '"\'=SUM(A1)","a""b\nc"');
});
