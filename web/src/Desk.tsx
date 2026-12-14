import { Brand, Theme } from "./Brand";
import { useState, useEffect, useRef, type ReactNode } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowSquareOut,
  CaretRight,
  DownloadSimple,
  FileText,
  FilePlus,
  ShieldCheck,
  CheckCircle,
  ClockCounterClockwise,
  Scales,
  LockSimple,
  FolderOpen,
  X,
  WarningCircle,
  GitBranch,
  SealCheck,
  Check,
  ArrowClockwise,
  ListChecks,
  UploadSimple,
  PaperPlaneTilt,
  Quotes,
  Files,
} from "@phosphor-icons/react";
import "./desk5.css";

type ChangePreview = {
  source: string;
  role: string;
  quote: string;
  changes: {
    topic: string;
    label: string;
    before: string;
    after: string;
    warnings: string[];
  }[];
  reopens: number;
  unchanged: number;
  dates: string[];
};
type Citation = {
  start: number;
  end: number;
  quote: string;
  raw_start: number;
  raw_end: number;
};
type Source = {
  id: string;
  name: string;
  arrival: string;
  bytes: number;
  text_hash: string;
  normalizer: string;
};
type Proposal = {
  role: string;
  start: number;
  end: number;
  sender: string;
  recipient: string;
  effective: string;
  section: string;
};
type Detail = Source & { text: string; suggestions: Proposal[] };
type Fact = Proposal & {
  right: string;
  id: string;
  source: string;
  label: string;
  evidence: Citation[];
  arrival: string;
  target: string;
  analyst: string;
  executed: string;
  filed: string;
};
type Finding = {
  key: string;
  topic: string;
  right: string;
  label: string;
  section: string;
  path: string[];
  value: string;
  status: string;
  review?: {
    reviewer: string;
    note: string;
    value: string;
    self_reviewed: boolean;
  };
  requests: string[];
  flags: string[];
};
type Impact = {
  unchanged: number;
  checked: number;
  reopened: {
    key: string;
    label: string;
    asof: string;
    before: string;
    after: string;
  }[];
};
type Audit = {
  kind: string;
  at: string;
  seq: number;
  summary: string;
  impact: Impact | null;
  note: string;
  hash: string;
};
type State = {
  docs: Source[];
  facts: Fact[];
  rows: Finding[];
  history: Audit[];
  rev: number;
  asof: string;
  cutoff: string;
  room: string;
};
const roles: Record<string, string> = {
  grant: "Grant a right",
  assignment: "Full assignment",
  restriction: "Consent clause",
  consent: "Consent evidence",
  recital: "Recital only",
  partial: "Partial transfer",
  conditional: "Conditional or disputed",
};
const topics: Record<string, string> = {
  holder: "Recorded holder",
  scope: "Original grant",
  consent: "Consent evidence",
};
const statuses: Record<string, string> = {
  open: "To review",
  approved: "Approved",
  requested: "Requested",
  reopened: "Reopened",
};
const today = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
  .toISOString()
  .slice(0, 10);
const practiceDate = "2026-06-30";
const fmt = (s: string) =>
  s
    ? new Date(s + "T12:00:00").toLocaleDateString("en-GB", {
        day: "numeric",
        month: "short",
        year: "numeric",
      })
    : "Undated";
const short = (s: string) => s.slice(0, 10) + "…" + s.slice(-6);
const topicOf = (role: string) =>
  role === "consent" || role === "restriction" ? "consent" : "holder";
async function api(path: string, init?: RequestInit) {
  const r = await fetch(path, { ...init, cache: "no-store" });
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw Error(
      typeof e.detail === "string"
        ? e.detail
        : e.detail?.[0]?.msg ||
            "Could not reach the local ledger or HydraDB. Refresh before trying again.",
    );
  }
  return r.json();
}
function Modal({
  title,
  close,
  children,
}: {
  title: string;
  close: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current!;
    el.showModal();
    return () => el.close();
  }, []);
  return (
    <dialog ref={ref} aria-label={title} onCancel={close}>
      <div className="d-line">
        <h2>{title}</h2>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  );
}

