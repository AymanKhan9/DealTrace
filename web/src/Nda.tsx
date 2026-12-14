import { ReaderStart } from "./ReaderStart";
import { Brand, Theme, personalHome } from "./Brand";
import { useState, useRef, useEffect } from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  DownloadSimple,
  FileText,
  UploadSimple,
  Key,
  MagnifyingGlass,
  Flag,
  NotePencil,
  Fingerprint,
  ShieldCheck,
  Plus,
  CheckCircle,
  Graph,
  WarningCircle,
  X,
} from "@phosphor-icons/react";
import {
  checkScreen,
  linkedPassages,
  restoreDecisions,
  schedule,
  outcomes,
  type Screen,
  type Finding,
  type Decisions,
  type Review,
} from "./nda";
import "./nda.css";

const [example] = Object.values(
  import.meta.glob<Screen>("../../results/v6-example.json", {
    import: "default",
    eager: true,
  }),
);

const relations: Record<string, string> = {
  GOVERNED_BY: "falls under",
  EXCEPTION: "qualifies",
  SIBLING: "continues the list after",
  HEADING: "has heading",
  REFERENCES: "references",
};
const percent = (x: number) => Math.round(x * 100) + "%";

function download(contents: string, name: string, type: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([contents], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function Context({
  report,
  idx,
  hits,
  close,
}: {
  report: Screen;
  idx: number;
  hits: number[];
  close: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const target = useRef<HTMLElement>(null);
  const [trail, setTrail] = useState([idx]);
  const current = trail[trail.length - 1];
  const neighbors = linkedPassages(report, current);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  useEffect(() => {
    target.current?.scrollIntoView({ block: "center" });
  }, [current]);
  const cite = report.spans[current],
    text = Array.from(report.text);
  return (
    <dialog
      className="n-source"
      ref={ref}
      onClose={close}
      aria-label="Source document"
    >
      <div>
        {trail.length > 1 && (
          <button onClick={() => setTrail(trail.slice(0, -1))}>
            <ArrowLeft /> Back
          </button>
        )}
        <span aria-live="polite">
          <strong>Passage {current + 1}</strong>
          <small>
            {hits.includes(current)
              ? "Model excerpt " + (hits.indexOf(current) + 1) + " of 3"
              : "Additional context · Outside model selection"}
          </small>
        </span>
        <button onClick={close} aria-label="Close document">
          <X />
        </button>
      </div>
      <article>
        {text.slice(0, cite.start).join("")}
        <mark ref={target}>{cite.quote}</mark>
        {text.slice(cite.end).join("")}
      </article>
      {neighbors.length > 0 && (
        <section className="n-neighbors" key={current}>
          <strong>
            <Graph /> Suggested links · {neighbors.length}
          </strong>
          {neighbors.map(({ from, to, destination, kind }) => (
            <button
              key={[from, kind, to].join("-")}
              onClick={() => {
                const seen = trail.indexOf(destination);
                setTrail(
                  seen === -1
                    ? [...trail, destination]
                    : trail.slice(0, seen + 1),
                );
              }}
            >
              <span>
                Passage {from + 1} {relations[kind] ?? kind} passage {to + 1}
                <small>{report.spans[destination].quote}</small>
              </span>
              <ArrowUpRight />
            </button>
          ))}
        </section>
      )}
    </dialog>
  );
}

function Editor({
  item,
  initial,
  save,
  changed,
}: {
  item: Finding;
  initial?: Review;
  save: (decision: Review) => void;
  changed: (dirty: boolean) => void;
}) {
  const original = initial?.decision ?? item.verdict;
  const [choice, pick] = useState<Review["decision"]>(original);
  const [note, write] = useState(initial?.note ?? "");
  return (
    <form
      className="n-edit"
      onSubmit={(e) => {
        e.preventDefault();
        save({
          decision: choice,
          note: note.trim(),
          at: new Date().toISOString(),
        });
      }}
    >
      <label>
        Your assessment
        <select
          value={choice}
          onChange={(e) => {
            pick(e.target.value as Review["decision"]);
            changed(
              e.target.value !== original || note !== (initial?.note ?? ""),
            );
          }}
        >
          {Object.entries(outcomes).map(([k, t]) => (
            <option key={k} value={k}>
              {t}
            </option>
          ))}
          <option value="Escalate">Escalate for follow-up</option>
        </select>
      </label>
      <label>
        Review note
        <textarea
          value={note}
          required={choice !== item.verdict}
          maxLength={1500}
          rows={2}
          onChange={(e) => {
            write(e.target.value);
            changed(
              choice !== original || e.target.value !== (initial?.note ?? ""),
            );
          }}
          placeholder={
            choice !== item.verdict
              ? "Explain the change or follow-up"
              : "Add context for the next reviewer"
          }
        />
      </label>
      <button
        className="n-primary"
        disabled={choice !== item.verdict && !note.trim()}
      >
        {initial ? "Update review" : "Save & continue"} <ArrowRight />
      </button>
    </form>
  );
}

export function FileReview({
  report,
  name,
  initialIndex,
}: {
  report: Screen;
  name: string;
  initialIndex?: number;
}) {
  const [reviews, update] = useState<Decisions>({});
  const [dirty, setDirty] = useState(false);
  const [unexported, setUnexported] = useState(false);
  useEffect(() => {
    if (!dirty && !unexported) return;
    function warn(e: BeforeUnloadEvent) {
      e.preventDefault();
      e.returnValue = true;
    }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, unexported]);
  const [filter, setFilter] = useState("All");
  const [query, find] = useState("");
  const [context, show] = useState<number>();
  const sorted = [...report.rows].sort(
    (a, b) => Number(b.priority) - Number(a.priority) || a.index - b.index,
  );
  const visible = sorted.filter((r) => {
    if (
      ![r.title, r.claim].some((s) =>
        s.toLowerCase().includes(query.trim().toLowerCase()),
      )
    )
      return false;
    const review = reviews[r.index];
    if (filter === "Priority") return r.priority;
    if (filter === "Pending") return !review;
    if (filter === "Reviewed") return Boolean(review);
    if (filter === "Escalated") return review?.decision === "Escalate";
    return true;
  });
  const [id, select] = useState(initialIndex ?? sorted[0].index);
  const item = visible.find((r) => r.index === id) ?? visible[0];
  const reviewed = Object.keys(reviews).length;
  const base = "NDA-" + report.source_sha256.slice(0, 10);
  const focus = useRef<HTMLElement>(null);
  function choose(i: number) {
    select(i);
    if (window.matchMedia("(max-width:840px)").matches)
      focus.current?.scrollIntoView({ block: "start" });
  }
  const queue = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const list = queue.current;
    const active = list?.querySelector<HTMLElement>(
      ".n-find[aria-pressed=true]",
    );
    if (!list || !active) return;
    const offset =
      active.getBoundingClientRect().top - list.getBoundingClientRect().top;
    if (offset < 112 || offset + active.offsetHeight > list.clientHeight) {
      list.scrollTop +=
        offset - (list.clientHeight + 112 - active.offsetHeight) / 2;
    }
  }, [item?.index, filter, query]);
  const [status, setStatus] = useState("");
  const upload = useRef<HTMLInputElement>(null);
  const [revision, tick] = useState(0);
  function canSwitch() {
    if (!dirty) return true;
    if (!window.confirm("Discard the unsaved changes to this assessment?"))
      return false;
    setDirty(false);
    tick((x) => x + 1);
    return true;
  }
  async function resume(file: File) {
    try {
      if (file.size > 8 * 1024 * 1024)
        throw Error("Select an Evidence JSON export under 8 MiB.");
      const pending = await file.text();
      const merged = restoreDecisions(report, reviews, pending);
      update(merged);
      setFilter("All");
      find("");
      tick((x) => x + 1);
      select(sorted.find((r) => !merged[r.index])?.index ?? sorted[0].index);
      setStatus(
        "Restored " + Object.keys(merged).length + " recorded assessments.",
      );
    } catch (e) {
      setStatus(
        e instanceof Error && !(e instanceof SyntaxError)
          ? e.message
          : "Choose a valid Evidence JSON export.",
      );
    }
  }
  function save(decision: Review) {
    update({ ...reviews, [item.index]: decision });
    setDirty(false);
    setUnexported(true);
    tick((x) => x + 1);
    setStatus(item.title + " saved for this session.");
    const ix = visible.indexOf(item);
    const next = [...visible.slice(ix + 1), ...visible.slice(0, ix)].find(
      (r) => !reviews[r.index],
    );
    if (next) choose(next.index);
  }
  return (
    <>
      <div className="n-title">
        <div>
          <div className="n-cap">Confidentiality review</div>
          <h1>{name}</h1>
        </div>
        <div className="n-actions">
          <input
            type="file"
            hidden
            ref={upload}
            accept=".json,application/json"
            onChange={(e) => {
              const input = e.currentTarget.files?.[0];
              e.currentTarget.value = "";
              if (input) void resume(input);
            }}
          />
          <button disabled={dirty} onClick={() => upload.current?.click()}>
            <UploadSimple /> Restore reviews
          </button>
          <button
            disabled={dirty}
            onClick={() => {
              download(
                JSON.stringify({ name, report, reviews }, null, 2),
                base + ".json",
                "application/json",
              );
              setUnexported(false);
            }}
          >
            Evidence JSON
          </button>
          <button
            className="n-primary"
            disabled={dirty}
            onClick={() =>
              download(
                "\ufeff" + schedule(report, reviews, name),
                base + ".csv",
                "text/csv;charset=utf-8",
              )
            }
          >
            <DownloadSimple /> Export CSV
          </button>
        </div>
      </div>
      <div className="n-meta">
        <span>
          <CheckCircle />
          {reviewed} of 17 reviewed
        </span>
        <span>
          <Flag />
          {sorted.filter((r) => r.priority).length} flagged for closer review
        </span>
        <span>
          <Graph />
          {report.links} suggested provision links
        </span>
        <span title={report.source_sha256}>
          <Fingerprint /> SHA-256 · {report.source_sha256.slice(0, 12)}
        </span>
      </div>
      <p className="n-tip" role="status">
        {dirty
          ? "Save the current assessment before exporting or restoring reviews."
          : status +
            " Reviews stay in this tab. Download Evidence JSON to resume later."}
      </p>
      <div className="n-columns">
        <div className="n-list" ref={queue}>
          <div className="n-search">
            <label>
              <MagnifyingGlass />
              <input
                type="search"
                placeholder="Find a term"
                aria-label="Find a term"
                value={query}
                onChange={(e) => {
                  if (canSwitch()) find(e.target.value);
                }}
              />
            </label>
          </div>
          <div className="n-switch">
            {["All", "Priority", "Pending", "Reviewed", "Escalated"].map(
              (t) => (
                <button
                  aria-pressed={t === filter}
                  key={t}
                  onClick={() => {
                    if (t !== filter && canSwitch()) setFilter(t);
                  }}
                >
                  {t}
                </button>
              ),
            )}
          </div>
          {visible.map((r) => (
            <button
              className="n-find"
              key={r.index}
              onClick={() => {
                if (r === item || canSwitch()) choose(r.index);
              }}
              aria-pressed={r === item}
            >
              {reviews[r.index] ? (
                <CheckCircle weight="fill" />
              ) : r.priority ? (
                <WarningCircle color="var(--dt-warning)" />
              ) : (
                <FileText />
              )}
              <span>
                {r.title}
                <small>
                  {reviews[r.index]
                    ? reviews[r.index].decision === "Escalate"
                      ? "Escalated"
                      : "Reviewed"
                    : outcomes[r.verdict]}
                </small>
              </span>
            </button>
          ))}
        </div>
        <section className="n-detail" ref={focus} aria-label="Finding details">
          {!item ? (
            <>
              <h2>
                {query
                  ? "No matching findings"
                  : "No " + filter.toLowerCase() + " findings"}
              </h2>
              <button
                onClick={() => {
                  setFilter("All");
                  find("");
                }}
              >
                Show all 17 claims
              </button>
            </>
          ) : (
            <>
              <div className="n-detail-bar">
                <div className="n-cap">{item.title}</div>
                <button
                  className="n-jump"
                  onClick={() =>
                    focus.current?.querySelector("select")?.focus()
                  }
                >
                  <NotePencil />
                  Assess
                </button>
              </div>
              <h2>{item.claim}</h2>
              <div className="n-tags">
                <strong>{outcomes[item.verdict]}</strong>{" "}
                <span>Model score {percent(item.confidence)}</span>
                {item.priority && <em>Check closely</em>}
              </div>
              <p className="n-tip">
                {item.verdict === "NotMentioned"
                  ? "The model found no clear match. Check the closest excerpts and search the original before concluding a clause is absent."
                  : "The model classified these excerpts together. Confirm the surrounding terms, parties and exceptions."}
              </p>
              {item.hits.map((k, i) => {
                const c = report.spans[k];
                return (
                  <article key={item.index + "-" + k}>
                    <button onClick={() => show(k)}>
                      Excerpt {i + 1} · Characters {c.start}-{c.end}{" "}
                      <ArrowUpRight />
                    </button>
                    <blockquote>{c.quote}</blockquote>
                  </article>
                );
              })}
              {item.links.length > 0 && (
                <div className="n-links">
                  <Graph />{" "}
                  <div>
                    <strong>
                      Suggested links · Check the original wording
                    </strong>
                    {item.links.map(([a, t, b], i) => (
                      <div key={i}>
                        Excerpt {item.hits.indexOf(a) + 1} {relations[t] ?? t}{" "}
                        excerpt {item.hits.indexOf(b) + 1}
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <Editor
                key={item.index + "-" + revision}
                item={item}
                initial={reviews[item.index]}
                save={save}
                changed={setDirty}
              />
            </>
          )}
        </section>
      </div>
      {context !== undefined && (
        <Context
          report={report}
          idx={context}
          hits={item.hits}
          close={() => show(undefined)}
        />
      )}
    </>
  );
}

export default function Nda() {
  const [file, setFile] = useState<{ name: string; report: Screen }>();
  const [busy, loading] = useState(false);
  const [error, message] = useState("");
  async function submit(input?: File) {
    if (busy) return;
    message("");
    if (
      input &&
      (!/\.(txt|html?)$/i.test(input.name) ||
        input.size > 5 * 1024 * 1024 ||
        input.size === 0)
    ) {
      message("Choose a nonempty UTF-8 text or HTML file up to 5 MiB.");
      return;
    }
    const kind = !input
      ? "example"
      : input.name.toLowerCase().endsWith(".txt")
        ? "txt"
        : "html";
    loading(true);
    try {
      const res = await fetch("/api/nda/screen?kind=" + kind, {
        method: "POST",
        headers: {
          "X-DealTrace": "desk",
          "Content-Type": "application/octet-stream",
        },
        body: input ?? "",
      });
      const data = await res.json();
      if (!input && res.status === 503 && example) {
        setFile({
          name: "Birch Point × Harbor Street · Saved fictional example",
          report: checkScreen(example),
        });
        return;
      }
      if (!res.ok)
        throw Error(
          data.detail || "The local screening service is unavailable.",
        );
      const report = checkScreen(data);
      if (input && crypto.subtle) {
        const hash = Array.from(
          new Uint8Array(
            await crypto.subtle.digest("SHA-256", await input.arrayBuffer()),
          ),
        )
          .map((b) => b.toString(16).padStart(2, "0"))
          .join("");
        if (hash !== report.source_sha256)
          throw Error("The returned source differs from the selected file.");
      }
      setFile({
        name: input?.name ?? "Birch Point × Harbor Street · Fictional NDA",
        report,
      });
    } catch (e) {
      message(e instanceof Error ? e.message : "Could not screen this file.");
    } finally {
      loading(false);
    }
  }
  return (
    <div className="n-app">
      <header>
        <Brand home="./" subtitle="NDA review" />
        <nav aria-label="Workspaces">
          <a href="?view=timeline">
            <Graph />
            Live workspace
          </a>
          <a href="?view=desk">
            <ShieldCheck />
            Rights review
          </a>
        </nav>
        <div className="n-utilities">
          <a
            href={personalHome() + "#hydradb"}
            aria-label="Use your own HydraDB key"
          >
            <Key />
            HydraDB key
          </a>
          <Theme />
          {file && (
            <button
              onClick={() => {
                if (
                  window.confirm(
                    "Close this review? Export first to keep decisions and notes.",
                  )
                )
                  setFile(undefined);
              }}
            >
              <Plus />
              New document
            </button>
          )}
        </div>
      </header>
      <div className="n-content">
        {file ? (
          <FileReview report={file.report} name={file.name} />
        ) : (
          <ReaderStart busy={busy} error={error} onRead={submit} />
        )}
      </div>
    </div>
  );
}
