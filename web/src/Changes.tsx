import { project, type DocumentClaim } from "./room";
import { StressTest } from "./StressTest";
import { useState } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  CalendarBlank,
  DownloadSimple,
  Printer,
  WarningCircle,
  ArrowCounterClockwise,
} from "@phosphor-icons/react";
import { buildFindings, type Case, type Ledger, type Params } from "./review";
import {
  changeSet,
  displayDate as fmt,
  eventLabel,
  records,
  roomStart,
  roomEnd,
  saveText,
  validDates,
  type WindowDates,
} from "./changes";
import "./changes.css";

type Props = {
  full: Case;
  documents: DocumentClaim[];
  dates: WindowDates;
  setDates: (d: WindowDates) => void;
  ledger: Ledger;
  unavailable: boolean;
  open: (p: Params, id?: string) => void;
  docs: Record<string, string>;
  notes: Record<string, string>;
};
type Pair = { key: string; before: Case; after: Case };
export function Changes(props: Props) {
  const { dates, setDates } = props;
  const { effective, baseline, cutoff } = dates;
  const valid = validDates(dates);
  const pair = {
    key: JSON.stringify(dates),
    before: project(props.full, props.documents, {
      effective,
      cutoff: baseline,
    }),
    after: project(props.full, props.documents, { effective, cutoff }),
  };
  return (
    <div className="changes">
      <span className="eyebrow">CytoDyn · Licensing diligence</span>
      <h1>Evidence changes</h1>
      <p>
        Hold the rights date fixed and compare what the deal team could document
        at two points in time.
      </p>
      <div className="dates screen">
        {(["effective", "baseline", "cutoff"] as const).map((k, i) => (
          <label key={k}>
            <span>
              {["Rights effective on", "Earlier cutoff", "Later cutoff"][i]}
            </span>
            <div>
              <CalendarBlank />
              <input
                type="date"
                min={roomStart}
                max="2100-12-31"
                value={dates[k]}
                onChange={(e) => setDates({ ...dates, [k]: e.target.value })}
              />
            </div>
          </label>
        ))}
        <button
          className="quiet"
          onClick={() =>
            setDates({
              effective: "2021-12-31",
              baseline: "2021-12-31",
              cutoff: roomEnd,
            })
          }
        >
          <ArrowCounterClockwise />
          Reset comparison
        </button>
      </div>
      {!valid ? (
        <p role="alert">
          Choose dates from {fmt(roomStart)} to December 31, 2100. The earlier
          cutoff must be on or before the later one.
        </p>
      ) : (
        <Memo {...props} {...pair} />
      )}
    </div>
  );
}
function Memo({
  before,
  after,
  ledger,
  dates,
  open,
  docs,
  notes,
  unavailable,
}: Props & Pair) {
  const { effective, baseline, cutoff } = dates;
  const items =
    unavailable || !after.chain.length ? [] : buildFindings(after, ledger);
  const { added, removed, changed, dependent, recheck, requests } = changeSet(
    before,
    after,
    items,
  );
  const [includeNotes, include] = useState(false);
  const note = (id: string) =>
    id === "2.1"
      ? "Verify the chain of assignments."
      : (notes[id] ?? "Review the source section.");
  const path = (id: string) =>
    [...(after.paths[id] ?? []).map((e) => e.start), id]
      .map((s) => "§" + s)
      .join(" → ");
  const outcome = after.issues?.length
    ? "The later snapshot has unresolved transfer checks."
    : before.holder !== after.holder
      ? "The documented party changed."
      : changed
        ? "The evidence changed for the same party."
        : "No change in the visible transfer records.";
  const assumption =
    (sourcesIncludeExample() ? "Illustrative material included. " : "") +
    "The room assumes the assignment and 8-K arrived on January 7, 2022. Event summaries are review notes. This evidence set cannot establish current title.";
  function sourcesIncludeExample() {
    return [...records(after), ...records(before)].some((e) =>
      docs[e.source]?.startsWith("Illustrative"),
    );
  }
  const datesNote =
    after.report && after.chain.some((e) => e.dst === after.report?.src)
      ? "The assignment took effect on " +
        fmt(after.chain.find((e) => e.dst === after.report?.src)!.when) +
        ". The 8-K reports entry on " +
        fmt(after.report.when) +
        ". These dates describe different events."
      : "";
  const summary = unavailable
    ? "Review history unavailable."
    : !after.chain.length
      ? "The license is outside the later cutoff. No clause schedule is shown."
      : "Findings affected by this change · " +
        dependent.length +
        " / " +
        items.length +
        " - Saved decisions requiring recheck · " +
        recheck.length;
  const rows = items
    .map((f) => ({
      ...f,
      detail: [f.prior?.owner, f.prior?.due && "Due " + f.prior.due]
        .filter(Boolean)
        .join(" · "),
    }))
    .sort(
      (a, b) =>
        Number(b.status === "Recheck") - Number(a.status === "Recheck") ||
        Number(b.trackHolder) - Number(a.trackHolder),
    );
  const sources = Object.keys(docs).filter(
    (k) =>
      records(after).some((e) => e.source === k) ||
      records(before).some((e) => e.source === k),
  );
  const download = () =>
    saveText(
      "CytoDyn-memo-" + effective + "-through-" + cutoff + ".txt",
      [
        "CYTODYN  /  LICENSING DILIGENCE",
        "US commercialization rights for leronlimab in HIV treatment",
        "Rights effective on " + effective,
        ...[
          [baseline, before.holder],
          [cutoff, after.holder],
        ].map(
          ([d, h]) =>
            "Evidence through " + d + " - " + (h || "No resolved holder"),
        ),
        outcome,
        datesNote,
        assumption,
        "",
        "EVIDENCE AT LATER CUTOFF",
        ...records(after).map((e) =>
          [
            added.includes(e) ? "Added" : "Retained",
            eventLabel(e),
            e.when,
            e.note,
            docs[e.source],
            e.section,
            "Available " + e.available,
          ].join(" · "),
        ),
        ...removed.map((e) => "Excluded · " + e.note + " · " + e.section),
        "",
        "REQUESTS",
        ...requests.map((r) => "§" + r.id + " - " + r.text),
        "",
        "REVIEW SCHEDULE",
        summary,
        ...rows.map((f) =>
          [
            path(f.id),
            f.title,
            f.status,
            changed && f.trackHolder ? "Affected by change" : "",
            f.detail,
            note(f.id),
            f.prior && "Last saved " + f.prior.timestamp,
            includeNotes && f.prior?.note,
          ]
            .filter(Boolean)
            .join(" · "),
        ),
        "",
        "SOURCES",
        ...sources.map(
          (k) => docs[k] + " - " + (after.urls[k] ?? before.urls[k]),
        ),
        "License SHA-256 " + after.sha,
      ].join("\n"),
    );
  return (
    <>
      <p className="print-sources">
        US commercialization rights for leronlimab in HIV treatment · Diligence
        memo
      </p>
      <div className="compare-pair">
        {[before, after].map((snapshot, i) => {
          const date = i ? cutoff : baseline;
          return (
            <article key={i} className="paper">
              <span className="eyebrow">
                {i ? "Later" : "Earlier"} · {fmt(date)}
              </span>
              <h3>
                {snapshot.holder ??
                  (snapshot.issues?.length
                    ? "Unresolved transfer"
                    : "No supporting record")}
              </h3>
              <div className="compare-route">
                {snapshot.chain.map((e) => (
                  <span key={e.dst}>
                    <ArrowRight />
                    {e.name.split(" ")[0]}
                  </span>
                ))}
              </div>
              <button
                className="screen"
                onClick={() => open({ effective, cutoff: date })}
              >
                Open {i ? "later" : "earlier"} timeline <ArrowRight />
              </button>
            </article>
          );
        })}
      </div>
      <div className="memo-result" aria-live="polite">
        <strong>{outcome}</strong> Rights on {fmt(effective)} · {added.length}{" "}
        records added
        {removed.length ? " · " + removed.length + " excluded" : ""}
        {datesNote && <p>{datesNote}</p>}
      </div>
      {!after.issues?.length && (
        <StressTest
          key={dates.effective + dates.cutoff}
          data={after}
          dates={dates}
          items={items}
          docs={docs}
          unavailable={unavailable}
        />
      )}
      <div className="section-title">
        <h3>Evidence trail</h3>
        <small>Through {fmt(cutoff)}</small>
      </div>
      <div className="paper evidence-table">
        {!records(after).length && <p>No records at the later cutoff.</p>}
        {[...records(after), ...removed].map((e) => (
          <div key={e.dst + e.when + e.available}>
            <div>
              <b>{fmt(e.when)}</b>
              <small>{eventLabel(e)}</small>
            </div>
            <div>
              <p>{e.note}</p>
              <a target="_blank" rel="noreferrer" href={after.urls[e.source]}>
                {docs[e.source]} · {e.section}
                <ArrowUpRight />
              </a>
              <small>Available {fmt(e.available)}</small>
            </div>
            <span
              className={"review-tag " + (added.includes(e) ? "reviewed" : "")}
            >
              {added.includes(e)
                ? "Added"
                : removed.includes(e)
                  ? "Excluded"
                  : "Retained"}
            </span>
          </div>
        ))}
      </div>
      <p className="foot">{assumption}</p>
      <div className="warning">
        <WarningCircle />
        <div>
          <b>Documents to request</b>
          {requests.map((r) => (
            <p key={r.id}>
              §{r.id} · {r.text}
            </p>
          ))}
        </div>
      </div>
      <div className="section-title">
        <h3>Review impact</h3>
      </div>
      <p>{summary}</p>
      {!!rows.length && (
        <p className="foot">
          Statuses compare the last saved decision with the later cutoff.
          Opening a finding uses that snapshot. Unsaved edits are excluded.
        </p>
      )}
      {!!rows.length && (
        <div className="paper impact-list">
          {rows.map((f) => (
            <div key={f.id}>
              <div>
                <b>
                  §{f.id} · {f.title}
                </b>
                <small>
                  {[
                    f.detail,
                    changed && f.trackHolder ? "Affected by change" : "",
                    path(f.id),
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </small>
                <p>{note(f.id)}</p>
                {includeNotes && f.prior?.note && (
                  <p className="saved-note">{f.prior.note}</p>
                )}
              </div>
              <span className={"review-tag " + f.status.toLowerCase()}>
                {f.status}
              </span>
              <button
                className="screen"
                aria-label={"Review §" + f.id + " at later cutoff"}
                onClick={() => open({ effective, cutoff }, f.id)}
              >
                Review <ArrowRight />
              </button>
            </div>
          ))}
        </div>
      )}
      <div className="memo-actions screen">
        <label className="check">
          <input
            type="checkbox"
            checked={includeNotes}
            onChange={(e) => include(e.target.checked)}
          />
          Include saved notes
        </label>
        <a
          href={
            "?" +
            new URLSearchParams({
              view: "evidence",
              effective,
              baseline,
              cutoff,
            })
          }
          target="_blank"
          rel="noreferrer"
        >
          Open dated link <ArrowUpRight />
        </a>
        <button className="quiet" onClick={download}>
          <DownloadSimple />
          Download memo
        </button>
        <button className="primary" onClick={() => window.print()}>
          <Printer />
          Print or save PDF
        </button>
      </div>
      <div className="print-sources">
        {sources.map((k) => (
          <p key={k}>
            {docs[k]} · {after.urls[k]}
          </p>
        ))}
        License SHA-256 {after.sha}
      </div>
    </>
  );
}
