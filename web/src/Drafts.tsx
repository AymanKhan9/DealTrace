import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  DownloadSimple,
  FileText,
  GitBranch,
  PencilSimple,
} from "@phosphor-icons/react";
import {
  compare,
  impacts,
  label,
  maxBytes,
  parseSections,
  redline,
  simulate,
  trail,
  type Comparison,
  type Impact,
} from "./drafts";
import { csv, type Case, type Finding } from "./review";
import { saveText } from "./changes";
import "./drafts.css";

type Props = {
  revision: number;
  active: boolean;
  data: Case;
  items: Finding[];
  track: (id: string) => void;
  section: string;
  pick: (s: string) => void;
};
type Result = {
  comparison: Comparison;
  ids: string[];
  titles: string[];
  simulation: boolean;
};
const example = [
  "1.1 “Restricted Product” means a diagnostic device.\n2.1 Buyer shall disclose any Restricted Product within 30 days.\n3.1 Closing is subject to Section 2.1.\n4.1 Each party pays its own expenses.",
  "1.1 “Restricted Product” means a diagnostic device or a digital health service.\n2.1 Buyer shall disclose any Restricted Product within 30 days.\n3.1 Closing is subject to Section 2.1.\n5.1 The parties will maintain written records.",
];
async function sha(value: string) {
  const bytes = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(value),
  );
  return Array.from(new Uint8Array(bytes), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
}
type Followup = { owner: string; due: string; status: string; note: string };
type Tasks = Record<string, Followup>;
const initial: Followup = { owner: "", due: "", status: "Open", note: "" };
function FollowUp({
  id,
  task = initial,
  update,
}: {
  id: string;
  task?: Followup;
  update: (t: Followup) => void;
}) {
  return (
    <details className="followup">
      <summary>
        {[
          label(id) + " follow-up",
          task.owner,
          task.due,
          task !== initial ? task.status : "",
        ]
          .filter(Boolean)
          .join(" · ")}
      </summary>
      <div className="task-fields">
        <label>
          Assigned to
          <input
            maxLength={80}
            value={task.owner}
            onChange={(e) => update({ ...task, owner: e.target.value })}
          />
        </label>
        <label>
          Review by
          <input
            type="date"
            value={task.due}
            onChange={(e) => update({ ...task, due: e.target.value })}
          />
        </label>
        <label>
          Status
          <select
            value={task.status}
            onChange={(e) => update({ ...task, status: e.target.value })}
          >
            {["Open", "Investigate", "Reviewed"].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Review note
        <textarea
          rows={2}
          maxLength={1000}
          value={task.note}
          onChange={(e) => update({ ...task, note: e.target.value })}
        />
      </label>
      <small>Included in the impact CSV for this pair of drafts.</small>
    </details>
  );
}
function audit(result: Result, items: Finding[], tasks: Tasks) {
  const { comparison: c, ids, titles, simulation } = result;
  const rows = [
    [
      "Mode",
      "Earlier source",
      "Earlier SHA-256",
      "Revised source",
      "Revised SHA-256",
      "Change",
      "Section",
      "Earlier text",
      "Revised text",
      "Dependent clause",
      "Path",
      "Path version",
      "Evidence",
      "Review status",
      "Assigned to",
      "Review by",
      "Draft note",
    ],
  ];
  const meta = [
    simulation ? "Hypothetical clause edit" : "Local draft comparison",
    titles[0],
    ids[0],
    titles[1],
    ids[1],
  ];
  for (const change of c.changes) {
    const item = (id: string) =>
      simulation ? items.find((f) => f.id === id) : undefined;
    const details = (id: string) => {
      const f = item(id),
        task = tasks[id] ?? initial;
      return simulation
        ? [f?.status ?? "", f?.prior?.owner ?? "", f?.prior?.due ?? "", ""]
        : [task.status, task.owner, task.due, task.note];
    };
    const base = [
      ...meta,
      change.status,
      label(change.id),
      change.from?.text ?? "",
      change.to?.text ?? "",
    ];
    rows.push([...base, "", "", "", "", ...details(change.id)]);
    for (const dep of impacts(c, change.id)) {
      const proof = dep.path
        .map(
          (e) =>
            label(e.start) +
            " " +
            e.kind +
            " " +
            label(e.end) +
            (e.quote ? " “" + e.quote + "” at " + e.offset : " · stored link"),
        )
        .join(" | ");
      rows.push([
        ...base.slice(0, 7),
        "",
        "",
        label(dep.id),
        trail(dep),
        dep.version,
        proof,
        ...details(dep.id),
      ]);
      if (rows.length > 15000)
        throw Error(
          "This report exceeds 15,000 rows. Compare a smaller excerpt.",
        );
    }
  }
  for (const [version, index] of [
    ["Earlier", c.before],
    ["Revised", c.after],
  ] as const) {
    for (const link of index.unresolved)
      rows.push([
        ...meta,
        "Unresolved",
        label(link.start),
        "",
        "",
        "",
        label(link.start) + " → " + label(link.end),
        version,
        link.quote ?? link.kind,
        "",
        "",
        "",
        "",
      ]);
  }
  saveText(
    "DealTrace-" + (simulation ? "scenario" : "drafts") + ".csv",
    "\uFEFF" + csv(rows),
    "text/csv",
  );
}
function Proof({ dep, result }: { dep: Impact; result: Result }) {
  const sections =
    dep.version === "Earlier"
      ? result.comparison.original
      : result.comparison.revised;
  return (
    <details className="proof">
      <summary>Inspect supporting clauses</summary>
      {dep.path.map((e) => {
        const clause = sections[e.start];
        return (
          <div key={e.start}>
            <small>
              {label(e.start)} ·{" "}
              {e.kind === "USES_DEFINITION" ? "Uses definition" : "References"}{" "}
              {label(e.end)} ·{" "}
              {e.quote ? "Section offset " + e.offset : "Stored case path"}
            </small>
            <p className="source">
              {e.offset == null || !e.quote ? (
                clause.text
              ) : (
                <>
                  {clause.text.slice(0, e.offset)}
                  <mark>{e.quote}</mark>
                  {clause.text.slice(e.offset + e.quote.length)}
                </>
              )}
            </p>
          </div>
        );
      })}
    </details>
  );
}
function Results({
  result,
  tasks,
  updateTask,
  items,
  track,
  data,
}: {
  result: Result;
  tasks: Tasks;
  updateTask: (id: string, task: Followup) => void;
} & Pick<Props, "items" | "track" | "data">) {
  const [selected, select] = useState("");
  const [error, fail] = useState("");
  const { comparison: c, simulation } = result;
  const change = c.changes.find((v) => v.id === selected) ?? c.changes[0];
  const affected = change ? impacts(c, change.id) : [];
  const status = (id: string) => {
    const f = items.find((f) => f.id === id);
    return simulation ? (
      <button className="to-review" onClick={() => track(id)}>
        {f
          ? [f.status, f.prior?.owner, "Open finding"]
              .filter(Boolean)
              .join(" · ")
          : "Add to review queue"}
        <ArrowRight />
      </button>
    ) : (
      <FollowUp id={id} task={tasks[id]} update={(t) => updateTask(id, t)} />
    );
  };
  return (
    <div className="draft-result">
      <div className="section-title">
        <h3>
          {c.changes.length
            ? c.changes.length +
              " changed " +
              (c.changes.length === 1 ? "section" : "sections")
            : "No section changes"}
        </h3>
        {(!!c.changes.length ||
          !!c.before.unresolved.length ||
          !!c.after.unresolved.length) && (
          <button
            className="quiet"
            onClick={() => {
              try {
                audit(result, items, tasks);
              } catch (e) {
                fail((e as Error).message);
              }
            }}
          >
            <DownloadSimple />
            Export impact CSV
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <p className="foot">
        {simulation
          ? "Hypothetical edit · The earlier hash identifies the full license. The second identifies only your proposed section."
          : "Sections match by number. Whitespace changes are ignored. Renumbering may look like removal and addition. Follow-ups stay in this tab until reload or clearing. Export the CSV to keep them."}
      </p>
      {result.ids.map((hash, i) => (
        <div key={i} className="file-id">
          <FileText />
          {result.titles[i]}{" "}
          <code title={hash}>SHA-256 {hash.slice(0, 12)}</code>
        </div>
      ))}
      {[c.before, c.after].map(
        (index, i) =>
          !!index.unresolved.length && (
            <details key={i}>
              <summary>
                {i ? "Revised" : "Earlier"} · {index.unresolved.length}{" "}
                unresolved references
              </summary>
              {index.unresolved.map((e) => (
                <p key={e.start + ":" + e.end}>
                  {label(e.start)} refers to missing {label(e.end)} · {e.quote}
                </p>
              ))}
            </details>
          ),
      )}
      {change && (
        <div className="draft-layout">
          <div className="review-list">
            {c.changes.map((r) => (
              <button
                key={r.id}
                aria-pressed={change.id === r.id}
                onClick={() => select(r.id)}
              >
                <span className="bar">
                  <b>{label(r.id)}</b>
                  <span
                    className={
                      "review-tag " +
                      (r.status === "Removed"
                        ? "recheck"
                        : r.status === "Added"
                          ? "reviewed"
                          : "")
                    }
                  >
                    {r.status}
                  </span>
                </span>
                <small>{(r.to ?? r.from)?.text.trim().slice(0, 68)}</small>
              </button>
            ))}
          </div>
          <div className="paper" key={change.id}>
            <div className="bar">
              <b>
                {label(change.id)} · {change.status}
              </b>
              {simulation && (
                <a href={data.urls.license} target="_blank" rel="noreferrer">
                  Original exhibit <ArrowUpRight />
                </a>
              )}
            </div>
            <p className="source redline">
              {redline(change.from?.text ?? "", change.to?.text ?? "").map(
                (r, i) =>
                  r.op === "equal" ? (
                    r.text
                  ) : r.op === "ins" ? (
                    <ins key={i}>{r.text}</ins>
                  ) : (
                    <del key={i}>{r.text}</del>
                  ),
              )}
            </p>
            {status(change.id)}
            <div className="dependency-heading">
              <GitBranch />
              <b>Dependent clauses · {affected.length}</b>
            </div>
            {!affected.length && (
              <p>No incoming links found within four steps.</p>
            )}
            {affected.map((dep) => (
              <div className="dependency" key={dep.id}>
                <b>{trail(dep)}</b>
                <small>
                  {dep.version} ·{" "}
                  {simulation
                    ? data.sections[dep.id]?.label
                    : c.changes.some((v) => v.id === dep.id)
                      ? "Also changed"
                      : "Text unchanged"}
                </small>
                <Proof dep={dep} result={result} />
                {status(dep.id)}
              </div>
            ))}
            <p className="foot">
              One shortest path per dependent clause, up to four steps. Check
              the original wording before drawing conclusions.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
export function Drafts({
  active,
  revision,
  data,
  items,
  track,
  section,
  pick,
}: Props) {
  const [tasks, setTasks] = useState<Record<string, Tasks>>({});
  const [texts, setTexts] = useState(["", ""]);
  const [names, setNames] = useState(["Earlier draft", "Revised draft"]);
  const [edits, edit] = useState<Record<string, string>>({});
  const [result, setResult] = useState<Result>();
  const [error, fail] = useState("");
  const [busy, wait] = useState(false);
  const seq = useRef(0);
  const simulation = !!section;
  const proposed = edits[section] ?? data.sections[section]?.text ?? "";
  function reset() {
    seq.current++;
    setResult(undefined);
    fail("");
    wait(false);
  }
  useEffect(() => {
    reset();
  }, [revision]);
  function mode(id: string) {
    reset();
    pick(id);
  }
  async function load(i: number, file: File) {
    reset();
    wait(true);
    const token = seq.current;
    try {
      if (file.size > maxBytes) throw Error("Choose a file under 250 KB.");
      const text = new TextDecoder("utf-8", { fatal: true }).decode(
        await file.arrayBuffer(),
      );
      if (token !== seq.current) return;
      setTexts(texts.map((t, j) => (i === j ? text : t)));
      setNames(names.map((v, j) => (i === j ? file.name : v)));
    } catch {
      if (token === seq.current) fail("Choose a UTF-8 text file under 250 KB.");
    } finally {
      if (token === seq.current) wait(false);
    }
  }
  async function run() {
    reset();
    wait(true);
    const token = seq.current;
    try {
      const comparison = simulation
        ? simulate(data, section, proposed)
        : compare(parseSections(texts[0]), parseSections(texts[1]));
      const ids = simulation
        ? [data.sha, await sha(proposed)]
        : await Promise.all(texts.map(sha));
      const titles = simulation
        ? ["Exhibit 10.5", "Proposed " + label(section)]
        : names;
      if (token === seq.current)
        setResult({ comparison, ids, titles, simulation });
    } catch (e) {
      if (token === seq.current) fail((e as Error).message);
    } finally {
      if (token === seq.current) wait(false);
    }
  }
  if (!active) return null;
  const pairKey = result?.ids.join("/") ?? "";
  const current = tasks[pairKey] ?? {};
  return (
    <div className="drafts">
      <span className="eyebrow">Contract review</span>
      <h1>Compare drafts</h1>
      <p>Find changes and trace the clauses that depend on them.</p>
      <div className="chips">
        <button className={!simulation ? "on" : ""} onClick={() => mode("")}>
          Two documents
        </button>
        <button
          className={simulation ? "on" : ""}
          onClick={() =>
            mode(data.sections["1.27"] ? "1.27" : Object.keys(data.sections)[0])
          }
        >
          Test a license edit
        </button>
      </div>
      {simulation ? (
        <div className="paper">
          <label>
            License section
            <select value={section} onChange={(e) => mode(e.target.value)}>
              {Object.entries(data.sections)
                .sort(([, a], [, b]) => a.start - b.start)
                .map(([id, s]) => (
                  <option key={id} value={id}>
                    {label(id)} · {s.label}
                  </option>
                ))}
            </select>
          </label>
          <label>
            Proposed wording
            <textarea
              rows={5}
              spellCheck={false}
              value={proposed}
              onChange={(e) => {
                reset();
                edit({ ...edits, [section]: e.target.value });
              }}
            />
          </label>
          <div className="draft-actions">
            <button
              onClick={() => {
                reset();
                edit({ ...edits, [section]: "" });
              }}
            >
              Model removal
            </button>
            <button
              onClick={() => {
                reset();
                edit({ ...edits, [section]: data.sections[section].text });
              }}
            >
              Restore wording
            </button>
          </div>
          <p className="foot">
            Uses existing SelfGraph paths from the case in HydraDB. This preview
            cannot discover new links. Your edit leaves the source and saved
            reviews untouched.
          </p>
        </div>
      ) : (
        <>
          <div className="draft-inputs">
            {texts.map((text, i) => (
              <div className="paper" key={i}>
                <label>
                  {i ? "Revised draft" : "Earlier draft"}
                  <textarea
                    rows={6}
                    spellCheck={false}
                    placeholder={
                      "1.1 “Buyer” means…\n2.1 Subject to Section 3.1…"
                    }
                    value={text}
                    onChange={(e) => {
                      reset();
                      setTexts(
                        texts.map((t, j) => (i === j ? e.target.value : t)),
                      );
                      setNames(
                        names.map((v, j) =>
                          i === j ? (i ? "Revised draft" : "Earlier draft") : v,
                        ),
                      );
                    }}
                  />
                </label>
                <input
                  type="file"
                  aria-label={i ? "Load revised draft" : "Load earlier draft"}
                  accept=".txt,text/plain"
                  disabled={busy}
                  onChange={(e) => {
                    const file = e.target.files?.[0];
                    e.target.value = "";
                    if (file) void load(i, file);
                  }}
                />
                <small>
                  {names[i]} · {text.length.toLocaleString()} characters
                </small>
              </div>
            ))}
          </div>
          <p className="foot">
            Paste text or open two public UTF-8 files up to 250 KB each. Use
            numbered headings on separate lines. The browser checks explicit
            section references and exact uses of quoted definitions. Nothing is
            uploaded or saved.
          </p>
        </>
      )}
      <div className="draft-actions">
        {!simulation &&
          (!texts[0] && !texts[1] ? (
            <button
              onClick={() => {
                reset();
                setTexts(example);
                setNames(["Illustrative agreement", "Illustrative revision"]);
              }}
            >
              <PencilSimple />
              Load example
            </button>
          ) : (
            <button
              onClick={() => {
                if (
                  Object.keys(tasks).length &&
                  !window.confirm(
                    "Clear both drafts and all draft follow-ups in this tab? Export the impact CSV first if you need a copy.",
                  )
                )
                  return;
                reset();
                setTasks({});
                setTexts(["", ""]);
                setNames(["Earlier draft", "Revised draft"]);
              }}
            >
              Clear both drafts
            </button>
          ))}
        <button
          className="primary"
          disabled={busy || (!simulation && texts.some((t) => !t.trim()))}
          onClick={run}
        >
          <GitBranch />
          {simulation ? "Trace impact" : "Compare documents"}
        </button>
      </div>
      {error && (
        <p className="warning" role="alert">
          {error}
        </p>
      )}
      {result && (
        <Results
          key={pairKey}
          result={result}
          items={items}
          data={data}
          track={track}
          tasks={current}
          updateTask={(id, t) =>
            setTasks({ ...tasks, [pairKey]: { ...current, [id]: t } })
          }
        />
      )}
    </div>
  );
}
