import { ReaderStart } from "./ReaderStart";
import { Brand, Theme } from "./Brand";
import { useState } from "react";
import { ChartBar, FileText, Plus } from "@phosphor-icons/react";
import "@fontsource-variable/dm-sans";
import "@fontsource/source-serif-4/latin-400.css";
import "./style.css";
import { FileReview } from "./Nda";
import { checkScreen, type Screen } from "./nda";
import { loadReader, screenText, sha } from "./portable";
import Personal, { useShip } from "./Personal";
import V6Results from "./V6Results";
import "./demo.css";
import "./portable.css";
import fictional from "../../dealtrace/nda/example.txt?raw";

async function openReader() {
  const pack = document.getElementById("portable-weights")!;
  const bin = Uint8Array.from(atob(pack.textContent!), (c) => c.charCodeAt(0));
  const fingerprint = await sha(bin);
  if (fingerprint !== pack.dataset.sha)
    throw Error("This reader is damaged. Download a fresh copy.");
  return { reader: await loadReader(bin), fingerprint };
}
let loaded: ReturnType<typeof openReader> | undefined;

export default function Portable({
  initialScores = false,
}: {
  initialScores?: boolean;
}) {
  const [scores, showScores] = useState(initialScores);
  const [doc, show] = useState<{
    name: string;
    report: Screen;
    example: boolean;
    full: boolean;
    collection?: string | null;
  }>();
  const [busy, working] = useState(false);
  const [error, message] = useState("");
  const ship = useShip();
  const full = ship.full && ship.connected && ship.consent && !doc;
  async function start(file?: File) {
    if (busy || ship.busy || doc) return;
    message("");
    if (
      file &&
      (!(full ? /\.(txt|html?)$/i : /\.txt$/i).test(file.name) ||
        file.size > 5242880 ||
        !file.size)
    ) {
      message(
        full
          ? "Choose a nonempty text or HTML file up to 5 MiB."
          : "Choose a nonempty UTF-8 .txt file up to 5 MiB.",
      );
      return;
    }
    if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) {
      message(
        "Open this file directly or use an HTTPS site in a current browser.",
      );
      return;
    }
    working(true);
    try {
      await new Promise((resolve) => setTimeout(resolve, 30));

      const bytes = file
        ? new Uint8Array(await file.arrayBuffer())
        : new TextEncoder().encode(fictional);
      async function browser() {
        const { reader, fingerprint } = await (loaded ??= openReader());
        const { report } = await screenText(bytes, reader, fingerprint);
        return { report, collection: null };
      }
      const { report, collection } = full
        ? await ship.screen(
            bytes,
            file && /\.html?$/i.test(file.name) ? "html" : "txt",
          )
        : await browser();
      if (report.source_sha256 !== (await sha(bytes)))
        throw Error("Source mismatch. Review stopped.");

      show({
        report: checkScreen(report),
        name: file?.name ?? "Birch Point × Harbor Street · Fictional NDA",
        example: !file,
        full,
        collection,
      });
    } catch (e) {
      message(
        e instanceof TypeError
          ? "Check that the source is UTF-8 text and the browser supports compressed data."
          : e instanceof Error
            ? e.message
            : "Screening failed.",
      );
    } finally {
      working(false);
    }
  }
  return (
    <div className="n-app d-sample">
      <header>
        <Brand
          subtitle="Personal"
          home={
            typeof location !== "undefined" &&
            location.pathname.endsWith("/browser/")
              ? "../"
              : null
          }
        />
        <nav aria-label="Workspace">
          <button aria-pressed={!scores} onClick={() => showScores(false)}>
            <FileText /> Review
          </button>
          <button aria-pressed={scores} onClick={() => showScores(true)}>
            <ChartBar /> Benchmarks
          </button>
        </nav>
        <div className="n-utilities">
          <Personal ship={ship} reading={busy} report={doc?.report} />
          <Theme />
          {doc && (
            <button
              onClick={() => {
                if (
                  window.confirm(
                    "Close this review? Export Evidence JSON first to keep your work.",
                  )
                ) {
                  ship.authorize(false);
                  show(undefined);
                  showScores(false);
                }
              }}
            >
              <Plus />
              New document
            </button>
          )}
        </div>
      </header>
      <div className="n-content" hidden={scores}>
        {doc ? (
          <>
            {doc.full && (
              <p className="p-receipt">
                {doc.collection
                  ? "Full V6 · SelfGraph · " +
                    doc.report.links +
                    " links verified in Ship · " +
                    doc.collection
                  : "Full V6 · No links found. No graph was sent."}
              </p>
            )}
            <FileReview
              report={doc.report}
              name={doc.name}
              initialIndex={
                doc.example
                  ? doc.report.rows.find(
                      (r) => r.title === "Retention after return",
                    )?.index
                  : undefined
              }
            />
          </>
        ) : (
          <ReaderStart
            personal
            full={full}
            busy={busy}
            disabled={ship.busy}
            error={error}
            onRead={start}
          />
        )}
      </div>
      {scores && (
        <div className="d-study">
          <p>
            These scores cover the full V6 system on ContractNLI passages.
            Uploaded files use automatic segmentation. Browser mode uses a
            lighter retriever and has no published score.
          </p>
          <V6Results />
        </div>
      )}
      {doc && (
        <footer>
          Browser analysis uses local clause rules and trained weights. Verify
          every suggestion in the original. The full V6 system also uses
          SelfGraph, HydraDB and neural reranking.
        </footer>
      )}
    </div>
  );
}
