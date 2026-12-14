import test from "node:test";
import assert from "node:assert/strict";
import {
  project,
  readDate,
  suggest,
  validateClaim,
  toEvent,
  party,
  hashText,
  readRoom,
} from "../src/room.ts";
import { answer } from "../src/questions.ts";
import { simulateDeal, initialScenario } from "../src/plan.ts";
import { buildFindings, record } from "../src/review.ts";

const dates = { effective: "2022-02-01", cutoff: "2022-02-02" };
const base = {
  holder: "Vyera Pharmaceuticals, LLC",
  chain: [
    {
      src: "company:cytodyn",
      dst: "company:vyera",
      name: "Vyera Pharmaceuticals, LLC",
      when: "2019-12-17",
      available: "2020-01-09",
      source: "license",
      section: "§2.1",
      note: "Grant",
    },
  ],
  urls: { license: "license" },
  sections: { 2.1: { text: "Grant" }, 1.27: { text: "Redacted" } },
  review: ["1.27"],
  paths: {},
  sha: "license",
};
const draft = (who = "Buyer Ltd", when = "2022-01-15") => {
  const text =
    "ASSIGNMENT TRANSFER\nVyera Pharmaceuticals, LLC hereby assigns its license to " +
    who +
    " effective " +
    when +
    ".";
  const form = suggest(text);
  return {
    ...form,
    title: "Test",
    id: "doc-" + who + when,
    available: "2022-01-20",
    offset: text.indexOf(form.quote),
    text,
    history: [],
    example: false,
  };
};
test("suggestion picks a sentence over a heading and checks exact evidence", async () => {
  const d = draft();
  assert.equal(d.to, "Buyer Ltd");
  assert.equal(d.from, base.holder);
  assert.equal(d.effective, "2022-01-15");
  validateClaim(d, d.text);
  for (const v of [
    { from: "Acme" },
    { effective: "2022-02-01" },
    { quote: "unrelated" },
  ])
    assert.throws(() => validateClaim({ ...d, ...v }, d.text));
  assert.equal(readDate("February 29, 2025"), "");
  assert.equal(readDate("Feb. 29, 2024"), "2024-02-29");
  assert.equal(party("Regnum Corp."), party("REGNUM"));
  d.id = "doc-" + (await hashText(d.text));
  assert.deepEqual(readRoom(JSON.stringify([d])), [d]);
  assert.throws(() => readRoom(JSON.stringify([{ ...d, offset: 0 }])));
});
test("two time filters apply independently and no future leak occurs", () => {
  const d = draft();
  for (const p of [{ cutoff: "2022-01-19" }, { effective: "2022-01-14" }]) {
    const data = project(base, [d], { ...dates, ...p });
    assert.equal(data.holder, base.holder);
    assert.equal(data.urls[d.id], undefined);
  }
  assert.equal(project(base, [d], dates).holder, d.to);
  assert.equal(
    project(base, [{ ...d, history: [{ active: false }] }], dates).holder,
    base.holder,
  );
});
test("competing party and date claims block a conclusion regardless of input order", () => {
  const a = draft(),
    b = draft("Other Ltd"),
    c = draft("Buyer Ltd", "2022-01-14");
  for (const pair of [
    [a, b],
    [b, a],
    [a, c],
    [c, a],
  ]) {
    const d = project(base, pair, dates);
    assert.equal(d.holder, null);
    assert.equal(
      d.issues[0].kind,
      pair.includes(c) ? "Effective dates disagree" : "Competing assignees",
    );
    assert.equal(d.extra.length, 2);
  }
});
test("repeated supporting source is not another transfer", () => {
  const d = draft();
  const v = project(base, [d, { ...d, id: "doc-extra" }], dates);
  assert.equal(v.issues.length, 0);
  assert.equal(v.chain.length, 2);
  assert.equal(v.extra.length, 1);
});
test("a partial right and a missing intermediary cannot displace the recorded holder", () => {
  const d = draft();
  for (const [v, kind] of [
    [{ ...d, scope: "partial" }, "Scope mismatch"],
    [{ ...d, from: "Unknown" }, "Unconnected transfer"],
  ]) {
    const r = project(base, [v], dates);
    assert.equal(r.holder, base.holder);
    assert.equal(r.issues[0].kind, kind);
  }
  const early = project(base, [draft("Buyer", "2019-01-01")], dates);
  assert.equal(early.issues[0].kind, "Date order");
  assert.equal(early.holder, null);
  assert.equal(toEvent(d).note, d.quote);
});
test("review dependency follows conflict, withdrawal and unchanged clause text", () => {
  const d = draft(),
    initial = project(base, [d], dates);
  let ledger = {};
  for (const item of buildFindings(initial, ledger))
    ledger = record(
      ledger,
      item,
      {
        owner: "Reviewer",
        decision: "Reviewed",
        trackHolder: item.trackHolder,
        note: "",
        due: "",
      },
      initial,
      dates,
    );
  const conflict = project(base, [d, draft("Other")], dates);
  assert.deepEqual(
    buildFindings(conflict, ledger).map((f) => f.status),
    ["Recheck", "Reviewed"],
  );
  assert.deepEqual(
    buildFindings(initial, ledger).map((f) => f.status),
    ["Reviewed", "Reviewed"],
  );
});
test("question routing answers ownership, points to exact clauses and abstains", () => {
  const data = project(base, [draft()], dates);
  const ask = (q) => answer(q, data, [], []);
  assert.match(ask("Who held the license?").headline, /Buyer/);
  assert.equal(ask("Who owns the patents?").unknown, true);
  assert.equal(ask("What is the purchase price?").unknown, true);
  assert.equal(ask("Show section 8.1").unknown, true);
  assert.deepEqual(ask("Show section 2.1").clauses, ["2.1"]);
  assert.equal(ask("Who held the license?").rows.length, 2);
});
test("scenario applies 50 percent threshold and exclusions, separates calendar and day triggers", () => {
  const s = {
    ...initialScenario,
    structure: "votes",
    voting: "50",
    exception: "no",
    product: "yes",
    closing: "2026-01-31",
    agreement: "2026-04-10",
    firstSale: "2024-02-29",
    notice: "2026-02-28",
  };
  assert.equal(simulateDeal(s).triggered, false);
  s.voting = "51";
  assert.equal(simulateDeal({ ...s, exception: "yes" }).triggered, false);
  assert.equal(simulateDeal({ ...s, product: "unknown" }).triggered, false);
  const result = simulateDeal(s);
  assert.equal(result.triggered, true);
  assert.deepEqual(
    result.tasks.map((t) => t.date),
    [
      "",
      "2026-05-01",
      "2026-07-09",
      "2026-07-31",
      "2026-02-28",
      "2026-08-27",
      "2026-07-30",
    ],
  );
  assert.ok(result.issues.some((i) => i.includes("anniversary")));
  assert.ok(result.issues.some((i) => i.includes("180 days")));
});
test("questions about a named party follow the requested direction", () => {
  const a = draft(),
    b = { ...draft("Second LLC", "2022-01-25"), from: "Buyer Ltd" };
  const data = project(base, [a, b], dates);
  assert.equal(
    answer("Who did Vyera transfer the license to?", data, [], []).rows[0].name,
    "Buyer Ltd",
  );
  assert.equal(
    answer("Who held the license before Second?", data, [], []).rows[0]
      .fromName,
    "Buyer Ltd",
  );
  assert.equal(
    answer("Who held the license after Second?", data, [], []).unknown,
    true,
  );
});
