import { useState } from "react";
import {
  ArrowRight,
  CalendarBlank,
  CheckCircle,
  ClockCounterClockwise,
  WarningCircle,
  ArrowUpRight,
  CaretRight,
} from "@phosphor-icons/react";
import {
  decisions,
  type Case,
  type Finding,
  type Draft,
  type Params,
} from "./review";
import "./review.css";

type Props = {
  data: Case;
  dates: Params;
  items: Finding[];
  selected: string;
  draftFor: (id: string) => Draft | undefined;
  setDraft: (id: string, next?: Draft) => void;
  select: (id: string) => void;
  save: (f: Finding, draft: Draft) => boolean;
  busy: boolean;
  openTimeline: () => void;
  descriptions: Record<string, string>;
  deadlines: Record<string, string>;
};
const stamp = (date: string) =>
  new Date(date).toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
function Tag({ item }: { item: Finding }) {
  return (
    <span className={"review-tag " + item.status.toLowerCase()}>
      {item.status === "Reviewed" ? (
        <CheckCircle />
      ) : item.status === "Recheck" ? (
        <ClockCounterClockwise />
      ) : null}
      {item.status}
    </span>
  );
}
function Editor({
  item,
  save,
  busy,
  data,
  draftFor,
  setDraft,
}: Pick<Props, "save" | "busy" | "data" | "draftFor" | "setDraft"> & {
  item: Finding;
}) {
  const draft: Draft = {
    decision: item.status === "Recheck" ? "Open" : item.status,
    owner: item.prior?.owner ?? "",
    due: item.prior?.due ?? "",
    note: item.prior?.note ?? "",
    trackHolder: item.trackHolder,
  };
  const pending = draftFor(item.id);
  const fields = pending ?? draft;
  const patch = (part: Partial<Draft>) =>
    setDraft(item.id, { ...fields, ...part });
  const canReview =
    !!data.sections[item.id] &&
    data.chain.length > 0 &&
    (!fields.trackHolder || (!!data.holder && !data.issues?.length));
  return (
    <form
      className="review-form"
      onSubmit={(e) => {
        e.preventDefault();
        save(item, fields);
      }}
    >
      <div className="review-fields">
        <label>
          Assigned to
          <input
            placeholder="Name or team"
            maxLength={80}
            value={fields.owner}
            onChange={(e) => patch({ owner: e.target.value })}
          />
        </label>
        <label>
          Review by
          <input
            type="date"
            value={fields.due}
            onChange={(e) => patch({ due: e.target.value })}
          />
        </label>
        <label>
          Decision
          <select
            value={fields.decision}
            onChange={(e) =>
              patch({ decision: e.target.value as Draft["decision"] })
            }
          >
            {decisions.map((s) => (
              <option key={s} disabled={s === "Reviewed" && !canReview}>
                {s}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label>
        Review note
        <textarea
          rows={3}
          value={fields.note}
          maxLength={2000}
          placeholder="Record the finding or the evidence still needed."
          onChange={(e) => patch({ note: e.target.value })}
        />
      </label>
      <label className="check">
        <input
          type="checkbox"
          checked={fields.trackHolder}
          disabled={item.id === "2.1"}
          onChange={(e) => patch({ trackHolder: e.target.checked })}
        />
        Recheck if licensee evidence changes
      </label>
      {!canReview && (
        <small>
          Resolve missing or conflicting evidence before marking this finding
          reviewed.
        </small>
      )}
      <div className="bar">
        {pending ? (
          <>
            <small>Unsaved · Excluded from CSV</small>
            <button
              type="button"
              className="quiet"
              onClick={() => setDraft(item.id)}
            >
              Discard edits
            </button>
          </>
        ) : (
          <small>Saved in this browser only. Review dates are internal.</small>
        )}
        <button
          className="primary"
          disabled={busy || (!canReview && fields.decision === "Reviewed")}
        >
          <CheckCircle /> Save review
        </button>
      </div>
    </form>
  );
}
export function ReviewQueue({
  data,
  dates,
  items,
  selected,
  select,
  draftFor,
  setDraft,
  save,
  busy,
  openTimeline,
  descriptions,
  deadlines,
}: Props) {
  const [filter, setFilter] = useState("All");
  const filtered = items.filter(
    (f) =>
      filter === "All" ||
      (filter === "Outstanding"
        ? f.status !== "Reviewed"
        : f.status === filter),
  );
  const active = filtered.find((f) => f.id === selected) ?? filtered[0];
  const old = active?.prior;
  return (
    <div className="reviews">
      <span className="eyebrow">Licensing diligence</span>
      <h1>Review queue</h1>
      <p>
        Track findings and follow up when the evidence changes. A reviewed
        finding records your assessment, not a legal opinion.
      </p>
      <div className="review-context">
        <CalendarBlank />
        <span>
          Rights on <b>{dates.effective}</b>
        </span>
        <span>
          Evidence through <b>{dates.cutoff}</b>
        </span>
        <button onClick={openTimeline}>
          Change dates <ArrowRight />
        </button>
      </div>
      <div className="chips">
        {["All", "Outstanding", "Recheck", "Reviewed"].map((f) => (
          <button
            key={f}
            aria-pressed={filter === f}
            className={filter === f ? "on" : ""}
            onClick={() => setFilter(f)}
          >
            {f} ·{" "}
            {
              items.filter(
                (i) =>
                  f === "All" ||
                  (f === "Outstanding"
                    ? i.status !== "Reviewed"
                    : i.status === f),
              ).length
            }
          </button>
        ))}
      </div>
      {active ? (
        <div className="review-layout">
          <div className="review-list">
            {filtered.map((f) => (
              <button
                key={f.id}
                aria-pressed={f.id === active.id}
                onClick={() => select(f.id)}
              >
                <span className="bar">
                  <small>§{f.id}</small>
                  <Tag item={f} />
                </span>
                <b>{f.title}</b>
                <small>
                  {draftFor(f.id) ? "Unsaved · " : ""}
                  {f.prior?.owner || "Unassigned"}
                  {f.prior?.due ? " · Due " + f.prior.due : ""}
                </small>
              </button>
            ))}
          </div>
          <section className="paper review-detail">
            <div className="bar">
              <span className="eyebrow">
                §{active.id} ·{" "}
                {active.trackHolder ? "Licensee dependent" : "Clause review"}
              </span>
              <Tag item={active} />
            </div>
            <h3>{active.title}</h3>
            <p>
              {active.id === "2.1"
                ? "Confirm the party holding the US commercialization license and request any missing transfer documents."
                : (descriptions[active.id] ??
                  "Review this section and record your findings.")}
            </p>
            {deadlines[active.id] && (
              <p>
                <b>Deadline basis · </b>
                {deadlines[active.id]}
              </p>
            )}
            {old && (active.chainChanged || active.sourceChanged) && (
              <div className="warning">
                <WarningCircle />
                <div>
                  <b>Evidence changed since {stamp(old.timestamp)}</b>
                  {active.chainChanged && (
                    <p>
                      {old.holder === data.holder
                        ? "The supporting records changed for " +
                          (data.holder ?? "this right") +
                          "."
                        : (old.holder ?? "No holder") +
                          " → " +
                          (data.holder ?? "No supporting record")}
                    </p>
                  )}
                  {active.additions.map((e) => (
                    <p key={e.source + e.when}>
                      Added · {e.when} ·{" "}
                      <a
                        href={data.urls[e.source]}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {e.section}
                        <ArrowUpRight />
                      </a>
                      <br />
                      {e.note}
                    </p>
                  ))}
                  {active.exclusions > 0 && (
                    <p>
                      Outside the current view · {active.exclusions} previously
                      visible {active.exclusions === 1 ? "record" : "records"}
                    </p>
                  )}
                  {active.sourceChanged && (
                    <p>The clause or a supporting reference changed.</p>
                  )}
                  <p>
                    Earlier view · {old.effective} with evidence through{" "}
                    {old.cutoff}
                  </p>
                </div>
              </div>
            )}
            {active.trackHolder && (
              <div className="review-chain">
                <small>Current evidence path</small>
                <div>
                  {data.chain.map((e, i) => (
                    <span key={e.when + e.name}>
                      {i > 0 && <CaretRight />}
                      <a
                        href={data.urls[e.source]}
                        target="_blank"
                        rel="noreferrer"
                        title={e.section + " · " + e.when}
                      >
                        {e.name}
                        <ArrowUpRight />
                      </a>
                    </span>
                  ))}
                  {!data.chain.length && "No supporting record"}
                </div>
                {data.chain.some((e) => /recital/i.test(e.section)) && (
                  <p>
                    Only a later recital supports the first transfer. Request
                    the 2020 instrument.
                  </p>
                )}
              </div>
            )}
            {active.id === "1.27" && data.redacted && (
              <p className="review-gap">
                Redacted definition · Obtain the complete exhibit.
              </p>
            )}
            <details key={active.id}>
              <summary>Read source and references</summary>
              {[
                ...new Set([
                  ...(data.paths[active.id] ?? []).map((e) => e.start),
                  active.id,
                ]),
              ].map((id) => {
                const c = data.sections[id];
                return (
                  <div key={id}>
                    <small>
                      §{id} ·{" "}
                      {c
                        ? "Characters " +
                          c.start +
                          "-" +
                          (c.start + c.text.length)
                        : "Unavailable"}
                    </small>
                    <p className="source">{c?.text}</p>
                  </div>
                );
              })}
              <a href={data.urls.license} target="_blank" rel="noreferrer">
                Open original license <ArrowUpRight />
              </a>
            </details>
            <Editor
              key={active.id + ":" + active.history.length}
              item={active}
              draftFor={draftFor}
              setDraft={setDraft}
              data={data}
              save={save}
              busy={busy}
            />
            {old && (
              <details key={"history" + active.id}>
                <summary>Decision history · {active.history.length}</summary>
                {active.history
                  .slice()
                  .reverse()
                  .map((e, i) => (
                    <div className="review-record" key={i}>
                      <b>
                        {e.decision} · {e.owner || "Unassigned"}
                      </b>
                      <small>
                        {stamp(e.timestamp)}
                        {e.due ? " · Due " + e.due : ""}
                      </small>
                      <p>{e.note}</p>
                      <small>
                        {e.trackHolder
                          ? (e.holder ?? "Unknown holder") + " · "
                          : ""}
                        Effective {e.effective} · Cutoff {e.cutoff} · License{" "}
                        {e.sha.slice(0, 10)}
                      </small>
                    </div>
                  ))}
              </details>
            )}
          </section>
        </div>
      ) : (
        <section className="paper">
          <h3>No findings in this view</h3>
          <p>Choose All to see the full schedule.</p>
        </section>
      )}
    </div>
  );
}
