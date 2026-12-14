import { useState } from "react";
import {
  ArrowUpRight,
  ArrowCounterClockwise,
  DownloadSimple,
  ShieldCheck,
  Check,
  Minus,
} from "@phosphor-icons/react";
import { records, displayDate, eventLabel, saveText } from "./changes";
import { stressTest, isRecital } from "./stress";
import type { Case, Finding, Params } from "./review";
import "./stress.css";

export function StressTest({
  data,
  dates,
  items,
  docs,
  unavailable,
}: {
  data: Case;
  dates: Params;
  items: Finding[];
  docs: Record<string, string>;
  unavailable: boolean;
}) {
  const [excluded, setExcluded] = useState<string[]>([]);
  const [strict, setStrict] = useState(false);
  const sources = [...new Set(records(data).map((e) => e.source))];
  const recital = data.chain.find(isRecital);
  const activeStrict =
    strict && !!recital && !excluded.includes(recital.source);
  const test = stressTest(data, excluded, activeStrict, items);
  const { holder, broken, affected, trail, requests, explanations } = test;
  const selected = !!excluded.length || activeStrict;
  if (!data.chain.length) return null;
  const changed = affected.map(
    (f) => "§" + f.id + " · " + f.title + " · " + f.status,
  );
  const assumptions = [
    ...excluded.map((k) => docs[k]),
    ...(activeStrict ? ["Recital evidence"] : []),
  ];
  const save = () =>
    saveText(
      "DealTrace-source-test-" + dates.effective + ".txt",
      [
        "CYTODYN / HYPOTHETICAL SOURCE TEST",
        "US commercialization rights for leronlimab in HIV treatment",
        "Rights on " + dates.effective + " · Evidence through " + dates.cutoff,
        "Original path ends at " + (data.holder ?? "No connected party"),
        "Withheld for this test · " + (assumptions.join(", ") || "None"),
        "Remaining path ends at " + (holder ?? "No connected party"),
        ...explanations,
        "",
        "REVIEW NOTES FROM THE DATED CASE GRAPH",
        ...trail.map(({ event: e, state }) =>
          [
            state,
            e.when,
            eventLabel(e),
            e.note,
            docs[e.source],
            e.section,
            "Available " + e.available,
            data.urls[e.source],
          ].join(" · "),
        ),
        "",
        "FINDINGS THAT DEPEND ON WITHHELD EVIDENCE / SAVED STATUS UNCHANGED",
        ...(unavailable
          ? ["Review history unavailable."]
          : changed.length
            ? changed
            : ["None"]),
        "",
        "DOCUMENT REQUESTS",
        ...requests,
        "",
        "This simulation tests the recorded path only. It does not establish title. The room assumes the assignment and 8-K were available January 7, 2022.",
        "License SHA-256 " + data.sha,
      ].join("\n"),
    );
  return (
    <details className="stress screen">
      <summary>
        <ShieldCheck />
        Source stress test <span>Try removing a source</span>
      </summary>
      <p>
        Test the later snapshot through {displayDate(dates.cutoff)}. Turn off a
        document to see which links still connect to CytoDyn.
      </p>
      <div
        className="source-toggles"
        role="group"
        aria-label="Included documents"
      >
        {sources.map((k) => {
          const on = !excluded.includes(k);
          return (
            <button
              key={k}
              aria-pressed={on}
              onClick={() =>
                setExcluded(
                  on ? [...excluded, k] : excluded.filter((v) => v !== k),
                )
              }
            >
              {on ? <Check /> : <Minus />}
              {docs[k]}
            </button>
          );
        })}
      </div>
      {recital && (
        <label className="check">
          <input
            type="checkbox"
            checked={activeStrict}
            disabled={excluded.includes(recital.source)}
            onChange={(e) => setStrict(e.target.checked)}
          />
          Withhold the 2020 recital unless the signed instrument is available
        </label>
      )}
      <div
        className={"stress-outcome" + (broken ? " broken" : "")}
        aria-live="polite"
      >
        <span className="eyebrow">Last connected party · Simulation</span>
        <h3>{holder ?? "No connected party"}</h3>
        {explanations.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      <div className="stress-trail">
        {trail.map(({ event: e, state }) => (
          <div key={e.dst + e.when} className="stress-row">
            <span
              className={
                "review-tag " +
                (state === "Connected"
                  ? "reviewed"
                  : state === "Disconnected"
                    ? "investigate"
                    : "")
              }
            >
              {state}
            </span>
            <div>
              <b>{e.note}</b>
              <a href={data.urls[e.source]} target="_blank" rel="noreferrer">
                {displayDate(e.when)} · {e.section}
                <ArrowUpRight />
              </a>
            </div>
          </div>
        ))}
      </div>
      {selected && (
        <div className="stress-follow">
          <b>Findings that depend on withheld evidence</b>
          {unavailable ? (
            <p>Review history unavailable.</p>
          ) : changed.length ? (
            changed.map((line) => <p key={line}>{line}</p>)
          ) : (
            <p>None in the current queue.</p>
          )}
          <b>Documents to request</b>
          {requests.map((line) => (
            <p key={line}>{line}</p>
          ))}
        </div>
      )}
      <div className="stress-actions">
        <button
          className="quiet"
          disabled={!selected}
          onClick={() => {
            setExcluded([]);
            setStrict(false);
          }}
        >
          <ArrowCounterClockwise />
          Restore sources
        </button>
        <button className="primary" onClick={save}>
          <DownloadSimple />
          Download source test
        </button>
      </div>
      <small>
        Only the recorded path is tested. Saved decisions, the memo and the
        evidence trail below stay unchanged.
      </small>
    </details>
  );
}