function ImpactLog({ impact }: { impact: Impact }) {
  return (
    <div className="d-impact">
      <strong>
        <GitBranch /> {impact.reopened.length} reopened · {impact.unchanged}{" "}
        unchanged
      </strong>
      {impact.reopened.map((r) => (
        <div key={r.key + r.asof}>
          <b>
            {r.label} / {topics[r.key.split(":")[1]]} · {fmt(r.asof)}
          </b>
          <div>
            {r.before} → {r.after}
          </div>
        </div>
      ))}
      <small>
        HydraDB traced {impact.checked} linked reviews. The ledger cross-check
        passed.
      </small>
    </div>
  );
}
function DocProof({
  fact,
  doc,
  open,
  withdraw,
}: {
  fact: Fact;
  doc: Source;
  open: (id: string, c: Citation) => void;
  withdraw: () => void;
}) {
  return (
    <div className="d-proof">
      <div className="d-line">
        <strong>{fact.role === "grant" ? "Grant" : roles[fact.role]}</strong>
        <small>{fmt(fact.effective)}</small>
      </div>
      {fact.sender && (
        <div>
          {fact.sender} → {fact.recipient}
        </div>
      )}
      <button className="d-cite" onClick={() => open(doc.id, fact.evidence[0])}>
        <span>{fact.evidence[0].quote}</span>
        <small>
          <FileText />
          {doc.name} · {fact.start}-{fact.end}
          <ArrowSquareOut />
        </small>
      </button>
      {fact.evidence.slice(1).map((c) => (
        <button
          key={c.start}
          className="d-link"
          onClick={() => open(doc.id, c)}
        >
          <Quotes /> {c.quote} <ArrowSquareOut />
        </button>
      ))}
      <details>
        <summary>Record details</summary>
        <p>
          Confirmed by {fact.analyst} · Arrived {fmt(doc.arrival)}
          {fact.executed && " · Executed " + fmt(fact.executed)}
          {fact.filed && " · Filed " + fmt(fact.filed)}
        </p>
        <small>
          Raw bytes {fact.evidence[0].raw_start}-{fact.evidence[0].raw_end} ·
          SHA-256
        </small>
        <code>{doc.id}</code>
        <button className="d-remove" onClick={withdraw}>
          Withdraw this confirmation
        </button>
      </details>
    </div>
  );
}

