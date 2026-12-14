import test from "node:test";
import assert from "node:assert/strict";
import { buildReport } from "../src/scorecard.ts";

function snapshot(questions = 2091, reader = "FLAN-T5-small") {
  const data = {
    n: {
      questions,
      reader,
      arms: { graph: { accuracy: 0.5 }, hybrid: { accuracy: 0.52 } },
      comparisons: {
        nearby: {
          complete: { wins: 7, losses: 2 },
          multi: { wins: 4, losses: 1 },
        },
      },
      untrusted: "</script><script>unwanted()</script>",
    },
    curves: { filtered: [] },
  };
  const json = JSON.stringify(data).replaceAll("<", "\\u003c");
  return (
    '<script>alert(1)</script><script type="application/json" id="data">' +
    json +
    "</script>"
  );
}

test("Benchmark page omits missing, incomplete and secondary snapshots", () => {
  for (const source of [
    undefined,
    "",
    "{}",
    snapshot(136),
    snapshot(2091, "supervised linear"),
  ]) {
    assert.equal(buildReport("template", source), undefined);
  }
});
test("Only aggregate JSON is inserted into the bundled scorecard template", () => {
  const result = buildReport("START__BENCH5_DATA__END", snapshot());
  assert.equal(result.net, 5);
  assert.equal(result.multi, 3);
  assert.equal(result.delta, "-2.00");
  assert.ok(result.html.startsWith("START{"));
  assert.ok(result.html.endsWith("}END"));
  assert.ok(!result.html.includes("<") && !result.html.includes("alert(1)"));
  assert.equal(JSON.parse(result.html.slice(5, -3)).n.questions, 2091);
});
