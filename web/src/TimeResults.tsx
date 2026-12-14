import { useEffect, useState } from "react";

type Score = {
  coverage?: number;
  retrieval_ms?: number;
  exact?: number;
  f1?: number;
  mean_ms?: number;
  api_usd: number;
};
type Pair = {
  delta: number;
  ci95: [number, number];
  wins: number;
  losses: number;
};
type Hit = {
  span: [number, number];
  text: string;
  sources: { kind: string; quote: string }[][];
};
type Example = {
  question: string;
  article: string;
  gold: string[];
  arms: Record<string, { answer: string; hits: Hit[] }>;
};
type Results = {
  coverage_kind?: string;
  questions: number;
  articles: number;
  answerable: number;
  systems: Record<string, Score>;
  coverage_pairs: Record<string, Pair>;
  exact_pairs?: Record<string, Pair>;
  examples?: Record<string, Example>;
};
type State = {
  stage: string;
  encoded: number;
  answered: number;
  retrieved: number;
  validation?: Results;
  test?: Results;
};
const names: Record<string, string> = {
  dense: "Vector",
  hybrid: "Hybrid + reranker",
  date: "Local dates",
  nearby: "Nearby passages",
  shuffled: "Shuffled dates",
  graph: "Timeline graph",
  closed: "Question only",
};
const stages: Record<string, string> = {
  warm: "Indexing training articles",
  training: "Fitting retrieval models",
  database: "Connecting to HydraDB",
  validation: "Validating on held-out articles",
  encoding: "Indexing the official test articles",
  retrieval: "Retrieving official test evidence",
  generation: "Reading evidence with Qwen",
  complete: "Evaluation complete",
  failed: "Run interrupted",
  validated: "Validation complete",
};
const pct = (n?: number) =>
  n === undefined ? "-" : (100 * n).toFixed(2) + "%";
const points = (n: number) => (n > 0 ? "+" : "") + (100 * n).toFixed(2);
function Table({ results: r, title }: { results: Results; title: string }) {
  const answered = !!r.exact_pairs;
  const literal = r.coverage_kind === "literal_answer_presence";
  const pair = (r.exact_pairs ?? r.coverage_pairs).hybrid;
  return (
    <>
      <h3>{title}</h3>
      <p>
        {r.questions.toLocaleString()} questions · {r.articles} articles ·{" "}
        {r.answerable} answerable
      </p>
      <div className="table">
        <table>
          <thead>
            <tr>
              <th>Method</th>
              <th>{literal ? "Answer text present" : "Source coverage"}</th>
              {answered && (
                <>
                  <th>Exact match</th>
                  <th>Token F1</th>
                </>
              )}
              <th>{answered ? "Total" : "Retrieval"} ms</th>
            </tr>
          </thead>
          <tbody>
            {[
              "closed",
              "dense",
              "hybrid",
              "date",
              "nearby",
              "shuffled",
              "graph",
            ].map((a) => {
              const s = r.systems[a];
              return (
                s && (
                  <tr key={a}>
                    <th>{names[a]}</th>
                    <td>{pct(s.coverage)}</td>
                    {answered && (
                      <>
                        <td>{pct(s.exact)}</td>
                        <td>{pct(s.f1)}</td>
                      </>
                    )}
                    <td>{(s.mean_ms ?? s.retrieval_ms)?.toFixed(1)}</td>
                  </tr>
                )
              );
            })}
          </tbody>
        </table>
      </div>
      <p>
        Graph versus hybrid on{" "}
        {answered
          ? "exact answers"
          : literal
            ? "answer-text presence"
            : "source coverage"}{" "}
        · {points(pair.delta)} points (95% interval {points(pair.ci95[0])} to{" "}
        {points(pair.ci95[1])}) · {pair.wins} wins and {pair.losses} losses.
      </p>
      {Object.entries(r.examples ?? {}).map(([winner, ex]) => (
        <details key={winner}>
          <summary>
            {names[winner]} win · {ex.question}
          </summary>
          <p>Accepted answers · {ex.gold.join(" or ") || "Unanswerable"}</p>
          <a
            href={"https://en.wikipedia.org" + ex.article}
            target="_blank"
            rel="noreferrer"
          >
            Article on Wikipedia ↗
          </a>
          {Object.entries(ex.arms).map(([arm, ans]) => (
            <section key={arm}>
              <h4>
                {names[arm]} · {ans.answer || "Abstained"}
              </h4>
              {ans.hits.map((h) => (
                <article key={h.span[0]}>
                  <p>{h.text}</p>
                  <small>Source characters {h.span.join("-")}</small>
                  {h.sources.length > 0 && (
                    <details>
                      <summary>Inspect linked evidence</summary>
                      {h.sources.map((p, i) => (
                        <p key={i}>
                          {p
                            .map(
                              (e) =>
                                e.kind.toLowerCase().replaceAll("_", " ") +
                                " · " +
                                e.quote,
                            )
                            .join(" → ")}
                        </p>
                      ))}
                    </details>
                  )}
                </article>
              ))}
            </section>
          ))}
        </details>
      ))}
    </>
  );
}
export function TimeResults() {
  const [s, set] = useState<State>();
  useEffect(() => {
    const refresh = () =>
      fetch("/api/timeqa")
        .then((res) => (res.ok ? res.json() : undefined))
        .then(set)
        .catch(() => {});
    refresh();
    const timer = setInterval(refresh, 15000);
    return () => clearInterval(timer);
  }, []);
  if (!s?.stage) return null;
  return (
    <section className="report">
      <span className="eyebrow">V4 · Temporal retrieval</span>
      <h2>Who held the role on that date?</h2>
      <p>
        TimeQA · Human Hard. Each method searches the same Wikipedia article for
        up to three excerpts. Validation checks the annotated source location.
        The test release omits locations, so the exploratory retrieval check
        counts any exact occurrence of an answer string. It may refer to a
        different event. Official answer scores use exact match and token F1.
      </p>
      <strong>{stages[s.stage] ?? s.stage}</strong>
      {!s.test?.exact_pairs && (
        <>
          {s.stage === "warm" ? (
            <>
              <progress
                aria-label="Training index"
                max={318}
                value={s.encoded}
              />
              <small>{s.encoded} / 318 training articles indexed</small>
            </>
          ) : s.stage === "encoding" ? (
            <>
              <progress
                aria-label="Test index"
                max={257}
                value={Math.max(0, s.encoded - 318)}
              />
              <small>
                {Math.max(0, s.encoded - 318)} / 257 test articles indexed
              </small>
            </>
          ) : ["generation", "retrieval"].includes(s.stage) ? (
            <>
              <progress
                aria-label="Official test questions"
                value={s.stage === "generation" ? s.answered : s.retrieved}
                max={989}
              />
              <small>
                {s.retrieved} of 989 questions retrieved · {s.answered} answered
              </small>
            </>
          ) : null}
        </>
      )}
      {s.test && (
        <Table
          results={s.test}
          title={
            s.test.exact_pairs
              ? "Official test · Qwen2.5 0.5B"
              : "Official test · Retrieval only"
          }
        />
      )}
      {s.validation && (
        <details>
          <summary>Training split validation</summary>
          <Table results={s.validation} title="Held-out articles" />
        </details>
      )}
      <p>
        All runs use local compute with $0 API fees. Mean query times exclude
        index construction. Graph links describe supporting context and may be
        uncertain.
      </p>
    </section>
  );
}
