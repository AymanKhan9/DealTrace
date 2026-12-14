import test from "node:test";
import assert from "node:assert/strict";
import { stressTest } from "../src/stress.ts";
const chain = [
  {
    src: "company:cytodyn",
    dst: "v",
    name: "Vyera",
    source: "license",
    section: "Grant",
  },
  {
    src: "v",
    dst: "s",
    name: "SevenScore",
    source: "assignment",
    section: "Third recital",
  },
  {
    src: "s",
    dst: "r",
    name: "Regnum",
    source: "assignment",
    section: "Transfer",
  },
];
const data = {
  chain,
  holder: "Regnum",
  report: { source: "filing", src: "r", dst: "8-K" },
};
const items = [
  { id: "2.1", trackHolder: true },
  { id: "1.27", trackHolder: false },
];
const check = (excluded = [], strict = false) =>
  stressTest(data, excluded, strict, items);
test("a filing cannot supply missing assignment links", () => {
  const result = check(["assignment"]);
  assert.equal(result.holder, "Vyera");
  assert.deepEqual(
    result.trail.map((x) => x.state),
    ["Connected", "Excluded", "Excluded", "Report only"],
  );
  assert.deepEqual(
    result.affected.map((x) => x.id),
    ["2.1"],
  );
});
test("withholding a recital disconnects the later operative transfer", () => {
  const result = check([], true);
  assert.equal(result.holder, "Vyera");
  assert.equal(result.trail[1].state, "Recital withheld");
  assert.equal(result.trail[2].state, "Disconnected");
  assert.equal(check().holder, "Regnum");
});
test("excluding a disclosure preserves the path but changes support", () => {
  const result = check(["filing"]);
  assert.equal(result.holder, "Regnum");
  assert.equal(result.broken, false);
  assert.equal(result.affected.length, 1);
});
test("no grant means no path and affects clause-only findings too", () => {
  const result = check(["license"]);
  assert.equal(result.holder, null);
  assert.equal(result.affected.length, 2);
  assert.equal(result.trail[1].state, "Disconnected");
  assert.equal(result.trail[2].state, "Disconnected");
});
test("a dated snapshot cannot gain future records during the simulation", () => {
  const result = stressTest(
    { chain: chain.slice(0, 1), report: null },
    [],
    true,
    items,
  );
  assert.equal(result.holder, "Vyera");
  assert.equal(result.trail.length, 1);
  assert.equal(result.affected.length, 0);
  assert.equal(
    stressTest({ chain: [], report: null }, [], false, []).holder,
    null,
  );
});
