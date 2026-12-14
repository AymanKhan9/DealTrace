import { useState, useRef } from "react";
import {
  ArrowRight,
  ArrowUpRight,
  FileText,
  UploadSimple,
  WarningCircle,
  CheckCircle,
} from "@phosphor-icons/react";
import {
  hashText,
  isActive,
  partyName,
  project,
  suggest,
  validateClaim,
  type DocumentClaim,
  type ClaimInput,
  type RoomCase,
} from "./room";
import type { Case, Params } from "./review";
import { displayDate as fmt } from "./changes";

export function Conflicts({ data }: { data: RoomCase }) {
  return (
    <div className="conflict-box">
      {data.issues.map((issue, i) => (
        <article key={i} className="paper">
          <strong>
            <WarningCircle />
            {issue.kind}
          </strong>
          <p>{issue.detail}</p>
          <div className="competing">
            {issue.rows.map((r, j) => (
              <div key={j}>
                <b>
                  {partyName(r, data.all)} → {r.name}
                </b>
                <small>
                  {fmt(r.when)} · {r.partial ? "Limited scope" : "Full right"} ·
                  Available {fmt(r.available)}
                </small>
                <p>{r.note}</p>
                <a target="_blank" rel="noreferrer" href={data.urls[r.source]}>
                  {r.section}
                  <ArrowUpRight />
                </a>
              </div>
            ))}
          </div>
        </article>
      ))}
    </div>
  );
}
type Props = {
  full: Case;
  docs: DocumentClaim[];
  data: RoomCase;
  dates: Params;
  save: (docs: DocumentClaim[]) => boolean;
  change: (p: Params) => void;
  go: (page: number) => void;
  active: boolean;
};
function GraphCopy({
  docs,
  enabled,
}: {
  docs: DocumentClaim[];
  enabled: boolean;
}) {
  const [message, set] = useState(""),
    [busy, working] = useState(false);
  const claims = docs.filter(isActive);
  async function store() {
    working(true);
    set("");
    try {
      const res = await fetch("/api/inbox/index", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          claims: claims.map(({ history, ...claim }) => claim),
        }),
      });
      if (!res.ok) throw Error();
      const receipt = await res.json();
      if (
        !Array.isArray(receipt.verified) ||
        !claims.every((d) => receipt.verified.includes(d.id))
      )
        throw Error();
      set(
        "Verified " +
          receipt.verified.length +
          " transfer records · " +
          receipt.namespace,
      );
    } catch {
      set("Could not verify this snapshot. The browser records are unchanged.");
    } finally {
      working(false);
    }
  }
  if (!claims.length) return null;
  return (
    <details>
      <summary>Local graph snapshot · {claims.length} active</summary>
      <p>
        Index the original case notes and all active inbox texts through
        SelfGraph in the local HydraDB store. Each snapshot is separate. Later
        withdrawals leave previous snapshots intact.
      </p>
      {enabled ? (
        <button className="quiet" disabled={busy} onClick={store}>
          {busy ? "Indexing…" : "Index and verify in HydraDB"}
        </button>
      ) : (
        <small>
          Browser mode · Database indexing becomes available after the benchmark
          and the next app start.
        </small>
      )}
      {message && <p role="status">{message}</p>}
    </details>
  );
}
const makeExample = (party: string) =>
  "ILLUSTRATIVE TRANSFER · Fictional example for testing only\n\nRegnum Corp. hereby assigns the exclusive US commercialization license for leronlimab in HIV treatment to " +
  party +
  " effective January 10, 2022.";
