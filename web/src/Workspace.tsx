import { EvidenceTree } from "./EvidenceTree";
import { useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  ArrowDown,
  WarningCircle,
  DownloadSimple,
  CheckCircle,
  FileText,
  MagnifyingGlass,
  Graph,
} from "@phosphor-icons/react";
import { Conflicts } from "./Inbox";
import {
  partyName,
  today,
  readDate,
  dateToken,
  project,
  type DocumentClaim,
  type RoomCase,
} from "./room";
import { answer } from "./questions";
import { simulateDeal, type Scenario } from "./plan";
import {
  csv,
  type Case,
  type EventRow,
  type Finding,
  type Params,
  type Ledger,
  buildFindings,
} from "./review";
import { saveText, eventLabel } from "./changes";
import "./desk.css";
export type WorkspaceProps = {
  data: RoomCase;
  full: Case;
  documents: DocumentClaim[];
  dates: Params;
  items: Finding[];
  go: (page: number) => void;
  track: (id: string) => void;
  scenario: Scenario;
  ledger: Ledger;
  change: (d: Params) => void;
  unavailable: boolean;
};
function Context({ dates, go }: Pick<WorkspaceProps, "dates" | "go">) {
  return (
    <div className="room-bar">
      <span>
        Rights on <b>{dates.effective}</b> · Evidence through{" "}
        <b>{dates.cutoff}</b>
      </span>
      <button onClick={() => go(0)}>
        Change dates <ArrowRight />
      </button>
    </div>
  );
}
function RecordCard({ data, row }: { data: RoomCase; row: EventRow }) {
  return (
    <div className="record-card">
      <small>
        {eventLabel(row)} · {row.when} · Available {row.available}
      </small>
      <p>{row.note}</p>
      <a href={data.urls[row.source]} target="_blank" rel="noreferrer">
        {row.section}
        <ArrowUpRight />
      </a>
    </div>
  );
}
function ClauseProof({
  data,
  id,
  track,
}: {
  data: RoomCase;
  id: string;
  track: (id: string) => void;
}) {
  const item = data.sections[id];
  if (!item) return <p>§{id} unavailable</p>;
  return (
    <details className="clause-proof">
      <summary>
        §{id} · {item.label}
      </summary>
      <small>
        {[...(data.paths[id] ?? []).map((e) => "§" + e.start), "§" + id].join(
          " → ",
        )}{" "}
        · Character {item.start}
      </small>
      <p className="source">{item.text}</p>
      <div className="bar">
        <a href={data.urls.license} target="_blank" rel="noreferrer">
          Original exhibit
          <ArrowUpRight />
        </a>
        <button className="quiet" onClick={() => track(id)}>
          Review §{id}
          <ArrowRight />
        </button>
      </div>
    </details>
  );
}
export function Issues(p: WorkspaceProps) {
  const { data, go } = p;
  const transfer = data.all.find(
    (e) => e.source === "assignment" && e.dst === data.report?.src,
  );
  return (
    <div className="desk">
      <span className="eyebrow">Transfer integrity</span>
      <h1>Conflicts</h1>
      <p>
        Compare recipients, effective dates, scope and document sequence for
        this right.
      </p>
      <Context {...p} />
      {data.issues.length ? (
        <>
          <div className="warning">
            <WarningCircle />
            <div>
              <b>{data.issues.length} checks need attention</b>
              <p>
                Verify the source before excluding a disputed claim. Withdraw an
                inbox record with a reason to rerun the check.
              </p>
            </div>
          </div>
          <Conflicts data={data} />
        </>
      ) : (
        <div className="notice">
          <CheckCircle />
          No conflict detected among the visible transfers. Missing documents
          may still affect the conclusion.
        </div>
      )}
      {data.report && transfer && (
        <section className="paper">
          <span className="eyebrow">Different date types</span>
          <h3>Effective date and reported entry</h3>
          <p>
            The exhibit establishes a contractual date. The filing reports when
            the agreement was entered into. Both dates are retained.
          </p>
          <div className="competing">
            <RecordCard data={data} row={transfer} />
            <RecordCard data={data} row={data.report} />
          </div>
        </section>
      )}
      <div className="desk-buttons">
        <button className="primary" onClick={() => go(7)}>
          Manage sources <ArrowRight />
        </button>
        <button className="quiet" onClick={() => go(10)}>
          Trace evidence <Graph />
        </button>
      </div>
    </div>
  );
}
export function Closing(p: WorkspaceProps) {
  const { items, data, track, go, scenario, unavailable } = p;
  const plan = simulateDeal(scenario);
  const now = today();
  const open = items
    .filter((f) => f.status !== "Reviewed")
    .sort((a, b) =>
      (a.prior?.due || "9999").localeCompare(b.prior?.due || "9999"),
    );
  const overdue = open.filter((f) => f.prior?.due && f.prior.due < now);
  const gaps: { label: string; detail: string; page: number }[] = [];
  if (unavailable)
    gaps.push({
      label: "Review records unavailable",
      detail: "Restore browser storage before evaluating the schedule.",
      page: 3,
    });
  if (!data.holder)
    gaps.push({
      label: "Licensee unresolved",
      detail: "Check the dated transfer path.",
      page: 0,
    });
  if (data.issues.length)
    gaps.push({
      label: "Resolve " + data.issues.length + " transfer checks",
      detail: data.issues.map((i) => i.kind).join(" · "),
      page: 8,
    });
  if (data.chain.some((e) => /recital/i.test(e.section)))
    gaps.push({
      label: "Obtain the 2020 instrument",
      detail: "The first transfer relies on the later assignment recital.",
      page: 4,
    });
  if (data.chain.length === 1)
    gaps.push({
      label: "Confirm subsequent assignments",
      detail: "The current evidence shows the grant only.",
      page: 7,
    });
  if (data.redacted && data.chain.length)
    gaps.push({
      label: "Request the complete definition",
      detail:
        "§1.27 omits part of Competitive Product. Check applicability with counsel.",
      page: 1,
    });
  if (data.all.some((r) => p.documents.find((d) => d.id === r.source)?.example))
    gaps.push({
      label: "Remove illustrative evidence",
      detail: "A fictional transfer is included in this view.",
      page: 7,
    });
  const download = () =>
    saveText(
      "DealTrace-closing-" + p.dates.cutoff + ".csv",
      "\uFEFF" +
        csv([
          ["Type", "Item", "Detail", "Owner", "Due", "Effective", "Cutoff"],
          ...[
            ...gaps.map((g) => ["Check", g.label, g.detail, "", ""]),
            ...open.map((f) => [
              f.status,
              "§" + f.id + " " + f.title,
              "Internal review",
              f.prior?.owner || "",
              f.prior?.due || "",
            ]),
            ...plan.tasks.map((t) => [
              "Hypothetical",
              t.label,
              "§" + t.id + " " + t.basis,
              "",
              t.date,
            ]),
          ].map((row) => [...row, p.dates.effective, p.dates.cutoff]),
        ]),
      "text/csv",
    );
  return (
    <div className="desk">
      <span className="eyebrow">Diligence overview</span>
      <h1>Closing readiness</h1>
      <p>
        Track unresolved evidence, assignments and planning dates. Final
        clearance stays with the deal team.
      </p>
      <Context {...p} />
      <div className="desk-stats">
        {[
          [gaps.length, "Evidence checks"],
          [open.length, "Open findings"],
          [overdue.length, "Overdue"],
          [items.filter((f) => f.status === "Recheck").length, "Rechecks"],
        ].map(([n, l]) => (
          <div key={l}>
            <h2>{n}</h2>
            <small>{l}</small>
          </div>
        ))}
      </div>
      <div className="section-title">
        <h3>Before sign-off</h3>
        <button className="quiet" onClick={download}>
          <DownloadSimple />
          Closing CSV
        </button>
      </div>
      <div className="paper queue-rows">
        {gaps.map((g) => (
          <button
            className="task-line"
            key={g.label}
            onClick={() => go(g.page)}
          >
            <WarningCircle />
            <span>
              {g.label}
              <small>{g.detail}</small>
            </span>
            <ArrowRight />
          </button>
        ))}
        {!gaps.length && (
          <p>No automated checks outstanding. Confirm with counsel.</p>
        )}
      </div>
      <div className="section-title">
        <h3>Review assignments</h3>
        <small>As of {now}</small>
      </div>
      <div className="paper queue-rows">
        {open.map((f) => (
          <button className="task-line" key={f.id} onClick={() => track(f.id)}>
            <span>
              §{f.id} · {f.title}
              <small>
                {f.prior?.owner || "Unassigned"} · {f.status}
              </small>
            </span>
            <strong className={overdue.includes(f) ? "late" : ""}>
              {overdue.includes(f) ? "Overdue · " : ""}
              {f.prior?.due || "Set date"}
            </strong>
            <ArrowRight />
          </button>
        ))}
        {!open.length && <p>All current findings reviewed.</p>}
      </div>
      <div className="section-title">
        <h3>Acquisition scenario</h3>
      </div>
      <div className="paper">
        <b>Hypothetical · {plan.summary}</b>
        {plan.issues.map((i) => (
          <p key={i}>{i}</p>
        ))}
        {plan.tasks
          .filter((t) => t.date)
          .sort((a, b) => a.date.localeCompare(b.date))
          .map((t) => (
            <p key={t.label}>
              {t.date} · {t.label} · §{t.id}
            </p>
          ))}
        <button className="to-review" onClick={() => go(1)}>
          Model a transaction <ArrowRight />
        </button>
      </div>
    </div>
  );
}
export function EvidenceMap(p: WorkspaceProps) {
  const { data, track, go } = p;
  const [mode, setMode] = useState("Transfers");
  const [key, pick] = useState("");
  const clauses = [
    ...new Set(["2.1", "14.6", ...Object.keys(data.paths), ...data.review]),
  ].filter((id) => data.sections[id]);
  const [focus, choose] = useState("1.27");
  const path = data.paths[focus] ?? [];
  const nodes =
    mode === "Transfers"
      ? [...data.all, ...(data.report ? [data.report] : [])]
      : [];
  const selected = nodes.find((e) => e.source + e.dst === key) ?? nodes.at(-1);
  const [clause, setClause] = useState("");
  const route = [...path.map((e) => e.start), focus];
  const active = route.includes(clause) ? clause : focus;
  const selectedItem = data.sections[active];
  return (
    <div className="desk">
      <span className="eyebrow">Source explorer</span>
      <h1>Evidence map</h1>
      <p>Select a relationship to inspect its source, date or exact clause.</p>
      <Context {...p} />
      <div className="chips">
        {["Transfers", "Clause paths"].map((t) => (
          <button
            className={mode === t ? "on" : ""}
            key={t}
            onClick={() => setMode(t)}
          >
            {t}
          </button>
        ))}
      </div>
      {mode === "Clause paths" && (
        <label>
          Trace to section
          <select
            value={focus}
            onChange={(e) => {
              choose(e.target.value);
              setClause("");
            }}
          >
            {clauses.map((id) => (
              <option key={id} value={id}>
                §{id} · {data.sections[id].label}
              </option>
            ))}
          </select>
        </label>
      )}
      <EvidenceTree
        data={data}
        transfers={mode === "Transfers"}
        selected={selected}
        focus={focus}
        choose={(id) => {
          choose(id);
          setClause(id);
        }}
        pick={pick}
      />
      <div className="map-grid">
        <div className="map-canvas">
          {mode === "Transfers" ? (
            <>
              {nodes.length === 0 && (
                <p>No transfers visible at these dates.</p>
              )}
              {nodes.map((e) => {
                const id = e.source + e.dst;
                const disputed = data.issues.some((i) => i.rows.includes(e));
                const attached = data.chain.some(
                  (c) => c.source === e.source && c.dst === e.dst,
                );
                return (
                  <button
                    key={id}
                    aria-pressed={selected === e}
                    className={"edge-node " + (disputed ? "disputed" : "")}
                    onClick={() => pick(id)}
                  >
                    <small>{partyName(e, data.all)}</small>
                    <span>
                      <ArrowDown />
                      {e.source === "filing"
                        ? "Reported in"
                        : e.partial
                          ? "Limited scope"
                          : disputed
                            ? "Check transfer"
                            : !attached
                              ? "Additional support"
                              : eventLabel(e)}{" "}
                      · {e.when}
                    </span>
                    <b>{e.name}</b>
                  </button>
                );
              })}
            </>
          ) : (
            route.map((id, i) => (
              <div className="clause-node" key={id}>
                {i > 0 && (
                  <span>
                    <ArrowDown />
                    {path[i - 1].kind.replaceAll("_", " ").toLowerCase()}
                  </span>
                )}
                <button
                  className="edge-node"
                  aria-pressed={id === active}
                  onClick={() => setClause(id)}
                >
                  <small>§{id}</small>
                  <b>{data.sections[id]?.label}</b>
                </button>
              </div>
            ))
          )}
        </div>
        <article className="paper map-inspect">
          <span className="eyebrow">Supporting evidence</span>
          {mode === "Transfers" ? (
            selected ? (
              <>
                <h3>{selected.name}</h3>
                <RecordCard data={data} row={selected} />
                <p>
                  {selected.source.startsWith("doc-")
                    ? "Analyst-confirmed excerpt · Browser inbox"
                    : "Curated filing note · SelfGraph and HydraDB"}
                </p>
                {data.issues.some((i) => i.rows.includes(selected)) && (
                  <button className="to-review" onClick={() => go(8)}>
                    Review conflict <ArrowRight />
                  </button>
                )}
                <button className="to-review" onClick={() => track("2.1")}>
                  Open licensee finding <ArrowRight />
                </button>
              </>
            ) : (
              <p>No records</p>
            )
          ) : (
            selectedItem && (
              <>
                <h3>
                  §{active} · {selectedItem.label}
                </h3>
                <p className="source">{selectedItem.text}</p>
                <small>
                  Character {selectedItem.start} · SHA-256{" "}
                  {data.sha.slice(0, 12)}
                </small>
                <a href={data.urls.license} target="_blank" rel="noreferrer">
                  Original license <ArrowUpRight />
                </a>
                <button className="to-review" onClick={() => track(active)}>
                  Review §{active}
                  <ArrowRight />
                </button>
                <div className="desk-buttons">
                  {clauses
                    .filter((id) => data.paths[id]?.at(-1)?.start === active)
                    .map((id) => (
                      <button
                        className="quiet"
                        key={id}
                        onClick={() => {
                          choose(id);
                          setClause(id);
                        }}
                      >
                        Follow §{id}
                      </button>
                    ))}
                </div>
              </>
            )
          )}
        </article>
      </div>
    </div>
  );
}
export function Ask(p: WorkspaceProps) {
  const [text, write] = useState("");
  const [question, submit] = useState("");
  const [error, fail] = useState("");
  const [dates, change] = useState(p.dates);
  const [used, setUsed] = useState(p.dates);
  const data = project(p.full, p.documents, used);
  const a = question
    ? answer(
        question,
        data,
        buildFindings(data, p.ledger),
        simulateDeal(p.scenario).tasks,
      )
    : null;
  function ask(q: string) {
    const found = [...q.matchAll(dateToken)];
    const d = { ...dates };
    if (/\b(?:19|20)\d{2}\b/.test(q.replace(dateToken, ""))) {
      fail(
        "Use a complete date such as 2021-12-31, or specify it in the date fields.",
      );
      return;
    }
    if (found.length > 2) {
      fail("Use the two date fields to specify this question.");
      return;
    }
    for (const [i, m] of found.entries()) {
      const day = readDate(m[0]);
      if (!day || day < "2019-12-17") {
        fail("Choose valid dates from December 17, 2019 onward.");
        return;
      }
      if (
        i === 1 ||
        /(?:cutoff|available|through|known|evidence by|as known on)\s*$/i.test(
          q.slice(0, m.index),
        )
      )
        d.cutoff = day;
      else d.effective = day;
    }
    if (!d.effective || !d.cutoff) {
      fail("Choose both dates before asking.");
      return;
    }
    setUsed(d);
    change(d);
    write(q);
    submit(q);
    fail("");
  }
  return (
    <div className="desk">
      <span className="eyebrow">CytoDyn · Ask the case file</span>
      <h1>Ask DealTrace</h1>
      <p>
        Ask about the US commercialization license, dates, clause references or
        review status. Answers use local rules and the evidence graph.
      </p>
      <form
        className="paper ask-form"
        onSubmit={(e) => {
          e.preventDefault();
          ask(text);
        }}
      >
        <div className="desk-grid">
          {(["effective", "cutoff"] as const).map((k) => (
            <label key={k}>
              {k === "effective" ? "Rights date" : "Evidence through"}
              <input
                required
                type="date"
                min="2019-12-17"
                max="2100-12-31"
                value={dates[k]}
                onChange={(e) => {
                  change({ ...dates, [k]: e.target.value });
                  submit("");
                }}
              />
            </label>
          ))}
        </div>
        <label>
          Question
          <input
            maxLength={500}
            required
            placeholder="Who held the license on December 31, 2021?"
            value={text}
            onChange={(e) => {
              write(e.target.value);
              submit("");
              fail("");
            }}
          />
        </label>
        <div className="bar">
          <small>
            Dates in your question override these fields. Review the dates shown
            below.
          </small>
          <button className="primary" disabled={!text.trim()}>
            <MagnifyingGlass />
            Ask
          </button>
        </div>
      </form>
      <div className="desk-buttons">
        {[
          "Who held the license?",
          "Why does the 8-K report a different date?",
          "What evidence is missing?",
          "Which findings need recheck?",
          "Show §14.6",
        ].map((q) => (
          <button className="quiet" key={q} onClick={() => ask(q)}>
            {q}
          </button>
        ))}
      </div>
      {error ? (
        <p role="alert" className="warning">
          {error}
        </p>
      ) : (
        a && (
          <article className="paper ask-result" aria-live="polite">
            <span className="eyebrow">
              Rights on {used.effective} · Evidence through {used.cutoff}
            </span>
            <h3>{a.headline}</h3>
            {data.all.some((r) =>
              p.documents.some((d) => d.id === r.source && d.example),
            ) && <p className="demo-flag">Includes illustrative evidence</p>}
            <p className="answer-text">{a.detail}</p>
            {!!a.rows.length && (
              <div className="answer-path">
                {data.chain.map((e) => (
                  <span key={e.dst}>
                    <ArrowRight />
                    {e.name}
                  </span>
                ))}
              </div>
            )}
            {a.rows.map((e) => (
              <RecordCard data={data} row={e} key={e.source + e.dst} />
            ))}
            {a.clauses.map((id) => (
              <ClauseProof
                key={id}
                data={data}
                id={id}
                track={(id) => {
                  p.change(used);
                  p.track(id);
                }}
              />
            ))}
            {!a.unknown && (
              <button
                className="to-review"
                onClick={() => {
                  p.change(used);
                  p.go(10);
                }}
              >
                <Graph />
                Open dated evidence map <ArrowRight />
              </button>
            )}
          </article>
        )
      )}
      <p className="foot">
        <FileText /> Uses confirmed inbox transfers and the dated case. Missing
        documents and redactions can limit conclusions.
      </p>
    </div>
  );
}
