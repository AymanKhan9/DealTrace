import { themedStudy } from "./scorecard";
import template from "../../dealtrace/bench6/scorecard.html?raw";

const [source] = Object.values(
  import.meta.glob<string>("../../results/v6-scorecard.html", {
    query: "?raw",
    import: "default",
    eager: true,
  }),
);

const pct = (v: number) => (v * 100).toFixed(2) + "%";
function load() {
  const literal = source?.match(
    /<script type="application\/json" id="data6">([^<]+)<\/script>/,
  )?.[1];
  if (!literal) return;
  try {
    const data = JSON.parse(literal);
    const { validation: v, test: t, selected } = data;
    if (
      !v.run ||
      v.run !== t.run ||
      v.questions !== 884 ||
      t.questions !== 2091 ||
      !["reader", "combined"].includes(selected)
    )
      return;
    const r = v.arms.graph.readers;
    return {
      reader: pct(r.reader.accuracy),
      linear: pct(r.linear.accuracy),
      product: data.labels[selected],
      status: v.strong_head_gain ? "cleared" : "fell short of",
      diff: (v.ablations.graph.head_vs_linear.macro_f1 * 100).toFixed(2),
      html: template.replace("__DATA6__", () =>
        JSON.stringify(data).replaceAll("<", "\\u003c"),
      ),
    };
  } catch {
    return;
  }
}
const study = load();
export default function V6Results() {
  if (!study) return null;
  return (
    <section className="report" aria-labelledby="v6-title">
      <span className="eyebrow">V6 · Confidentiality review</span>
      <h2 id="v6-title">Did better evidence lead to a better decision?</h2>
      <p>
        The same graph-selected excerpts yielded {study.reader} accuracy with
        the V6 evidence reader and {study.linear} with the supervised V5 reader.
        The {study.diff}-point macro F1 gain {study.status} the preset
        three-point target on 52 fresh validation contracts.
      </p>
      <iframe
        className="v5-scores"
        title="V6 reader and retrieval study"
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        srcDoc={themedStudy(study.html)}
      />
      <details>
        <summary>What the scores mean</summary>
        <p>
          Primary validation excluded all documents used in the earlier pilot
          and smoke run. The test replay is a follow-up on the official
          ContractNLI split after seeing V5 scores. The application uses{" "}
          {study.product}. Every uncertain claim stays in the score.
        </p>
        <p>
          Use the reader comparison to change the classifier while keeping the
          excerpts fixed. Use the retrieval comparison to keep the reader fixed
          instead. Uploads use automatic segmentation, while benchmark claims
          use the released passage boundaries.
        </p>
        <p>
          Run <code>make eval VERSION=v6</code> to reproduce the study and read
          the full report, with class recalls, timings and paired confidence
          intervals.
        </p>
      </details>
    </section>
  );
}
