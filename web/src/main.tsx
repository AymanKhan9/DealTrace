import { Brand, Theme, personalHome } from "./Brand";
import { Desk } from "./Desk";
import { Inbox } from "./Inbox";
import { Issues, Closing, EvidenceMap, Ask } from "./Workspace";
import { Simulator } from "./Simulator";
import { initialScenario, type Scenario } from "./plan";
import {
  readRoom,
  isoDate,
  roomKey,
  project,
  hashText,
  type DocumentClaim,
} from "./room";
import {
  lazy,
  Suspense,
  useMemo,
  useRef,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { createRoot } from "react-dom/client";
import {
  FileText,
  Tray,
  Graph,
  Gauge,
  ChatCircleText,
  Flag,
  ArrowsLeftRight,
  ClipboardText,
  ClockCounterClockwise,
  GitBranch,
  Scales,
  ChartBar,
  ArrowUpRight,
  ArrowRight,
  DownloadSimple,
  CheckCircle,
  WarningCircle,
  CalendarBlank,
  CaretRight,
  Key,
  Command,
  ArrowCounterClockwise,
  List,
  X,
  MagnifyingGlass,
  FolderOpen,
  BookOpenText,
  SealCheck,
  Database,
} from "@phosphor-icons/react";
import "@fontsource-variable/dm-sans";
import "@fontsource/source-serif-4/400.css";
import "./style.css";
import { TimeResults } from "./TimeResults";

import { Drafts } from "./Drafts";
import { Changes } from "./Changes";
import { comparisonDates, validDates } from "./changes";
import { ReviewQueue } from "./ReviewQueue";
import {
  buildFindings,
  csv,
  ledgerKey,
  parseLedger,
  record,
  type Case,
  type Params,
  type Step,
  type EventRow,
  type Finding,
  type Draft,
} from "./review";

import "./workspace.css";
const tabs = [
  "Rights timeline",
  "Acquisition review",
  "Clause explorer",
  "Review queue",
  "Evidence changes",
  "Compare drafts",
  "Benchmark",
  "Evidence inbox",
  "Conflicts",
  "Closing readiness",
  "Evidence map",
  "Ask DealTrace",
];
const icons = [
  ClockCounterClockwise,
  Scales,
  GitBranch,
  ClipboardText,
  ArrowsLeftRight,
  FileText,
  ChartBar,
  Tray,
  Flag,
  Gauge,
  Graph,
  ChatCircleText,
];
const docs: Record<string, string> = {
  license: "License agreement",
  assignment: "Assignment agreement",
  filing: "Regnum 8-K",
};
const fmt = (s: string) =>
  new Date(s + "T00:00:00Z").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
const defaultDates = { effective: "2021-12-31", cutoff: "2022-01-07" };
function Link({ url, children }: { url: string; children: ReactNode }) {
  return (
    <a target="_blank" rel="noreferrer" href={url}>
      {children}
      <ArrowUpRight />
    </a>
  );
}
function Path({ steps }: { steps: Step[] }) {
  return (
    <div className="path">
      {steps.map((s, i) => (
        <span key={i}>
          {!i && "§" + s.start} <ArrowRight />{" "}
          {(
            {
              USES_DEFINITION: "Defined in",
              CONTINUES: "Continues in",
              SUBJECT_TO: "Subject to",
              OVERRIDES: "Notwithstanding",
              EXCEPTION_TO: "Exception to",
              SECTION_HEAD: "Section heading",
              REFERENCES: "References",
            } as Record<string, string>
          )[s.kind] ?? s.kind.replaceAll("_", " ").toLowerCase()}{" "}
          §{s.end}
        </span>
      ))}
    </div>
  );
}
function ClauseText({ data, id }: { data: Case; id: string }) {
  const item = data.sections[id];
  if (!item) return <p>Section unavailable. Check the original exhibit.</p>;
  return (
    <article className="paper">
      <div className="bar">
        <span className="eyebrow">Exhibit 10.5 · §{id}</span>
        <Link url={data.urls.license}>View filing</Link>
      </div>
      <h3>{item.label}</h3>
      <Path steps={data.paths[id] || []} />
      <p className="source">
        {item.text
          .split(
            /(\[\*\*\*\]|Section 2\.6|Section 11\.2\(c\)|Change of Control|Competitive Product|exclusive royalty-bearing license|one hundred eighty \(180\) days' written notice)/g,
          )
          .map((t, i) => (i % 2 ? <mark key={i}>{t}</mark> : t))}
      </p>
      <small>
        CUAD text · Characters {item.start.toLocaleString()}-
        {(item.start + item.text.length).toLocaleString()} · SHA-256{" "}
        {data.sha.slice(0, 10)}
      </small>
    </article>
  );
}
function Rights({
  data,
  params,
  compare,
  change,
}: {
  data: Case;
  params: Params;
  change: (p: Params) => void;
  compare: () => void;
}) {
  const [inspect, setInspect] = useState<number | null>(null);
  const [term, setTerm] = useState("2.1");
  useEffect(() => {
    setInspect(null);
    setTerm("2.1");
  }, [data]);
  const i = inspect ?? data.chain.length - 1;
  const event = data.chain[i];
  return (
    <>
      <div className="heading w-hero">
        <div>
          <span className="eyebrow">Rights timeline</span>
          <h1>Who holds the license?</h1>
          <p>US commercialization rights for leronlimab in HIV treatment</p>
        </div>
        <button className="quiet" onClick={compare}>
          <ArrowsLeftRight />
          Compare evidence
        </button>
      </div>
      <div className="dates">
        {(["effective", "cutoff"] as const).map((k, j) => (
          <label key={k}>
            <span>{j ? "Evidence available by" : "Rights effective on"}</span>
            <div>
              <CalendarBlank />
              <input
                type="date"
                aria-label={j ? "Evidence available by" : "Rights effective on"}
                value={params[k]}
                min="2019-12-17"
                max="2100-12-31"
                onChange={(e) => {
                  if (e.target.validity.valid && e.target.value)
                    change({ ...params, [k]: e.target.value });
                }}
              />
            </div>
          </label>
        ))}
        <button
          className="quiet"
          onClick={() =>
            change(
              params.cutoff === params.effective
                ? defaultDates
                : { ...params, cutoff: params.effective },
            )
          }
        >
          <ArrowCounterClockwise />
          {params.cutoff === params.effective ? "Reset dates" : "Use same date"}
        </button>
      </div>
      <section className="chain">
        <div className="bar">
          <span className="eyebrow">
            {data.verified
              ? "Last documented licensee"
              : "Last documented party"}
          </span>
          <span className={"badge " + (!data.verified ? "amber" : "")}>
            {data.verified ? <SealCheck /> : <WarningCircle />}
            {data.verified ? "Assignment on record" : "Review required"}
          </span>
        </div>
        <h2>
          {data.holder ||
            (data.issues?.length
              ? "Unresolved transfer"
              : "No supporting record")}
        </h2>
        <p>
          {data.issues?.length
            ? "The source records need review. The path below shows only the connected transfers."
            : data.chain.at(-1)?.source.startsWith("doc-")
              ? "The last transfer comes from an analyst-confirmed local document. Verify the original before relying on it."
              : data.verified
                ? "The latest transfer in this evidence set took effect on " +
                  fmt(data.chain.at(-1)!.when) +
                  "."
                : data.chain.length === 2
                  ? "Only a later recital supports this transfer. Obtain the 2020 assignment before relying on the date."
                  : data.holder
                    ? "The original grant is visible. Subsequent transfers cannot be verified from this evidence."
                    : "The selected dates exclude the original license."}
        </p>
        <div className="timeline">
          {data.chain.map((e, j) => (
            <button
              aria-pressed={i === j}
              className={i === j ? "chosen" : ""}
              key={e.source + e.dst}
              onClick={() => setInspect(j)}
            >
              <small>{fmt(e.when)}</small>
              <span className="dot" />
              <b>{e.name.split(" ")[0]}</b>
              <span>
                {["Original license", "First assignment", "Second assignment"][
                  j
                ] ?? "Inbox transfer"}
              </span>
            </button>
          ))}
        </div>
      </section>
      {event && (
        <>
          <div className="section-title">
            <h3>Supporting evidence</h3>
            <small>Select a transfer to inspect its source</small>
          </div>
          {i === 0 ? (
            <>
              <div className="chips">
                {["2.1", "1.49", "1.104", "1.70"]
                  .filter((s) => data.sections[s])
                  .map((s) => (
                    <button
                      key={s}
                      className={term === s ? "on" : ""}
                      onClick={() => setTerm(s)}
                    >
                      §{s} {data.sections[s].label}
                    </button>
                  ))}
              </div>
              <ClauseText data={data} id={term} />
            </>
          ) : (
            <section className="papers">
              {[event, ...(i === 2 && data.report ? [data.report] : [])].map(
                (e) => (
                  <article key={e.source} className="paper">
                    <div className="bar">
                      <span className="eyebrow">
                        {e.source === "filing"
                          ? "Reported entry date"
                          : e.source.startsWith("doc-")
                            ? "Inbox effective date"
                            : i === 1
                              ? "Recital date"
                              : "Effective date"}
                      </span>
                      <FileText />
                    </div>
                    <h3>{fmt(e.when)}</h3>
                    <p>{e.note.endsWith(".") ? e.note : e.note + "."}</p>
                    <p>
                      {e.source === "filing"
                        ? "The 8-K describes the license as exclusive for HIV treatment in the United States."
                        : e.source.startsWith("doc-")
                          ? "Analyst-confirmed excerpt · Local source"
                          : i === 1
                            ? "The later exhibit describes this transfer. The 2020 instrument is absent from the room."
                            : "The exhibit specifies that the effective date applies regardless of when the parties signed."}
                    </p>
                    <small>Review note · {e.section}</small>
                    <Link url={data.urls[e.source]}>
                      {docs[e.source] ?? "Inspect inbox document"}
                    </Link>
                  </article>
                ),
              )}
            </section>
          )}
          <p className="foot">
            The demo assumes the January 7 signing date of the 8-K as the room
            entry date for both later documents. The 2020 transfer date comes
            from a recital. Confirm the underlying instrument with counsel.
          </p>
        </>
      )}
    </>
  );
}
const notes: Record<string, string> = {
  "14.6":
    "A change of control counts as an assignment. Check consent, the affiliate and successor exceptions, and written assumption.",
  "1.19":
    "Check the transaction structure, voting threshold and exclusions for affiliates or continuing shareholders.",
  "2.6":
    "If triggered, compare divestiture, cessation within six months, and termination. Check the two 90-day deadlines and the 180-day disposition period separately.",
  "1.27":
    "Part of the definition is missing. Request the unredacted exhibit before classifying the buyer’s product.",
  "11.2":
    "Check the second anniversary of first commercial sale and 180 days’ written notice before relying on this route.",
};
function Acquisition({
  data,
  scenario,
  update,
}: {
  data: Case;
  scenario: Scenario;
  update: (s: Scenario) => void;
}) {
  const [id, pick] = useState(
    data.review.includes("1.27") ? "1.27" : data.review[0],
  );

  return (
    <>
      <span className="eyebrow">
        Hypothetical transaction · Original agreement
      </span>
      <h1>Acquisition of Vyera</h1>
      <p>What if a buyer develops a competing product?</p>
      <div className="warning">
        <WarningCircle size={22} />
        <div>
          <b>Review required</b>
          <p>
            {data.redacted
              ? notes["1.27"]
              : "Unable to verify the competitive product definition."}
          </p>
        </div>
      </div>
      <Simulator
        s={scenario}
        update={update}
        pick={pick}
        url={data.urls.license}
      />
      <div className="split" id="scenario-source">
        <div className="steps">
          {data.review.map((s) => (
            <button
              key={s}
              className={id === s ? "chosen" : ""}
              onClick={() => pick(s)}
            >
              <span>§{s}</span>
              <b>{data.sections[s].label}</b>
              <CaretRight />
            </button>
          ))}
          <p>{notes[id]}</p>
        </div>
        <ClauseText data={data} id={id} />
      </div>
    </>
  );
}
type Hit = {
  facts: { quote: string; kind: string; start: number }[];
  section: string;
  start: number;
  path: Step[];
  text: string;
};
function Explorer({
  data,
  track,
  testEdit,
  items,
}: {
  data: Case;
  track: (id: string) => void;
  testEdit: (id: string) => void;
  items: Finding[];
}) {
  const [query, set] = useState(""),
    [id, pick] = useState("14.6"),
    [file, choose] = useState<File>(),
    [section, number] = useState(""),
    [hits, show] = useState<Hit[]>([]),
    [status, notify] = useState("");
  async function upload() {
    if (!file) return;
    notify("Building graph…");
    show([]);
    try {
      if (file.size > 250000) throw Error("Choose a text file under 250 KB.");
      const r = await fetch("/api/trace", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ section, text: await file.text() }),
      });
      const d = await r.json();
      if (!r.ok)
        throw Error(
          typeof d.detail === "string"
            ? d.detail
            : "Check your file and section number.",
        );
      show(d);
      notify(d.length + " passages within two hops");
    } catch (e) {
      notify(String(e));
    }
  }
  return (
    <>
      <span className="eyebrow">Clause explorer</span>
      <h1>License agreement</h1>
      <p>Search the numbered sections of Exhibit 10.5.</p>
      {data.graph_store?.store !== "ship" && (
        <details>
          <summary>Trace another public contract</summary>
          <p>
            Choose a public .txt file with numbered headings. The text stays in
            the local HydraDB store. The demo timeline stays separate.
          </p>
          <div className="upload">
            <input
              type="file"
              accept=".txt"
              onChange={(e) => {
                choose(e.target.files?.[0]);
                show([]);
                notify("");
              }}
            />
            <input
              placeholder="Section e.g. 14.6"
              aria-label="Section number"
              value={section}
              onChange={(e) => number(e.target.value)}
            />
            <button
              className="primary"
              disabled={!file || !section || status.includes("…")}
              onClick={upload}
            >
              Trace links
            </button>
          </div>
          <p role="status">{status}</p>
          {hits.map((h) => (
            <article className="paper" key={h.start}>
              <b>
                §{h.section} · Character {h.start}
              </b>
              <Path steps={h.path} />
              {h.path.map((edge, i) => (
                <small key={i} className="trace-quote">
                  §{edge.start} · “{edge.quote}”
                </small>
              ))}
              <p className="source">{h.text}</p>
              {!!h.facts.length && (
                <details>
                  <summary>
                    Inspect {h.facts.length} extracted{" "}
                    {h.facts.length === 1 ? "mention" : "mentions"}
                  </summary>
                  {h.facts.map((fact, i) => (
                    <p key={i}>
                      <strong>
                        {fact.kind.toLowerCase().replaceAll("_", " ")} ·{" "}
                        {fact.start}
                      </strong>{" "}
                      “{fact.quote}”
                    </p>
                  ))}
                </details>
              )}
            </article>
          ))}
        </details>
      )}
      <div className="split">
        <div>
          <label className="search">
            <MagnifyingGlass />
            <input
              type="search"
              placeholder="Find a clause"
              aria-label="Find a clause"
              value={query}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          <div className="steps scroll">
            {Object.entries(data.sections)
              .sort((a, b) => a[1].start - b[1].start)
              .filter(([s, p]) =>
                (s + " " + p.text).toLowerCase().includes(query.toLowerCase()),
              )
              .map(([s, p]) => (
                <button
                  key={s}
                  className={id === s ? "chosen" : ""}
                  onClick={() => pick(s)}
                >
                  <span>§{s}</span>
                  <b>{p.label}</b>
                  <CaretRight />
                </button>
              ))}
            <small className="no-results">No matching clauses</small>
          </div>
        </div>
        <div style={{ minWidth: 0 }}>
          <ClauseText data={data} id={id} />
          <button className="review-shortcut" onClick={() => testEdit(id)}>
            <ArrowsLeftRight />
            Test a change to §{id}
            <ArrowRight />
          </button>
          <button className="review-shortcut" onClick={() => track(id)}>
            <ClipboardText />
            {items.some((i) => i.id === id)
              ? "Open in review queue"
              : "Add to review queue"}
            <ArrowRight />
          </button>
        </div>
      </div>
    </>
  );
}
type Report = {
  run: { contracts: number; arms: string[] };
  questions: number;
  systems?: Record<string, Record<string, number>>;
  paired?: Record<
    string,
    { wins: number; losses: number; delta: number; interval95: number[] }
  >;
  evidence_gate?: boolean;
  stage?: string;
  training?: number | null;
  index_ms?: number;
  graph_ms?: number;
  llm?: {
    target: number;
    questions: number;
    systems?: Record<string, Record<string, number>>;
  };
};
type Trial = {
  category: string;
  contract: string;
  gold: { text: string; answer_start: number }[];
  arms: Record<
    string,
    {
      hits: {
        passage: string;
        start: number;
        probability: number;
        path: {
          kind: string;
          src: string;
          dst: string;
          quote?: string;
          evidence?: number[];
        }[];
        snippets?: {
          text: string;
          answer_start: number;
          probability: number;
        }[];
      }[];
    }
  >;
};
function nodeName(id: string) {
  return id.includes(":p")
    ? "character " + id.split(":p")[1]
    : id.split(":")[0];
}
function Examples({ split }: { split: string }) {
  const [rows, populate] = useState<Record<string, Trial>>({});
  const [arm, setArm] = useState("graph");
  const [sample, select] = useState("graph");
  useEffect(() => {
    fetch("/api/examples/" + split)
      .then((r) => (r.ok ? r.json() : {}))
      .then((d) => {
        populate(d);
        select(Object.keys(d)[0]);
      });
  }, [split]);
  const row = rows[sample];
  const joint = split.startsWith("v3-");
  if (!row) return null;
  return (
    <details>
      <summary>Compare retrieved evidence</summary>
      <p>
        First coverage differences in dataset order between graph and{" "}
        {joint || split.startsWith("v2-")
          ? "the section and proximity control"
          : "dense retrieval"}
        .
        {split.startsWith("v2-") &&
          " Links show the strongest connected evidence. They do not establish why the model chose a passage."}
        {joint &&
          " A path shows a connection to an earlier selection. The score is the shared reader confidence."}
      </p>
      <div className="chips">
        {Object.keys(rows).map((key) => (
          <button
            key={key}
            className={key === sample ? "on" : ""}
            onClick={() => select(key)}
          >
            {key === "graph"
              ? "Graph found all spans"
              : key === "neighbors"
                ? "Proximity found all spans"
                : "Dense found all spans"}
          </button>
        ))}
      </div>
      <b>{row.category}</b>
      <p className="contractname">{row.contract}</p>
      <span className="eyebrow">Gold evidence</span>
      {row.gold.map((g, i) => (
        <p key={i} className="contractname">
          <strong>{g.answer_start} · </strong>
          {g.text}
        </p>
      ))}
      <div className="chips">
        {Object.keys(row.arms).map((key) => (
          <button
            key={key}
            className={key === arm ? "on" : ""}
            onClick={() => setArm(key)}
          >
            {key.replaceAll("_", " ")}
          </button>
        ))}
      </div>
      {row.arms[arm].hits.map((h) => (
        <div key={h.start}>
          <small>
            Character {h.start} · Score {h.probability.toFixed(3)} ·{" "}
            {h.path.length
              ? split.startsWith("v2-")
                ? "Strongest linked evidence"
                : joint
                  ? "Linked to an earlier passage"
                  : "Graph path"
              : arm === "shuffled"
                ? "Shuffled control"
                : joint && !["dense", "hybrid"].includes(arm)
                  ? "Joint selection"
                  : "Direct retrieval"}
          </small>
          {h.path.map((e, i) => (
            <small key={i} className="trace-quote">
              {nodeName(e.src)} → {e.kind.toLowerCase().replaceAll("_", " ")} →{" "}
              {nodeName(e.dst)}
              {e.quote && (
                <>
                  {" "}
                  · {e.evidence?.[0]} “{e.quote}”
                </>
              )}
            </small>
          ))}
          <p className="contractname">{h.passage}</p>
          {h.snippets && (
            <details>
              <summary>Predicted spans ({h.snippets.length})</summary>
              {h.snippets.map((piece, i) => (
                <p className="contractname" key={i}>
                  <strong>
                    {piece.answer_start} · {piece.probability.toFixed(3)}
                  </strong>{" "}
                  {piece.text}
                </p>
              ))}
            </details>
          )}
        </div>
      ))}
    </details>
  );
}

