import { themedStudy } from "./scorecard";
import { buildReport } from "./scorecard";
import template from "../../dealtrace/bench5/scorecard.html?raw";

const [snapshot] = Object.values(
  import.meta.glob<string>("../../results/v5-scorecard.html", {
    query: "?raw",
    import: "default",
    eager: true,
  }),
);

const result = buildReport(template, snapshot);

export default function V5Results() {
  if (!result) return null;
  return (
    <section className="report" aria-labelledby="v5-result-heading">
      <span className="eyebrow">V5 · Contract review</span>
      <h2 id="v5-result-heading">
        Did the reviewer get every supporting clause?
      </h2>
      <p>
        On the official ContractNLI test, V5 found the complete set for{" "}
        {result.net} more claims than trained proximity. The multi-span subset
        accounted for {result.multi} of that gain. With the same FLAN-T5-small
        reader, the answer accuracy difference from untrained hybrid was{" "}
        {Number(result.delta) > 0 ? "+" : ""}
        {result.delta} percentage points.
      </p>
      <iframe
        className="v5-scores"
        title="ContractNLI and simulated approval results"
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        srcDoc={themedStudy(result.html)}
      />
      <details>
        <summary>How to interpret these tests</summary>
        <p>
          All methods search the same contract and select three spans. The
          trained methods learn from the same 423 training contracts. Proximity
          includes nearby spans. The graph adds typed relationships, and
          shuffled links replace their destinations. Comparisons to untrained
          hybrid also reflect access to training labels.
        </p>
        <p>
          The approvals test uses fictional records and a shared verifier. The
          graph routes confirmed facts to review topics. A SQL join with the
          same rules matches the graph. The workload counts automated checks,
          and the production desk also runs an independent safety check.
        </p>
        <p>
          This build includes the verified local snapshot. Run{" "}
          <code>make eval VERSION=v5</code> to reproduce the analysis.
        </p>
      </details>
    </section>
  );
}