export function Inbox({
  full,
  docs,
  data,
  dates,
  save,
  change,
  go,
  active,
}: Props) {
  const [title, name] = useState(""),
    [text, write] = useState(""),
    [entry, edit] = useState<ClaimInput>(),
    [sample, example] = useState(false),
    [error, fail] = useState(""),
    [message, notice] = useState(""),
    [busy, wait] = useState(false);
  const [selection, select] = useState(
    new URLSearchParams(location.search).get("source") ?? "",
  );
  const [reason, setReason] = useState("");
  const [confirmed, confirm] = useState(false);
  const [reading, read] = useState(false);
  const seq = useRef(0);
  function reset() {
    edit(undefined);
    notice("");
    fail("");
    confirm(false);
  }
  function put(t: string, label: string, demo = false) {
    reset();
    seq.current++;
    read(false);
    name(label);
    write(t);
    example(demo || t.startsWith("ILLUSTRATIVE TRANSFER"));
  }
  async function load(f: File) {
    const token = ++seq.current;
    reset();
    read(true);
    try {
      if (f.size > 250000) throw Error();
      const t = new TextDecoder("utf-8", { fatal: true }).decode(
        await f.arrayBuffer(),
      );
      if (seq.current === token) put(t, f.name.slice(0, 120));
    } catch {
      if (seq.current === token) fail("Choose a UTF-8 text file under 250 KB.");
    } finally {
      if (seq.current === token) read(false);
    }
  }
  if (!active) return null;
  function patch(p: Partial<ClaimInput>) {
    edit({ ...entry!, ...p });
    fail("");
    confirm(false);
  }
  function preview() {
    try {
      if (
        !text.trim() ||
        text.includes("\0") ||
        new TextEncoder().encode(text).length > 250000
      )
        throw Error("Enter UTF-8 text up to 250 KB.");
      reset();
      edit({
        ...suggest(text),
        ...(sample ? { available: "2022-01-14" } : {}),
      });
    } catch (e) {
      fail((e as Error).message);
    }
  }
  function claim(form: ClaimInput, id: string): DocumentClaim {
    validateClaim(form, text);
    if (!title.trim()) throw Error("Name this source.");
    return {
      ...form,
      from: form.from.trim(),
      to: form.to.trim(),
      text,
      id,
      title: title.trim(),
      offset: text.indexOf(form.quote),
      created: new Date().toISOString(),
      history: [],
      example: sample,
    };
  }
  const focus = (d: DocumentClaim) => ({
    effective: dates.effective > d.effective ? dates.effective : d.effective,
    cutoff: dates.cutoff > d.available ? dates.cutoff : d.available,
  });
  let projected: RoomCase | undefined;
  if (entry)
    try {
      const d = claim(entry, "doc-preview");
      projected = project(full, [...docs, d], focus(d));
    } catch {
      /* Validation appears on submit. */
    }
  async function add() {
    if (!entry || busy || !confirmed) return;
    wait(true);
    try {
      const d = claim(entry, "doc-" + (await hashText(text)));
      if (docs.some((v) => v.id === d.id))
        throw Error(
          "This source is already in the inbox. Inspect its record below.",
        );
      if (!save([d, ...docs])) return;
      put("", "");
      select(d.id);
      setReason("");
      change(focus(d));
      notice(
        "Added " + d.title + " · The timeline now includes the transfer dates.",
      );
    } catch (e) {
      fail((e as Error).message);
    } finally {
      wait(false);
    }
  }
  const current = docs.find((d) => d.id === selection) ?? docs[0];
  function toggle(d: DocumentClaim) {
    if (!reason.trim()) return;
    const history = [
      ...d.history,
      {
        at: new Date().toISOString(),
        active: !isActive(d),
        reason: reason.trim(),
      },
    ];
    if (save(docs.map((v) => (v.id === d.id ? { ...v, history } : v)))) {
      setReason("");
      notice(
        isActive(d)
          ? "Source withdrawn. History retained."
          : "Source restored.",
      );
    }
  }
  return (
    <div className="desk">
      <span className="eyebrow">CytoDyn · Assignment records</span>
      <h1>Evidence inbox</h1>
      <p>
        Review a transfer of the US commercialization right for leronlimab in
        HIV treatment. Add one transfer per document.
      </p>
      <div className="room-bar">
        <span>
          Rights on <b>{dates.effective}</b> · Evidence through{" "}
          <b>{dates.cutoff}</b>
        </span>
        <button onClick={() => go(0)}>
          Open timeline <ArrowRight />
        </button>
      </div>
      {message && (
        <p className="notice" role="status">
          {message}
        </p>
      )}
      {data.issues.length > 0 && (
        <div className="warning">
          <WarningCircle />
          <div>
            <b>Review required · {data.issues.length}</b>
            <p>
              The evidence needs reconciliation. Inspect the source records
              before relying on the timeline.
            </p>
            <button onClick={() => go(8)}>
              Compare claims <ArrowRight />
            </button>
          </div>
        </div>
      )}
      <section className="paper inbox-editor">
        <div className="bar">
          <h3>Add an assignment</h3>
          <div className="desk-buttons">
            {["Juniper Life LLC", "Harbor Bio LLC"].map((v, i) => (
              <button
                disabled={busy}
                className="quiet"
                key={v}
                onClick={() =>
                  put(
                    makeExample(v),
                    i ? "Example B · Harbor" : "Example A · Juniper",
                    true,
                  )
                }
              >
                Example {i ? "B" : "A"}
              </button>
            ))}
          </div>
        </div>
        <fieldset disabled={busy}>
          <label
            className="drop"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => {
              e.preventDefault();
              if (!busy && e.dataTransfer.files[0])
                void load(e.dataTransfer.files[0]);
            }}
          >
            <UploadSimple />
            Drop a public .txt file or choose a file
            <input
              type="file"
              accept=".txt,text/plain"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void load(f);
                e.target.value = "";
              }}
            />
          </label>
          <label>
            Source title
            <input
              value={title}
              maxLength={120}
              placeholder="Assignment exhibit"
              onChange={(e) => {
                name(e.target.value);
                confirm(false);
              }}
            />
          </label>
          <label>
            Document text
            <textarea
              rows={4}
              value={text}
              placeholder="Paste the assignment text, including the parties and effective date."
              onChange={(e) => put(e.target.value, title, sample)}
            />
          </label>
          <div className="bar">
            <small>
              {sample
                ? "Fictional example · Withdraw after testing."
                : "Local browser storage · Public text only · 250 KB per file"}
            </small>
            <button
              className="primary"
              disabled={!text.trim() || reading}
              onClick={preview}
            >
              Extract transfer <ArrowRight />
            </button>
          </div>
          {entry && (
            <div className="proposal">
              <b>Check the suggested transfer</b>
              <p>
                Verify the operative language, party names and dates. Copy an
                exact excerpt if the suggestion missed a detail.
              </p>
              <div className="desk-grid">
                <label>
                  Assignor
                  <input
                    maxLength={120}
                    value={entry.from}
                    onChange={(e) => patch({ from: e.target.value })}
                  />
                </label>
                <label>
                  Assignee
                  <input
                    maxLength={120}
                    value={entry.to}
                    onChange={(e) => patch({ to: e.target.value })}
                  />
                </label>
                <label>
                  Effective date
                  <input
                    type="date"
                    value={entry.effective}
                    onChange={(e) => patch({ effective: e.target.value })}
                  />
                </label>
                <label>
                  Evidence received
                  <input
                    type="date"
                    value={entry.available}
                    onChange={(e) => patch({ available: e.target.value })}
                  />
                </label>
              </div>
              <label>
                Right transferred
                <select
                  value={entry.scope}
                  onChange={(e) =>
                    patch({ scope: e.target.value as ClaimInput["scope"] })
                  }
                >
                  <option value="full">Full US commercialization right</option>
                  <option value="partial">
                    Partial, different or uncertain scope
                  </option>
                </select>
              </label>
              <label>
                Verbatim excerpt
                <textarea
                  rows={4}
                  maxLength={2500}
                  value={entry.quote}
                  onChange={(e) => patch({ quote: e.target.value })}
                />
              </label>
              {projected && (
                <div className="preview-record">
                  <b>Preview · {projected.holder ?? "Unresolved"}</b>
                  <p>
                    {projected.issues.length
                      ? projected.issues.map((r) => r.kind).join(" · ")
                      : "Connected to the recorded path"}
                  </p>
                </div>
              )}
              <label className="check">
                <input
                  type="checkbox"
                  checked={confirmed}
                  onChange={(e) => confirm(e.target.checked)}
                />
                I checked the parties, dates and scope against this document.
              </label>
              <button
                className="primary"
                disabled={!confirmed || busy}
                onClick={add}
              >
                <CheckCircle />
                Confirm and add
              </button>
            </div>
          )}
          {error && (
            <p className="warning" role="alert">
              {error}
            </p>
          )}
        </fieldset>
      </section>
      <div className="section-title">
        <h3>Source register</h3>
        <small>{docs.length} local · 3 original</small>
      </div>
      {full.graph_store?.store === "ship" ? (
        <p className="review-notice">
          The Ship collection is read-only. New sources stay in this browser.
        </p>
      ) : (
        <GraphCopy
          key={docs
            .filter(isActive)
            .map((d) => d.id)
            .join("/")}
          enabled={!!full.inbox_store}
          docs={docs}
        />
      )}
      {selection && !docs.some((d) => d.id === selection) && (
        <p role="alert">This linked source is unavailable in this browser.</p>
      )}
      {current && (
        <div className="register">
          <div className="review-list">
            {docs.map((d) => (
              <button
                key={d.id}
                aria-pressed={d === current}
                onClick={() => {
                  select(d.id);
                  setReason("");
                }}
              >
                <b>{d.title}</b>
                <small>
                  {d.example ? "Example · " : ""}
                  {!isActive(d)
                    ? "Withdrawn"
                    : d.effective > dates.effective ||
                        d.available > dates.cutoff
                      ? "Outside current dates"
                      : "Included"}{" "}
                  · {d.effective}
                </small>
              </button>
            ))}
          </div>
          <article className="paper">
            <h3>{current.title}</h3>
            <b>
              {current.from} → {current.to}
            </b>
            <p>
              Effective {current.effective} · Received {current.available} ·{" "}
              {current.scope === "full" ? "Full right" : "Limited scope"}
            </p>
            <p className="source">
              {current.text.slice(0, current.offset)}
              <mark>{current.quote}</mark>
              {current.text.slice(current.offset + current.quote.length)}
            </p>
            <small>
              Characters {current.offset}-
              {current.offset + current.quote.length} · SHA-256{" "}
              {current.id.slice(4)}
            </small>
            <button
              className="quiet"
              onClick={() => {
                change(focus(current));
                go(0);
              }}
            >
              View applicable dates <ArrowRight />
            </button>
            <details>
              <summary>Source history · {current.history.length + 1}</summary>
              <p>Added {new Date(current.created).toLocaleString()}</p>
              {current.history.map((h) => (
                <p key={h.at}>
                  {h.active ? "Restored" : "Withdrawn"} · {h.reason} ·{" "}
                  {new Date(h.at).toLocaleString()}
                </p>
              ))}
            </details>
            <label>
              Reason for change
              <input
                maxLength={250}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder="Explain why this evidence should change"
              />
            </label>
            <button
              className="quiet"
              disabled={!reason.trim() || busy}
              onClick={() => toggle(current)}
            >
              {isActive(current) ? "Withdraw source" : "Restore source"}
            </button>
          </article>
        </div>
      )}
      <div className="originals">
        {Object.entries(full.urls).map(([id, url]) => (
          <a href={url} target="_blank" rel="noreferrer" key={id}>
            <FileText />
            {
              (
                {
                  license: "License agreement",
                  assignment: "Assignment exhibit",
                  filing: "Regnum 8-K",
                } as Record<string, string>
              )[id]
            }
            <ArrowUpRight />
          </a>
        ))}
      </div>
    </div>
  );
}
