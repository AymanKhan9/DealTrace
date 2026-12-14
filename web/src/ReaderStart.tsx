import { useRef, useState, type ReactNode } from "react";
import {
  ArrowRight,
  CloudArrowUp,
  FilePlus,
  LockSimple,
  ShieldCheck,
  FileText,
  XCircle,
} from "@phosphor-icons/react";
import agreement from "../../dealtrace/nda/example.txt?raw";

const exception = "retain a single archival copy";
const [returns, retains] = agreement
  .split("\n")
  .filter((line) => /^6\. |^Notwithstanding Section 6/.test(line));
const [before, after] = retains.split(exception);

type Props = {
  personal?: boolean;
  full?: boolean;
  busy: boolean;
  disabled?: boolean;
  error: string;
  onRead: (file?: File) => Promise<void>;
  children?: ReactNode;
};

export function ReaderStart({
  personal = false,
  full = false,
  busy,
  disabled,
  error,
  onRead,
  children,
}: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);
  const html = !personal || full;
  const blocked = busy || disabled;
  const receive = (file?: File) => {
    if (file && !blocked) void onRead(file);
  };
  return (
    <section className="n-start">
      <div className="n-cap">
        <ShieldCheck />{" "}
        {personal
          ? full
            ? "Personal Ship account"
            : "Browser reader"
          : "Local HydraDB"}
      </div>
      <h1>
        {personal
          ? "Review an NDA without uploading it."
          : "Review a confidentiality agreement."}
      </h1>
      <p>
        Check 17 terms against the original clauses, follow exceptions and
        export your decisions.
      </p>
      {children}
      {full && (
        <p className="p-receipt">
          Full V6 · The next file will use your Ship account. Numbered links may
          incur charges.
        </p>
      )}
      <div className="n-launch">
        <div
          className={"n-drop" + (drag ? " n-drag" : "")}
          aria-busy={busy}
          onDragOver={(e) => {
            e.preventDefault();
            if (!blocked) setDrag(true);
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node))
              setDrag(false);
          }}
          onDrop={(e) => {
            e.preventDefault();
            setDrag(false);
            receive(e.dataTransfer.files[0]);
          }}
        >
          <input
            type="file"
            hidden
            ref={input}
            accept={
              html ? ".txt,.htm,.html,text/plain,text/html" : ".txt,text/plain"
            }
            onChange={(e) => {
              const file = e.currentTarget.files?.[0];
              e.currentTarget.value = "";
              receive(file);
            }}
          />
          <div className="n-glyph">
            {drag ? <FilePlus /> : <CloudArrowUp />}
          </div>
          {busy ? (
            <div className="n-read" role="status">
              <strong>Checking your agreement…</strong>
              <span />
              <span />
              <span />
            </div>
          ) : (
            <>
              <strong>
                {drag ? "Release to start review" : "Drop your NDA here"}
              </strong>
              <small>
                {html ? "TXT or HTML" : "TXT"} · UTF-8 · Up to 5 MiB
              </small>
              <button
                className="n-primary"
                disabled={blocked}
                onClick={() => input.current?.click()}
              >
                {full ? "Screen with Ship" : "Choose file"} <ArrowRight />
              </button>
              <small>Up to 180,000 characters</small>
            </>
          )}
          {error && (
            <p role="alert">
              <XCircle />
              {error}
            </p>
          )}
        </div>
        <div className="n-practice">
          <blockquote className="n-glimpse" aria-hidden>
            <span>Bilateral NDA, Section 6</span>
            <p>{returns}</p>
            <p>
              {before}
              <mark>{exception}</mark>
              {after}
            </p>
          </blockquote>
          <div>
            <h2>Explore a sample review</h2>
            <p>
              See how an exception changes what Birch Point and Harbor Street
              can keep.
            </p>
            <button
              className="n-example"
              disabled={blocked}
              onClick={() => void onRead()}
            >
              <FileText />
              {full ? "Try example with Ship" : "Try a fictional NDA"}{" "}
              <ArrowRight />
            </button>
          </div>
        </div>
      </div>
      <p className="n-tip">
        <LockSimple />
        {personal
          ? "Browser mode runs in this tab without a key. Full V6 runs on your computer. Only the numbered graph links go to your own Ship database when you authorize it."
          : "Local processing only. The local HydraDB store may retain source text. Use public or practice files for this demo. Check every suggestion against the original."}
      </p>
    </section>
  );
}