const titles: Record<string, string> = {
  "v3-dev": "V3 · Held-out validation",
  "v3-test": "V3 · Follow-up on the official split",
  "v2-dev": "V2 · Held-out validation",
  "v2-test": "V2 · Official test split",
  dev: "V1 · Development split",
  test: "V1 · Official test split",
};
const pp = (d: number) => (d > 0 ? "+" : "") + (100 * d).toFixed(2);
function Paired({ r }: { r: Report }) {
  if (!r.paired) return null;
  return (
    <div className="paired">
      <b>
        {r.evidence_gate
          ? "Graph passed the evidence criteria"
          : "Graph advantage remains unproven"}
      </b>
      <p>
        Change in complete coverage with graph features, in percentage points.
        Intervals resample whole contracts 2,000 times.
      </p>
      <div className="table">
        <table>
          <thead>
            <tr>
              <th>Graph vs.</th>
              <th>Wins</th>
              <th>Losses</th>
              <th>Change</th>
              <th>95% interval</th>
            </tr>
          </thead>
          <tbody>
            {Object.entries(r.paired)
              .filter(([, m]) => m.interval95)
              .map(([key, m]) => (
                <tr key={key}>
                  <th>{key === "neighbors" ? "Section + proximity" : key}</th>
                  <td>{m.wins}</td>
                  <td>{m.losses}</td>
                  <td>{pp(m.delta)}</td>
                  <td>{m.interval95.map(pp).join(" to ")}</td>
                </tr>
              ))}
          </tbody>
        </table>
      </div>
      <details>
        <summary>What counts as a win?</summary>
        <p>
          Graph must gain at least 3 points over the section and proximity
          control and beat shuffled links on coverage, with both intervals above
          zero, and preserve multi-span coverage and AUPR against proximity.
          {r.run.arms.includes("bundle") &&
            " V3 also requires gains of 3 points over both hybrid and the text bundle, and 5 over dense with positive lower bounds."}
        </p>
      </details>
    </div>
  );
}
function Generative({ llm }: { llm: NonNullable<Report["llm"]> }) {
  return (
    <div className="paired">
      <b>
        Qwen2.5 0.5B ·{" "}
        {llm.target === 4182 ? "Full test split" : "Separate stratified sample"}
      </b>
      <p>
        {llm.questions} of {llm.target} questions · Same prompt and decoding for
        each retriever. Generation time is included.
      </p>
      {llm.systems ? (
        <div className="table">
          <table>
            <thead>
              <tr>
                <th>Retriever</th>
                <th>Accuracy</th>
                <th>Balanced</th>
                <th>Mean tokens in</th>
                <th>Mean time</th>
              </tr>
            </thead>
            <tbody>
              {Object.entries(llm.systems).map(([k, m]) => (
                <tr key={k}>
                  <th>{k}</th>
                  <td>{(m.accuracy * 100).toFixed(1)}%</td>
                  <td>{(m.balanced_accuracy * 100).toFixed(1)}%</td>
                  <td>{Math.round(m.mean_prompt_tokens)}</td>
                  <td>{(m.mean_ms / 1000).toFixed(2)} s</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <progress max={llm.target} value={llm.questions} />
      )}
    </div>
  );
}
const Nda = lazy(() => import("./Nda"));
const V6Results = lazy(() => import("./V6Results"));
const V5Results = lazy(() => import("./V5Results"));

function Benchmark() {
  const [reports, set] = useState<Record<string, Report>>({});
  useEffect(() => {
    const load = () =>
      fetch("/api/results")
        .then((r) => r.json())
        .then(set);
    load();
    const timer = setInterval(load, 10000);
    return () => clearInterval(timer);
  }, []);
  return (
    <>
      <Suspense fallback={null}>
        <V6Results />
        <V5Results />
      </Suspense>
      <TimeResults />
      <span className="eyebrow">Evidence retrieval</span>
      <h1>CUAD benchmark</h1>
      <p>
        Clause extraction across 41 categories. This test does not score
        ownership history.
      </p>
      {!Object.keys(reports).length && (
        <p>Run make dev-eval to generate local results.</p>
      )}
      {Object.entries(reports).map(([split, r]) => (
        <section key={split} className="report">
          <h3>{titles[split]}</h3>
          <p>
            {r.questions.toLocaleString()} of{" "}
            {(r.run.contracts * 41).toLocaleString()} questions ·{" "}
            {r.run.contracts} contracts
          </p>
          {split.startsWith("v2-") && (
            <p>
              Dense selects five passages and uses the hybrid scorer. Hybrid,
              proximity, shuffled and graph rerank the same shortlist of up to
              24 passages. Each receives at most 4,000 characters.
            </p>
          )}
          {split.startsWith("v3-") && (
            <p>
              V3 keeps the best hybrid passage and selects up to four more
              together. Bundle uses text similarity, proximity adds section and
              distance, and graph adds typed connections. Shuffled reassigns
              those connections. All learned systems share the same anchor and
              confidence, so clause presence is fixed. Compare coverage and
              AUPR.
            </p>
          )}
          {split === "v3-test" && (
            <p>
              Follow-up experiment after the V2 aggregate results were known.
            </p>
          )}
          {r.stage === "failed" && (
            <p role="alert">
              Run paused after an error. Check the overnight log.
            </p>
          )}
          {r.systems ? (
            <>
              {split === "dev" && !r.run.arms.includes("no_continuations") && (
                <p>
                  Exploratory pilot. Candidate pool sizes differed between
                  retrievers. The revised run equalizes reranking budgets.
                </p>
              )}
              <div className="table">
                <table>
                  <thead>
                    <tr>
                      {[
                        "Retriever",
                        "Accuracy",
                        "Balanced",
                        "Coverage",
                        "Multi-span",
                        "AUPR",
                        "P@80",
                        "p50",
                        "p95",
                      ].map((t) => (
                        <th key={t}>{t}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(r.systems).map(([key, m]) => (
                      <tr key={key}>
                        <th>{key.replaceAll("_", " ")}</th>
                        {[
                          "accuracy",
                          "balanced_accuracy",
                          "complete",
                          "multi",
                          "aupr",
                          "p80",
                        ].map((k) => (
                          <td key={k}>{(m[k] * 100).toFixed(1)}%</td>
                        ))}
                        <td>{Math.round(m.p50_ms)} ms</td>
                        <td>{Math.round(m.p95_ms)} ms</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {split === "v2-dev" && r.stage === "waiting-for-v1" && (
                <p>
                  Validation complete. The official run will begin when V1
                  finishes.
                </p>
              )}
              <Paired r={r} />
              {r.llm && <Generative llm={r.llm} />}
              {(split.startsWith("v2-") || split.startsWith("v3-")) && (
                <details>
                  <summary>Indexing and context sizes</summary>
                  <p>
                    {split.endsWith("-dev")
                      ? "Development may reuse cached vectors and graph edges."
                      : "Live indexing with a fresh graph namespace."}{" "}
                    Text index {((r.index_ms ?? 0) / 1000).toFixed(1)} s · graph{" "}
                    {((r.graph_ms ?? 0) / 1000).toFixed(1)} s. Mean characters
                    per question across selected passages
                  </p>
                  <p>
                    {Object.entries(r.systems)
                      .map(([k, m]) => k + " " + Math.round(m.mean_chars))
                      .join(" · ")}
                  </p>
                </details>
              )}
              <Examples split={split} />
            </>
          ) : (
            <>
              {r.stage === "validation" && !r.questions ? (
                <>
                  <p>
                    Fitting rankers and calibrating thresholds on separate
                    contracts
                    {r.training != null && (
                      <> · {r.training} of 112 processed</>
                    )}
                    .
                  </p>
                  <progress
                    aria-label="Ranker preparation"
                    value={r.training || undefined}
                    max={112}
                  />
                </>
              ) : (
                <progress
                  aria-label="Questions processed"
                  value={r.questions}
                  max={r.run.contracts * 41}
                />
              )}
            </>
          )}
        </section>
      ))}
      <p className="foot">
        Coverage requires every annotated character in a positive question to
        appear in the selected passages. Accuracy measures clause presence. Each
        version uses a shared extractive reader and a five-passage limit. V2 and
        V3 use MiniLM for retrieval and trained linear models for scoring. Qwen
        results appear separately. External API cost is $0 per question. Local
        compute is excluded.
      </p>
    </>
  );
}
const deadlines: Record<string, string> = {
  "2.6":
    "90 days from closing to agree divestiture, 90 days from agreement to complete, or six months from closing for cessation. Check the 180-day disposition period.",
  "11.2":
    "After second anniversary of first commercial sale, with 180 days written notice.",
};
function download(data: Case, p: Params, approved: boolean, items: Finding[]) {
  const rows = [
    [
      "Review",
      "Rights effective",
      "Evidence cutoff",
      "Event date",
      "Party",
      "Trigger",
      "Finding or action",
      "Deadline basis",
      "Source",
      "URL",
      "Owner",
      "Review by",
      "Review note",
      "Last saved",
      "Tracks licensee",
      "Previous licensee",
      "Change",
      "Reference path",
      "License SHA-256",
      "Previous effective date",
      "Previous cutoff",
      "Last decision",
      "Added records",
      "Excluded record count",
    ],
    ...data.chain
      .concat(data.extra ?? [], data.report ? [data.report] : [])
      .map((e, i) => [
        data.issues?.some((v) =>
          v.rows.some((r) => r.dst === e.dst && r.source === e.source),
        )
          ? "Check disputed claim"
          : e.section === "Third recital"
            ? "Verify 2020 instrument"
            : approved
              ? "Reviewed"
              : "Pending",
        p.effective,
        p.cutoff,
        e.when,
        e.source === "filing" ? "Regnum Corp." : e.name,
        e.source === "license"
          ? "Grant"
          : e.source === "filing"
            ? "Reported entry"
            : e.partial
              ? "Partial scope"
              : "Assignment",
        e.note,
        "",
        e.section,
        data.urls[e.source],
      ]),
    ...items.map((f) => [
      f.status,
      p.effective,
      p.cutoff,
      "",
      f.trackHolder ? data.holder || "Unknown" : "",
      f.id === "2.1"
        ? "Licensee review"
        : data.review.includes(f.id)
          ? "Hypothetical acquisition"
          : "Clause review",
      notes[f.id] || f.title,
      deadlines[f.id] || "",
      "§" + f.id,
      data.urls.license,
      f.prior?.owner || "",
      f.prior?.due || "",
      f.prior?.note || "",
      f.prior?.timestamp || "",
      f.trackHolder ? "Yes" : "No",
      f.trackHolder ? f.prior?.holder || "" : "",
      f.chainChanged
        ? "Licensee evidence changed"
        : f.sourceChanged
          ? "Clause changed"
          : "",
      [...(data.paths[f.id] ?? []).map((e) => e.start), f.id].join(" → "),
      data.sha,
      f.prior?.effective || "",
      f.prior?.cutoff || "",
      f.prior?.decision || "",
      f.additions
        .map((e) => e.when + " · " + e.section + " · " + data.urls[e.source])
        .join("\n"),
      String(f.exclusions),
    ]),
  ];
  const output = csv(
    rows.map((row) => row.concat(Array(rows[0].length - row.length).fill(""))),
  );
  const a = document.createElement("a");
  a.href = URL.createObjectURL(
    new Blob(["\ufeff" + output], { type: "text/csv;charset=utf-8" }),
  );
  a.download = "DealTrace-" + p.effective + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 2000);
}
const query = new URLSearchParams(window.location.search);
const views = [
  "timeline",
  "acquisition",
  "clauses",
  "reviews",
  "evidence",
  "drafts",
  "benchmark",
  "inbox",
  "conflicts",
  "closing",
  "map",
  "ask",
];
const initialPage = Math.max(0, views.indexOf(query.get("view") ?? ""));
const requestedDates = {
  effective: query.get("effective") ?? "",
  baseline: query.get("baseline") ?? "",
  cutoff: query.get("cutoff") ?? "",
};
function Jump({ go }: { go: (i: number) => void }) {
  const modal = useRef<HTMLDialogElement>(null);
  const [search, update] = useState("");
  const matches = tabs.flatMap((t, i) =>
    t.toLowerCase().includes(search.trim().toLowerCase()) ? [i] : [],
  );
  function open() {
    if (
      !document.querySelector("dialog[open]") &&
      modal.current?.parentElement?.getClientRects().length
    )
      modal.current?.showModal();
  }
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        open();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  return (
    <>
      <button className="w-search" onClick={open} aria-haspopup="dialog">
        <MagnifyingGlass />
        Find a tool
        <kbd>{/Mac/.test(navigator.platform) ? <Command /> : "Ctrl "}K</kbd>
      </button>
      <dialog
        ref={modal}
        className="w-palette"
        aria-label="Find a tool"
        onClose={() => update("")}
      >
        <div>
          <MagnifyingGlass />
          <input
            type="search"
            aria-label="Search case tools"
            placeholder="Search case tools"
            value={search}
            onChange={(e) => update(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && matches.length) {
                modal.current?.close();
                go(matches[0]);
              }
            }}
          />
          <button
            onClick={() => modal.current?.close()}
            aria-label="Close search"
          >
            <X />
          </button>
        </div>
        {matches.map((i) => {
          const Icon = icons[i];
          return (
            <button
              key={i}
              onClick={() => {
                modal.current?.close();
                go(i);
              }}
            >
              <Icon />
              {tabs[i]} <ArrowRight />
            </button>
          );
        })}
        {!matches.length && <p>No matching tools. Try “timeline” or “map”.</p>}
      </dialog>
    </>
  );
}
function App() {
  const [page, go] = useState(initialPage as number),
    [open, toggle] = useState(false),
    [params, change] = useState(() => {
      try {
        const saved = JSON.parse(
          sessionStorage.getItem("dealtrace:dates") ?? "null",
        );
        if (saved && isoDate(saved.effective) && isoDate(saved.cutoff))
          return {
            effective: String(saved.effective),
            cutoff: String(saved.cutoff),
          };
      } catch {}
      return defaultDates;
    }),
    [full, load] = useState<Case>(),
    [error, fail] = useState(false);
  const [scenario, updateScenario] = useState(initialScenario);
  const [room, setRoom] = useState(() => {
    try {
      const raw = localStorage.getItem(roomKey);
      return { raw, docs: readRoom(raw), broken: false };
    } catch {
      return { raw: null, docs: [] as DocumentClaim[], broken: true };
    }
  });
  useEffect(() => {
    try {
      sessionStorage.setItem("dealtrace:dates", JSON.stringify(params));
    } catch {}
  }, [params]);
  const [roomError, setRoomError] = useState("");
  const data = useMemo(
    () => (full ? project(full, room.docs, params) : undefined),
    [full, room.docs, params],
  );
  const sourceNames = {
    ...docs,
    ...Object.fromEntries(
      room.docs.map((d) => [
        d.id,
        (d.example ? "Illustrative · " : "") + d.title,
      ]),
    ),
  };
  function saveRoom(next: DocumentClaim[]) {
    try {
      if (room.broken || localStorage.getItem(roomKey) !== room.raw)
        throw Error();
      const raw = JSON.stringify(next);
      readRoom(raw);
      localStorage.setItem(roomKey, raw);
      setRoom({ raw, docs: next, broken: false });
      setRoomError("");
      return true;
    } catch {
      setRoomError(
        "Could not save. Check storage space and reload to read changes from other tabs.",
      );
      return false;
    }
  }
  const [windowDates, setWindowDates] = useState(() =>
    validDates(requestedDates) ? requestedDates : comparisonDates(defaultDates),
  );
  const [busy, setBusy] = useState(false);
  const [section, pick] = useState("");
  const [revision, refresh] = useState(0);
  const [selected, select] = useState("2.1");
  const [drafts, edit] = useState<Record<string, Draft>>({});
  const draftId = (id: string) =>
    [params.effective, params.cutoff, id].join("|");
  const setDraft = (id: string, next?: Draft) => {
    notify("");
    edit((prev) => {
      const copy = { ...prev };
      if (next) copy[draftId(id)] = next;
      else delete copy[draftId(id)];
      return copy;
    });
  };
  const [notice, notify] = useState("");
  const [storageError, storageFail] = useState("");
  const [stored, update] = useState(() => {
    try {
      const raw = localStorage.getItem(ledgerKey);
      return { raw, ledger: parseLedger(raw), broken: false };
    } catch {
      return { raw: null, ledger: parseLedger(null), broken: true };
    }
  });
  const items = data ? buildFindings(data, stored.ledger) : [];
  const rechecks = items.filter((f) => f.status === "Recheck");
  function persist(next: typeof stored.ledger) {
    try {
      if (stored.broken || localStorage.getItem(ledgerKey) !== stored.raw) {
        storageFail(
          "Review records changed or could not be read. Reload before saving to avoid overwriting them.",
        );
        return false;
      }
      const raw = JSON.stringify(next);
      localStorage.setItem(ledgerKey, raw);
      update({ raw, ledger: next, broken: false });
      storageFail("");
      return true;
    } catch {
      storageFail(
        "Could not save this review. Check browser storage and try again.",
      );
      return false;
    }
  }
  function save(item: Finding, draft: Draft) {
    if (!data || busy) return false;
    if (!persist(record(stored.ledger, item, draft, data, params)))
      return false;
    setDraft(item.id);
    notify("Saved §" + item.id + " · " + draft.decision);
    return true;
  }
  function track(id: string) {
    if (
      !items.some((f) => f.id === id) &&
      !persist({ ...stored.ledger, [id]: [] })
    )
      return;
    select(id);
    nav(3);
  }
  const [review, mark] = useState(() => {
    try {
      const token = localStorage.getItem("rightsReview");
      return token && Array.isArray(JSON.parse(token)?.[1]) ? token : "";
    } catch {
      return "";
    }
  });
  useEffect(() => {
    const c = new AbortController();
    setBusy(true);
    fail(false);
    fetch("/api/case", { signal: c.signal })
      .then((r) => {
        if (!r.ok) throw Error();
        return r.json();
      })
      .then(async (d) => {
        if (!c.signal.aborted) {
          for (const doc of room.docs)
            if (doc.id !== "doc-" + (await hashText(doc.text))) {
              setRoom({ raw: null, docs: [], broken: true });
              break;
            }
          load(d);
          setBusy(false);
        }
      })
      .catch(() => {
        if (!c.signal.aborted) fail(true);
      });
    return () => c.abort();
  }, []);
  const token = JSON.stringify([
    params,
    data?.chain,
    data?.report,
    data?.sha,
    ...(data?.extra ?? []),
  ]);
  const ship = full?.graph_store?.store === "ship" ? full.graph_store : null;
  const reviewed = token === review;
  const previous: EventRow[] = review ? JSON.parse(review)[1] : [];
  const prior = previous.at(-1)?.name;
  const changed = prior && data?.chain.at(-1)?.predecessors.includes(prior);
  const workspace =
    data && full
      ? {
          data,
          full,
          documents: room.docs,
          dates: params,
          change,
          items,
          scenario,
          ledger: stored.ledger,
          unavailable: stored.broken,
          go: nav,
          track,
        }
      : undefined;
  function nav(i: number) {
    if (i === 4 && (page === 0 || page === 7 || page === 9))
      setWindowDates(comparisonDates(params));
    notify("");
    go(i);
    if (i !== page) history.replaceState(null, "", "?view=" + views[i]);
    toggle(false);
    window.scrollTo(0, 0);
  }
  return (
    <div className="app">
      <aside className={open ? "open" : ""}>
        <div className="brand">
          <Brand />
          <button aria-label="Close menu" onClick={() => toggle(false)}>
            <X />
          </button>
        </div>
        <Jump go={nav} />
        <div className="matter">
          <FolderOpen />
          <div>
            <b>CytoDyn</b>
            <small>Licensing diligence</small>
          </div>
        </div>
        <nav aria-label="Case tools">
          {[[0, 10, 2, 11, 1], [3, 7, 4, 5, 8, 9], [6]].map((group, j) => (
            <div key={j} className="w-group">
              <span className="eyebrow">
                {["Explore", "Diligence", "Performance"][j]}
              </span>
              {group.map((i) => {
                const t = tabs[i];
                const Icon = icons[i];
                return (
                  <button
                    key={t}
                    aria-current={page === i ? "page" : undefined}
                    className={page === i ? "active" : ""}
                    onClick={() => nav(i)}
                  >
                    <Icon />
                    {t}
                    {i === 8 && !!data?.issues.length && (
                      <span className="count">{data.issues.length}</span>
                    )}
                    {i === 3 && rechecks.length > 0 && (
                      <span
                        className="count"
                        aria-label={rechecks.length + " to recheck"}
                      >
                        {rechecks.length}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="files">
          <span className="eyebrow">Source documents</span>
          {data &&
            Object.entries(docs).map(([k, v]) => (
              <Link url={data.urls[k]} key={k}>
                <FileText />
                {v}
              </Link>
            ))}
        </div>
        {full && !ship && (
          <div className="w-launch">
            <a className="d-launch" href="?view=desk">
              <Scales />
              Rights review
              <ArrowUpRight />
            </a>
            <a className="d-launch" href="?view=nda">
              <FileText />
              NDA review
              <ArrowUpRight />
            </a>
            <a className="d-launch" href={personalHome() + "#hydradb"}>
              <Key />
              HydraDB settings
              <ArrowUpRight />
            </a>
          </div>
        )}
        <div className="db">
          <Database />
          {ship ? "HydraDB Ship" : "Local HydraDB"}{" "}
          <small>{ship ? "Read only" : "SelfGraph"}</small>
        </div>
      </aside>
      {open && (
        <button
          className="shade"
          aria-label="Dismiss"
          onClick={() => toggle(false)}
        />
      )}
      <main>
        <header>
          <button
            className="mobile"
            aria-label="Menu"
            onClick={() => toggle(true)}
          >
            <List />
          </button>
          <BookOpenText />
          <span>CytoDyn</span>
          <CaretRight />
          <b>{tabs[page]}</b>
          <div className="w-tools">
            {full && !ship && (
              <a href="?view=nda" className="w-nda">
                <FileText />
                NDA review
              </a>
            )}
            <Theme />
            {page < 7 && page !== 4 && page !== 5 && (
              <button
                className="primary"
                disabled={!data || busy || error}
                onClick={() => data && download(data, params, reviewed, items)}
              >
                <DownloadSimple />
                Export CSV
              </button>
            )}
          </div>
        </header>
        <div className="content">
          {ship && (
            <details className="review-notice ship-store">
              <summary>
                HydraDB Ship · {ship.nodes} nodes · {ship.edges} links ·{" "}
                {ship.two_hop_paths} two-hop paths verified
              </summary>
              <p>
                DealTrace read the public graph at startup and checked its paths
                and sources against SelfGraph. The full agreement stays local.
                Inbox edits and review notes stay in this browser.
              </p>
              <span>Read-only collection </span>
              <code>{ship.collection}</code>
            </details>
          )}
          {(room.broken || roomError) && (
            <p className="review-notice" role="alert">
              {roomError ||
                "Inbox records unavailable. Only the original case is shown. Inbox writes are disabled."}
            </p>
          )}
          {!!data?.all.some((e) =>
            room.docs.some((d) => d.id === e.source && d.example),
          ) && (
            <p className="demo-flag">
              Fictional example included in this snapshot.{" "}
              <button onClick={() => nav(7)}>
                Manage sources <ArrowRight />
              </button>
            </p>
          )}
          {page !== 8 && page !== 7 && !!data?.issues.length && (
            <button className="conflict-link" onClick={() => nav(8)}>
              <WarningCircle />
              {data.issues.length} transfer checks need review <ArrowRight />
            </button>
          )}
          {(storageError || stored.broken) && (
            <p role="alert" className="review-notice">
              {storageError ||
                "Review history is unavailable. Saving is disabled to preserve existing records."}
            </p>
          )}
          {notice && !storageError && (
            <p className="review-notice" role="status">
              {notice}
            </p>
          )}
          {error ? (
            <p role="alert">
              Could not load the case. Check the API and reload.
            </p>
          ) : !data ? (
            <div className="w-loading" role="status">
              Reading the graph…
              <span />
              <span />
              <span />
            </div>
          ) : page === 0 ? (
            <>
              <Rights
                data={data}
                params={params}
                change={change}
                compare={() => nav(4)}
              />
              <div className="snapshot-links">
                <button
                  className="review-shortcut"
                  onClick={() => {
                    select(rechecks[0]?.id ?? "2.1");
                    nav(3);
                  }}
                >
                  <ClipboardText />
                  {rechecks.length ? rechecks.length + " to recheck · " : ""}
                  Open review queue <ArrowRight />
                </button>
              </div>
              {changed && (
                <div className="warning">
                  <WarningCircle />
                  <span>
                    The reviewed licensee was {prior}. The assignment path now
                    leads to {data.holder}. Recheck obligations that depended on
                    the prior licensee.
                  </span>
                </div>
              )}
              <div className="approval">
                <span>
                  {reviewed
                    ? "This snapshot is marked reviewed."
                    : review
                      ? "The evidence or dates changed. Review this snapshot again."
                      : "Review applies to this rights snapshot only."}
                </span>
                <button
                  className="quiet"
                  disabled={
                    busy ||
                    (!reviewed && (!data.holder || !!data.issues.length))
                  }
                  onClick={() => {
                    const val = reviewed ? "" : token;
                    try {
                      localStorage.setItem("rightsReview", val);
                      mark(val);
                    } catch {
                      storageFail(
                        "Could not save this snapshot. Check browser storage.",
                      );
                    }
                  }}
                >
                  <CheckCircle />
                  {reviewed ? "Undo review" : "Mark reviewed"}
                </button>
              </div>
            </>
          ) : page === 1 ? (
            <Acquisition
              data={data}
              scenario={scenario}
              update={updateScenario}
            />
          ) : page === 2 ? (
            <Explorer
              data={data}
              track={track}
              items={items}
              testEdit={(id) => {
                pick(id);
                refresh((v) => v + 1);
                nav(5);
              }}
            />
          ) : page === 3 ? (
            <ReviewQueue
              data={data}
              dates={params}
              items={items}
              draftFor={(id) => drafts[draftId(id)]}
              setDraft={setDraft}
              selected={selected}
              select={(id) => {
                notify("");
                select(id);
              }}
              save={save}
              busy={busy || stored.broken}
              openTimeline={() => nav(0)}
              descriptions={notes}
              deadlines={deadlines}
            />
          ) : page === 4 ? (
            <Changes
              dates={windowDates}
              setDates={setWindowDates}
              ledger={stored.ledger}
              unavailable={stored.broken}
              docs={sourceNames}
              full={full!}
              documents={room.docs}
              notes={notes}
              open={(p, id) => {
                change(p);
                if (id) select(id);
                nav(id ? 3 : 0);
              }}
            />
          ) : page === 6 ? (
            <Benchmark />
          ) : page === 8 ? (
            <Issues {...workspace!} />
          ) : page === 9 ? (
            <Closing {...workspace!} />
          ) : page === 10 ? (
            <EvidenceMap {...workspace!} />
          ) : page === 11 ? (
            <Ask {...workspace!} />
          ) : null}
          {workspace && !error && (
            <Inbox
              {...workspace}
              docs={room.docs}
              save={saveRoom}
              active={page === 7}
            />
          )}
          {data && !error && (
            <Drafts
              active={page === 5}
              revision={revision}
              data={data}
              items={items}
              track={track}
              section={section}
              pick={pick}
            />
          )}
        </div>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(
  query.get("view") === "nda" ? (
    <Suspense fallback={<p>Opening NDA review…</p>}>
      <Nda />
    </Suspense>
  ) : query.get("view") === "desk" ? (
    <Desk />
  ) : (
    <App />
  ),
);