type Submit = (
  endpoint: string,
  fields: object,
  next?: (state: State, result: any) => void,
) => void;
function Reader({
  doc,
  state,
  cite,
  person,
  setPerson,
  submit,
  busy,
  back,
  done,
}: {
  doc: Detail;
  state: State;
  cite?: Citation;
  person: string;
  setPerson: (s: string) => void;
  submit: Submit;
  busy: boolean;
  back: () => void;
  done: (s: State, f: Fact) => void;
}) {
  const rights = state.facts.filter((f) => f.role === "grant");
  const already = (p: Proposal) =>
    state.facts.filter(
      (f) => f.source === doc.id && f.start === p.start && f.end === p.end,
    );
  const defaults: Proposal = {
    role: rights.length ? "assignment" : "grant",
    sender: "",
    recipient: "",
    effective: "",
    start: 0,
    end: 0,
    section: "",
  };
  const initial =
    doc.suggestions.find((p) => !already(p).length) ||
    doc.suggestions[0] ||
    defaults;
  const [selection, select] = useState<Proposal>(
    cite ? { ...defaults, ...cite } : initial,
  );
  const [right, link] = useState(
    state.room === "practice" ? rights[0]?.right || "" : "",
  );
  const [target, support] = useState("");
  const [label, scope] = useState("");
  const [filed, file] = useState("");
  const [executed, sign] = useState("");
  const [picking, pick] = useState(false);
  const [error, showError] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const mark = useRef<HTMLElement>(null);
  const { role, start, end } = selection;
  const grant = role === "grant",
    moves = grant || role === "assignment";
  const units = useRef({ text: "", points: [] as string[] });
  if (units.current.text !== doc.text)
    units.current = {
      text: doc.text,
      points:
        /[\uD800-\uDBFF]/u.test(doc.text) ||
        /[\u{10000}-\u{10FFFF}]/u.test(doc.text)
          ? Array.from(doc.text)
          : [],
    };
  const part = (a: number, b?: number) =>
    units.current.points.length
      ? units.current.points.slice(a, b).join("")
      : doc.text.slice(a, b);
  useEffect(() => {
    if (!picking && mark.current)
      mark.current.parentElement!.scrollTop = Math.max(
        0,
        mark.current.offsetTop - 100,
      );
  }, [picking, start, end]);
  const change = (patch: Partial<Proposal>) =>
    select({ ...selection, ...patch });
  const choose = (p: Proposal) => {
    select(p);
    support("");
    sign("");
    file("");
    pick(false);
    showError("");
  };
  const transfer = state.facts.filter(
    (f) => f.role === "assignment" && f.right === right,
  );
  function takeSelection() {
    const t = input.current!;
    const indices = [t.selectionStart, t.selectionEnd].map(
      (i) => [...t.value.slice(0, i)].length,
    );
    if (indices[1] === indices[0] || indices[1] - indices[0] > 6000) {
      showError("Select between 1 and 6,000 characters in the document.");
      return;
    }
    choose({ ...defaults, start: indices[0], end: indices[1] });
  }
  return (
    <>
      <div className="d-line d-back">
        <button className="d-link" onClick={back}>
          <ArrowLeft /> Return
        </button>
        <small>
          {doc.normalizer} · UTF-8 · {doc.bytes.toLocaleString()} bytes
        </small>
      </div>
      <div className="d-grid d-reading">
        <section className="d-card">
          <div className="d-pad d-line">
            <div>
              <h2>{doc.name}</h2>
              <small>
                Arrived {fmt(doc.arrival)} · SHA-256 {short(doc.id)}
              </small>
            </div>
            {!cite && (
              <button className="d-btn" onClick={() => pick(!picking)}>
                {picking ? "Cancel selection" : "Select text"}
              </button>
            )}
          </div>
          {picking ? (
            <>
              <textarea
                className="d-source"
                ref={input}
                readOnly
                aria-label="Original text"
                value={doc.text}
              />
              <div className="d-pad">
                <button className="d-btn primary" onClick={takeSelection}>
                  Use selected text
                </button>
                {error && <div role="alert">{error}</div>}
              </div>
            </>
          ) : (
            <div className="d-source">
              {part(0, start)}
              <mark ref={mark}>{part(start, end)}</mark>
              {part(end)}
            </div>
          )}
          <details className="d-pad">
            <summary>Source integrity</summary>Original file · SHA-256
            <code>{doc.id}</code>Normalized text · SHA-256
            <code>{doc.text_hash}</code>
          </details>
        </section>
        {cite ? (
          <section className="d-card d-pad">
            <div className="d-kicker">Source citation</div>
            <h2>Exact excerpt</h2>
            <p className="d-quote">{cite.quote}</p>
            <p>
              Characters {start}-{end} · Raw bytes {cite.raw_start}-
              {cite.raw_end}
            </p>
            <small>Offsets are zero-based. The end offset is excluded.</small>
          </section>
        ) : (
          <section className="d-card d-pad">
            <div className="d-kicker">Analyst confirmation</div>
            <h2>Review the evidence</h2>
            {doc.suggestions.length > 0 && (
              <label>
                Suggested passages
                <select
                  value={doc.suggestions.findIndex(
                    (p) => p.start === start && p.end === end,
                  )}
                  onChange={(e) => choose(doc.suggestions[+e.target.value])}
                >
                  <option value="-1" disabled>
                    Manual selection
                  </option>
                  {doc.suggestions.map((p, i) => (
                    <option key={i} value={i}>
                      {i + 1}. {roles[p.role]} ·{" "}
                      {p.section ? "§" + p.section : "at " + p.start}
                      {already(p).length ? " · linked" : ""}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {end === start ? (
              <p>
                No clear passage found. Select a sentence in the source to
                continue.
              </p>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  submit(
                    "/preview",
                    {
                      ...selection,
                      source: doc.id,
                      analyst: person,
                      effective: selection.effective || null,
                      executed: executed || null,
                      filed: filed || null,
                      label: grant ? label : "",
                      right: grant ? "" : right,
                      target: role === "consent" ? target : "",
                      sender: moves ? selection.sender : "",
                      recipient: moves ? selection.recipient : "",
                    },
                    done,
                  );
                }}
              >
                <div className="d-quote">{part(start, end)}</div>
                <label>
                  Evidence type
                  <select
                    value={role}
                    onChange={(e) => change({ role: e.target.value })}
                  >
                    {Object.entries(roles).map(([k, t]) => (
                      <option key={k} value={k}>
                        {t}
                      </option>
                    ))}
                  </select>
                </label>
                {grant ? (
                  <div className="d-pair">
                    <label>
                      Section
                      <input
                        required
                        value={selection.section}
                        placeholder="2.1"
                        onChange={(e) => change({ section: e.target.value })}
                      />
                    </label>
                    <label>
                      Analyst label · right and territory
                      <input
                        required
                        value={label}
                        placeholder="US sales"
                        onChange={(e) => scope(e.target.value)}
                      />
                    </label>
                  </div>
                ) : (
                  <label>
                    Link to the affected right
                    <select
                      required
                      value={right}
                      onChange={(e) => {
                        link(e.target.value);
                        support("");
                      }}
                    >
                      <option value="">
                        {rights.length
                          ? "Choose a right"
                          : "Register a grant first"}
                      </option>
                      {rights.map((f) => (
                        <option value={f.right} key={f.right}>
                          §{f.section} · {f.label} ·{" "}
                          {state.docs.find((d) => d.id === f.source)?.name}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {role === "consent" && (
                  <label>
                    Transfer covered by consent
                    <select
                      value={target}
                      required
                      onChange={(e) => support(e.target.value)}
                    >
                      <option value="">Choose a transfer</option>
                      {transfer.map((f) => (
                        <option key={f.id} value={f.id}>
                          {f.sender} → {f.recipient} · {fmt(f.effective)}
                        </option>
                      ))}
                    </select>
                  </label>
                )}
                {moves && (
                  <div className="d-pair">
                    <label>
                      From
                      <input
                        required
                        value={selection.sender}
                        onChange={(e) => change({ sender: e.target.value })}
                      />
                    </label>
                    <label>
                      To
                      <input
                        required
                        value={selection.recipient}
                        onChange={(e) => change({ recipient: e.target.value })}
                      />
                    </label>
                  </div>
                )}
                <div className="d-pair">
                  <label>
                    Effective on
                    <input
                      type="date"
                      required={
                        !(role === "conditional" || role === "restriction")
                      }
                      value={selection.effective}
                      onChange={(e) => change({ effective: e.target.value })}
                    />
                  </label>
                  <label>
                    Confirmed by
                    <input
                      required
                      minLength={2}
                      placeholder="Full name"
                      value={person}
                      onChange={(e) => setPerson(e.target.value)}
                    />
                  </label>
                </div>
                <details>
                  <summary>Execution & filing dates</summary>
                  <div className="d-pair">
                    <label>
                      Executed
                      <input
                        type="date"
                        value={executed}
                        onChange={(e) => sign(e.target.value)}
                      />
                    </label>
                    <label>
                      Filed
                      <input
                        type="date"
                        value={filed}
                        onChange={(e) => file(e.target.value)}
                      />
                    </label>
                  </div>
                </details>
                <p>
                  {moves
                    ? "Check the names, date and scope against the entire document. Confirm only an operative, complete grant or transfer."
                    : "This evidence does not change the recorded holder."}
                </p>
                <button
                  className="d-btn primary wide"
                  disabled={busy || picking}
                >
                  <Check />
                  {busy ? "Checking evidence…" : "Preview impact"}
                </button>
              </form>
            )}
          </section>
        )}
      </div>
    </>
  );
}

function Introduction({
  practice,
  enter,
  upload,
  busy,
}: {
  practice: boolean;
  enter: () => void;
  upload: () => void;
  busy: boolean;
}) {
  return (
    <div className="d-grid d-intro">
      <section className="d-card">
        <div className="d-kicker">
          <LockSimple /> {practice ? "Illustrative matter" : "Local matter"}
        </div>
        <h2>
          {practice
            ? "Trace a new transfer"
            : "Start with the signed agreement"}
        </h2>
        <p>
          {practice
            ? "Open a fictional license with two rights, six prior sign-offs and a new assignment to review. The practice room is separate from your own documents."
            : "Import a license, confirm the grant and sign off on the evidence. When an assignment arrives, DealTrace traces which decisions need another look."}
        </p>
        <div className="d-actions">
          <button
            className="d-btn primary"
            disabled={busy}
            onClick={practice ? enter : upload}
          >
            {practice ? <GitBranch /> : <FilePlus />}
            {busy
              ? "Preparing the room…"
              : practice
                ? "Open practice matter"
                : "Import agreement"}
          </button>
          {!practice && (
            <a href="?view=desk&room=practice">
              Try a practice matter <ArrowRight />
            </a>
          )}
        </div>
        <small>
          {practice
            ? "Fictional documents · June 2026"
            : "UTF-8 text or HTML · Up to 5 MiB per document · Stored on this machine"}
        </small>
      </section>
      <section className="d-card d-guide">
        <div className="d-kicker">Review process</div>
        {[
          [
            Files,
            "Link the evidence",
            "Record the section, parties and effective date.",
          ],
          [
            GitBranch,
            "Trace the impact",
            "Compare changed rights with earlier approvals.",
          ],
          [
            SealCheck,
            "Prepare the handoff",
            "Export a verifiable schedule with original sources.",
          ],
        ].map(([Icon, t, d]: any) => (
          <div className="d-guide-row" key={t}>
            <Icon />
            <div>
              <strong>{t}</strong>
              <small>{d}</small>
            </div>
          </div>
        ))}
      </section>
    </div>
  );
}

export function Desk() {
  const practice =
    new URLSearchParams(location.search).get("room") === "practice";
  const base = "/api/desk/" + (practice ? "practice" : "local");
  const [state, set] = useState<State>();
  const [preview, propose] = useState<{
    change: ChangePreview;
    fields: object;
  }>();
  const [asof, as] = useState(practice ? practiceDate : today),
    [cutoff, through] = useState(practice ? practiceDate : today);
  const [mode, tab] = useState("Schedule"),
    [key, focus] = useState("");
  const [busy, wait] = useState(false),
    [error, warn] = useState("");
  const [detail, read] = useState<{ doc: Detail; cite?: Citation }>();
  const [modal, show] = useState(""),
    [reason, explain] = useState("");
  const [person, name] = useState(practice ? "Jamie Chen" : ""),
    [note, write] = useState("");
  const [file, upload] = useState<File>(),
    [arrival, arrived] = useState("");
  const [impact, trace] = useState<Impact>(),
    [filter, choose] = useState("All");
  const [notice, say] = useState("");
  const query = new URLSearchParams({ asof, cutoff }).toString();
  const path = base + "?" + query;
  const rev = state?.rev || 0;
  useEffect(() => {
    let cancelled = false;
    if (!asof || !cutoff) return;
    warn("");
    wait(true);
    api(path)
      .then((x) => {
        if (!cancelled) set(x);
      })
      .catch((e) => {
        if (!cancelled) warn(e.message);
      })
      .finally(() => {
        if (!cancelled) wait(false);
      });
    return () => {
      cancelled = true;
    };
  }, [path]);
  function clear() {
    read(undefined);
    show("");
    warn("");
    write("");
    explain("");
    say("");
    trace(undefined);
  }
  function go(section: string) {
    clear();
    tab(section);
    choose("All");
    window.scrollTo(0, 0);
  }
  async function openDoc(id: string, cite?: Citation) {
    try {
      wait(true);
      warn("");
      const doc = await api(base + "/sources/" + id);
      read({ doc, cite });
      window.scrollTo(0, 0);
    } catch (e) {
      warn((e as Error).message);
      if (!modal) window.scrollTo(0, 0);
    } finally {
      wait(false);
    }
  }
  const submit: Submit = async (endpoint, fields, next) => {
    if (busy) return;
    try {
      wait(true);
      warn("");
      const result = await api(
        base +
          endpoint +
          (endpoint.includes("?") ? "&" : "?") +
          query +
          "&rev=" +
          rev,
        {
          method: "POST",
          headers: {
            "X-DealTrace": "desk",
            "Content-Type":
              fields instanceof File
                ? "application/octet-stream"
                : "application/json",
          },
          body: fields instanceof File ? fields : JSON.stringify(fields),
        },
      );
      if (endpoint === "/preview") {
        propose({ change: result, fields });
        show("preview");
        return;
      }
      const s: State = await api(path);
      set(s);
      clear();
      if (next) next(s, result);
      else say("Saved to the review history.");
    } catch (e) {
      warn((e as Error).message);
      if (!modal) window.scrollTo(0, 0);
    } finally {
      wait(false);
    }
  };
  function reveal(s: State, f: Fact) {
    go("Schedule");
    focus(f.right + ":" + topicOf(f.role));
    trace(s.history[0].impact || undefined);
    say(
      s.rows.some((r) => r.path.includes(f.id))
        ? "Evidence confirmed."
        : "Evidence saved outside the selected dates. Adjust the dates to see it.",
    );
  }
  const rows = state?.rows || [];
  const visible = rows.filter(
    (r) =>
      filter === "All" ||
      (filter === "Needs review" && r.status !== "approved") ||
      (filter === "Reopened" && r.status === "reopened"),
  );
  const row = visible.find((r) => r.key === key) || visible[0];
  const pending =
    state?.docs.filter((d) => !state.facts.some((f) => f.source === d.id)) ||
    [];
  const missing = rows.flatMap((r) =>
    [
      ...r.requests,
      ...(r.status === "requested" && r.review ? [r.review.note] : []),
    ].map((problem) => ({ r, problem })),
  );
  const stale = state?.asof !== asof || state?.cutoff !== cutoff;
  const historical = state?.docs.some((d) => d.arrival > cutoff);
  const alert = error && (
    <div className="d-error" role="alert">
      <WarningCircle />
      {error}
    </div>
  );
  const nextDoc = pending[0];
  return (
    <div className="v5">
      <div className="d-bar">
        <div className="d-wrap d-line">
          <Brand />
          <a className="d-return" href="?view=timeline">
            <ArrowLeft /> CytoDyn case
          </a>
          <div className="d-switch">
            <a aria-current={!practice} href="?view=desk">
              My room
            </a>
            <a aria-current={practice} href="?view=desk&room=practice">
              Practice
            </a>
          </div>
          <Theme />
        </div>
      </div>
      <div className="d-wrap d-body">
        <div className="d-line d-title">
          <div>
            <div className="d-kicker">
              <FolderOpen />
              {practice
                ? "Practice matter · Fictional"
                : "Private workspace · Local only"}
            </div>
            <h1>{practice ? "Atlas license" : "Rights review"}</h1>
          </div>
          {state && state.docs.length > 0 && !detail && (
            <div className="d-actions">
              <button
                className="d-btn"
                disabled={busy || stale}
                onClick={() => show("export")}
              >
                <DownloadSimple /> Handoff
              </button>
              {!practice && (
                <button
                  className="d-btn primary"
                  onClick={() => show("import")}
                >
                  <FilePlus /> Import source
                </button>
              )}
            </div>
          )}
        </div>
        {!modal && alert}
        {!state && !error && <p role="status">Opening the local ledger…</p>}
        {state &&
          (!state.docs.length ? (
            <Introduction
              practice={practice}
              busy={busy}
              enter={() => submit("/example", {}, () => {})}
              upload={() => show("import")}
            />
          ) : detail ? (
            <Reader
              doc={detail.doc}
              state={state}
              cite={detail.cite}
              person={person}
              setPerson={name}
              submit={submit}
              busy={busy}
              back={() => {
                read(undefined);
                warn("");
              }}
              done={reveal}
            />
          ) : (
            <>
              <div className="d-toolbar">
                <div className="d-tabs">
                  {[
                    ["Schedule", Scales, rows.length],
                    ["Sources", Files, state.docs.length],
                    ["Requests", ListChecks, missing.length],
                    ["History", ClockCounterClockwise, state.history.length],
                  ].map(([n, Icon, count]: any) => (
                    <button
                      key={n}
                      aria-pressed={mode === n}
                      onClick={() => go(n)}
                    >
                      <Icon />
                      {n}
                      <span>{count}</span>
                    </button>
                  ))}
                </div>
                <div className="d-dates">
                  <label>
                    Effective on
                    <input
                      type="date"
                      value={asof}
                      onChange={(e) => {
                        clear();
                        as(e.target.value);
                      }}
                    />
                  </label>
                  <label>
                    Evidence through
                    <input
                      type="date"
                      value={cutoff}
                      onChange={(e) => {
                        clear();
                        through(e.target.value);
                      }}
                    />
                  </label>
                </div>
              </div>
              {stale ? (
                <p>Select both dates to load the schedule.</p>
              ) : (
                <>
                  {notice && (
                    <div role="status" className="d-saved">
                      <CheckCircle />
                      {notice}
                    </div>
                  )}
                  {impact && <ImpactLog impact={impact} />}
                  {mode === "Schedule" && (
                    <>
                      {nextDoc && (
                        <div className="d-incoming">
                          <FileText />
                          <div>
                            <b>{nextDoc.name}</b>
                            <small>
                              Awaiting confirmation · Arrived{" "}
                              {fmt(nextDoc.arrival)}
                            </small>
                          </div>
                          <button
                            className="d-btn"
                            disabled={busy}
                            onClick={() => openDoc(nextDoc.id)}
                          >
                            Review source <ArrowRight />
                          </button>
                        </div>
                      )}
                      {historical && (
                        <p>
                          Earlier evidence cutoff. The schedule omits later
                          arrivals. Include all sources to sign off.
                        </p>
                      )}
                      <div className="d-grid">
                        <section className="d-card">
                          <div className="d-pad d-line">
                            <h2>Rights schedule</h2>
                            <select
                              aria-label="Filter findings"
                              value={filter}
                              onChange={(e) => {
                                choose(e.target.value);
                                write("");
                              }}
                            >
                              {["All", "Needs review", "Reopened"].map((k) => (
                                <option key={k}>{k}</option>
                              ))}
                            </select>
                          </div>
                          {!visible.length && (
                            <p className="d-pad">
                              {!rows.length
                                ? "No rights at these dates. Confirm a grant or adjust the cutoff."
                                : "No findings match this filter."}
                            </p>
                          )}
                          {visible.map((r, i) => (
                            <div key={r.key}>
                              {visible[i - 1]?.right !== r.right && (
                                <div className="d-label">
                                  <span>§{r.section}</span>
                                  {r.label}
                                </div>
                              )}
                              <button
                                className="d-finding"
                                aria-pressed={r === row}
                                onClick={() => {
                                  focus(r.key);
                                  write("");
                                  warn("");
                                  if (window.innerWidth < 880)
                                    document
                                      .getElementById("evidence")
                                      ?.scrollIntoView();
                                }}
                              >
                                <span>{topics[r.topic]}</span>
                                <strong>{r.value}</strong>
                                <span className={"d-status " + r.status}>
                                  {statuses[r.status]}
                                </span>
                                <CaretRight />
                              </button>
                            </div>
                          ))}
                        </section>
                        {row && (
                          <section className="d-card d-pad" id="evidence">
                            <div className="d-line">
                              <div className="d-kicker">
                                <GitBranch /> {topics[row.topic]}
                              </div>
                              <span className={"d-status " + row.status}>
                                {statuses[row.status]}
                              </span>
                            </div>
                            <h2>{row.value}</h2>
                            <small>
                              §{row.section} · {row.label} · {fmt(asof)}
                            </small>
                            {row.review && (
                              <div className="d-review">
                                {row.status === "reopened" ? (
                                  <>
                                    Previously signed off by{" "}
                                    {row.review.reviewer} · {row.review.value}
                                  </>
                                ) : (
                                  <>Last review · {row.review.reviewer}</>
                                )}
                                {row.review.self_reviewed && (
                                  <small>
                                    Self-reviewed · reviewer also confirmed
                                    evidence
                                  </small>
                                )}
                                {row.review.note && (
                                  <small>{row.review.note}</small>
                                )}
                              </div>
                            )}
                            {[...row.flags, ...row.requests].map((p) => (
                              <p key={p} className="d-warning">
                                <WarningCircle />
                                {p}
                              </p>
                            ))}
                            {row.topic === "holder" && (
                              <p>
                                Holder follows the confirmed instruments. Review
                                consent and restrictions separately.
                              </p>
                            )}
                            {row.topic === "consent" &&
                              row.requests.length > 0 && (
                                <button
                                  className="d-link"
                                  onClick={() => go("Sources")}
                                >
                                  Find supporting consent <ArrowRight />
                                </button>
                              )}
                            <div className="d-timeline">
                              {row.path.map((id) => {
                                const fact = state.facts.find(
                                  (f) => f.id === id,
                                )!;
                                return (
                                  <DocProof
                                    key={id}
                                    fact={fact}
                                    doc={state.docs.find(
                                      (d) => d.id === fact.source,
                                    )!}
                                    open={openDoc}
                                    withdraw={() => show(fact.id)}
                                  />
                                );
                              })}
                            </div>
                            {!historical && (
                              <div className="d-sign">
                                <label>
                                  Reviewer
                                  <input
                                    placeholder="Full name"
                                    value={person}
                                    onChange={(e) => name(e.target.value)}
                                  />
                                </label>
                                <label>
                                  Review note or document request
                                  <textarea
                                    rows={2}
                                    value={note}
                                    onChange={(e) => write(e.target.value)}
                                    placeholder="Record a reason or specify what’s missing"
                                  />
                                </label>
                                <div className="d-actions">
                                  <button
                                    className="d-btn"
                                    disabled={
                                      busy ||
                                      person.trim().length < 2 ||
                                      !note.trim()
                                    }
                                    onClick={() =>
                                      submit("/reviews", {
                                        key: row.key,
                                        action: "requested",
                                        reviewer: person,
                                        note,
                                      })
                                    }
                                  >
                                    <PaperPlaneTilt /> Request
                                  </button>
                                  <button
                                    className="d-btn primary"
                                    disabled={
                                      busy ||
                                      row.status === "approved" ||
                                      !!row.requests.length ||
                                      person.trim().length < 2
                                    }
                                    onClick={() =>
                                      submit("/reviews", {
                                        key: row.key,
                                        action: "approved",
                                        reviewer: person,
                                        note,
                                      })
                                    }
                                  >
                                    <CheckCircle />{" "}
                                    {row.status === "reopened"
                                      ? "Re-approve"
                                      : "Approve"}
                                  </button>
                                </div>
                              </div>
                            )}
                          </section>
                        )}
                      </div>
                    </>
                  )}
                  {mode === "Sources" && (
                    <section className="d-card d-pad">
                      <h2>Original documents</h2>
                      <p>
                        Select a document to confirm a grant, link a transfer or
                        record consent. Importing alone never changes a finding.
                      </p>
                      {state.docs
                        .slice()
                        .reverse()
                        .map((d) => (
                          <button
                            className="d-doc"
                            key={d.id}
                            onClick={() => openDoc(d.id)}
                          >
                            <FileText />
                            <div>
                              <strong>{d.name}</strong>
                              <small>
                                {fmt(d.arrival)} · {d.bytes.toLocaleString()}{" "}
                                bytes · SHA-256 {short(d.id)}
                              </small>
                            </div>
                            <small>
                              {
                                state.facts.filter((f) => f.source === d.id)
                                  .length
                              }{" "}
                              confirmed
                            </small>
                            <CaretRight />
                          </button>
                        ))}
                    </section>
                  )}
                  {mode === "Requests" && (
                    <section className="d-card d-pad">
                      <h2>Document requests</h2>
                      <p>
                        {missing.length
                          ? "Open a finding to inspect its evidence or record a follow-up."
                          : "No outstanding requests at these dates."}
                      </p>
                      {missing.map(({ r, problem }, i) => (
                        <button
                          className="d-doc"
                          key={i}
                          onClick={() => {
                            go("Schedule");
                            focus(r.key);
                          }}
                        >
                          <WarningCircle />
                          <div>
                            <strong>
                              {r.label} · {topics[r.topic]}
                            </strong>
                            <small>{problem}</small>
                          </div>
                          <CaretRight />
                        </button>
                      ))}
                    </section>
                  )}
                  {mode === "History" && (
                    <section className="d-card d-pad">
                      <h2>Review history</h2>
                      <p>
                        All arrivals and decisions, including withdrawn
                        evidence. Expand a record to inspect the audit hash.
                      </p>
                      {state.history.map((e) => (
                        <details className="d-audit" key={e.seq}>
                          <summary>
                            #{e.seq} · {e.summary}
                            {!!e.impact?.reopened.length && (
                              <span className="d-status reopened">
                                {e.impact.reopened.length} reopened
                              </span>
                            )}
                            <small>{new Date(e.at).toLocaleString()}</small>
                          </summary>
                          {e.note && <p>{e.note}</p>}
                          {e.impact && <ImpactLog impact={e.impact} />}
                          <code>{e.hash}</code>
                        </details>
                      ))}
                    </section>
                  )}
                </>
              )}
            </>
          ))}
        <div className="d-footer">
          <span>
            <ShieldCheck /> Local HydraDB · SelfGraph
          </span>
          <span>Revision {rev}</span>
          <button aria-label="Refresh room" onClick={() => location.reload()}>
            <ArrowClockwise />
          </button>
        </div>
      </div>
      {modal && (
        <Modal
          title={
            modal === "preview"
              ? "Review the impact"
              : modal === "export"
                ? "Prepare handoff"
                : modal === "import"
                  ? "Import a source"
                  : "Withdraw confirmation"
          }
          close={() => {
            show("");
            warn("");
          }}
        >
          {alert}
          {modal === "preview" && preview ? (
            <>
              <div className="d-kicker">
                {roles[preview.change.role]} · {preview.change.source}
              </div>
              <div className="d-quote">{preview.change.quote}</div>
              <small>
                Proposed schedule · {fmt(asof)} · Evidence through {fmt(cutoff)}
              </small>
              {preview.change.changes.map((c) => (
                <div key={c.topic} className="d-proposed">
                  <small>
                    {c.label} / {topics[c.topic]}
                  </small>
                  <div>
                    {c.before} → <strong>{c.after}</strong>
                  </div>
                  {c.warnings.map((w) => (
                    <p className="d-warning" key={w}>
                      {w}
                    </p>
                  ))}
                </div>
              ))}
              {!preview.change.changes.length && (
                <p className="d-warning">
                  This evidence is outside the selected dates. No visible
                  findings will change.
                </p>
              )}
              <div className="d-impact">
                <strong>
                  {preview.change.reopens} approvals would reopen ·{" "}
                  {preview.change.unchanged} unchanged
                </strong>
                {!!preview.change.dates.length && (
                  <small>
                    Effective dates · {preview.change.dates.map(fmt).join(", ")}
                  </small>
                )}
              </div>
              <p>
                The preview uses the ledger. Confirmation checks the affected
                approvals against HydraDB before saving.
              </p>
              <button
                className="d-btn primary wide"
                disabled={busy}
                onClick={() => submit("/facts", preview.fields, reveal)}
              >
                <Check />
                {busy ? "Tracing approvals…" : "Confirm evidence"}
              </button>
            </>
          ) : modal === "export" ? (
            <>
              <p>
                Schedule for {fmt(asof)} with evidence through {fmt(cutoff)}.{" "}
                {practice && "This bundle is marked as illustrative."}
              </p>
              <p>
                <b>Includes the full room.</b> All {state?.docs.length} original
                files, later arrivals, prior notes and withdrawn evidence are
                included alongside the CSVs and memo. Share only with authorized
                reviewers.
              </p>
              <small>
                Verify internal consistency offline and compare the final audit
                hash through a trusted channel. Reviewer names are
                self-reported.
              </small>
              <code>{state?.history[0]?.hash}</code>
              <p>
                Open <b>index.html</b> for the printable review and source
                excerpts.
              </p>
              <small>Run from the project directory</small>
              <code>
                python -m dealtrace.desk.verify DealTrace-
                {practice ? "practice" : "local"}-{asof}.zip
              </code>
              <a
                className="d-btn primary wide"
                download
                href={base + "/handoff.zip?" + query + "&rev=" + rev}
              >
                <DownloadSimple /> Download ZIP
              </a>
            </>
          ) : modal === "import" ? (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (file)
                  submit(
                    "/sources?" +
                      new URLSearchParams({ name: file.name, arrival }),
                    file,
                    (s, x) => {
                      go("Sources");
                      upload(undefined);
                      arrived("");
                      openDoc(x.id);
                    },
                  );
              }}
            >
              <p>
                Choose an original UTF-8 agreement or exhibit. The room stores
                the original bytes and a normalized text copy locally. Use
                public or approved test files on a trusted machine. This
                single-user room has no login or built-in encryption.
              </p>
              <label className="d-upload">
                <UploadSimple />
                Text or HTML · 5 MiB maximum
                <input
                  type="file"
                  accept=".txt,.htm,.html"
                  required
                  onChange={(e) => upload(e.target.files?.[0])}
                />
              </label>
              <label>
                Received in this room
                <input
                  type="date"
                  value={arrival}
                  onChange={(e) => arrived(e.target.value)}
                  required
                />
              </label>
              <p>
                Enter the arrival date separately from the effective date in the
                instrument.
              </p>
              <button
                className="d-btn primary wide"
                disabled={busy || !file || !arrival}
              >
                Import and review <ArrowRight />
              </button>
            </form>
          ) : (
            <>
              <p>
                This removes the confirmation from current findings and checks
                linked approvals again. Its source and review history stay in
                the ledger.
              </p>
              <label>
                Reviewer
                <input value={person} onChange={(e) => name(e.target.value)} />
              </label>
              <label>
                Reason
                <textarea
                  value={reason}
                  onChange={(e) => explain(e.target.value)}
                />
              </label>
              <button
                className="d-btn wide"
                disabled={
                  busy || reason.trim().length < 3 || person.trim().length < 2
                }
                onClick={() =>
                  submit(
                    "/withdrawals",
                    { target: modal, note: reason, reviewer: person },
                    (s) => {
                      go("Schedule");
                      trace(s.history[0].impact || undefined);
                    },
                  )
                }
              >
                Withdraw and check approvals
              </button>
            </>
          )}
        </Modal>
      )}
    </div>
  );
}
