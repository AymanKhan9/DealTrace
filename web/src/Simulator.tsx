import { DownloadSimple, ArrowRight } from "@phosphor-icons/react";
import { initialScenario, simulateDeal, type Scenario } from "./plan";
import { csv } from "./review";
import { saveText } from "./changes";
export function Simulator({
  s,
  update,
  pick,
  url,
}: {
  s: Scenario;
  update: (s: Scenario) => void;
  pick: (id: string) => void;
  url: string;
}) {
  const { tasks, issues, summary, triggered } = simulateDeal(s);
  const set = (k: keyof Scenario, v: string) => update({ ...s, [k]: v });
  const options = (
    label: string,
    key: keyof Scenario,
    list: Record<string, string>,
  ) => (
    <label>
      {label}
      <select value={s[key]} onChange={(e) => set(key, e.target.value)}>
        {Object.entries(list).map(([id, value]) => (
          <option key={id} value={id}>
            {value}
          </option>
        ))}
      </select>
    </label>
  );
  const date = (label: string, key: keyof Scenario) => (
    <label>
      {label}
      <input
        type="date"
        value={s[key]}
        min="1900-01-01"
        max="2100-12-31"
        onChange={(e) => set(key, e.target.value)}
      />
    </label>
  );
  const download = () =>
    saveText(
      "Vyera-scenario.csv",
      "\uFEFF" +
        csv([
          [
            "Hypothetical transaction",
            "Action",
            "Planning date",
            "Basis",
            "Section",
            "Source",
            "Assumptions",
          ],
          ...tasks.map((t) => [
            summary,
            t.label,
            t.date,
            t.basis,
            t.id,
            url,
            JSON.stringify(s),
          ]),
          ...issues.map((v) => [
            summary,
            v,
            "",
            "Check assumptions",
            "",
            url,
            "",
          ]),
        ]),
      "text/csv",
    );
  return (
    <div className="desk simulator">
      <div className="paper">
        <div className="bar">
          <h3>Acquisition simulator</h3>
          <button className="quiet" onClick={() => update(initialScenario)}>
            Reset scenario
          </button>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={triggered}
            onChange={(e) =>
              update(
                e.target.checked
                  ? {
                      ...s,
                      structure: "merger",
                      exception: "no",
                      product: "yes",
                    }
                  : initialScenario,
              )
            }
          />
          Assume a qualifying transaction and competing product
        </label>
        <div className="desk-grid">
          {options("Transaction structure", "structure", {
            unknown: "Select a structure",
            merger: "Merger or acquisition",
            assets: "Substantially all assets",
            votes: "Voting capital change",
            assignment: "Direct license assignment",
          })}
          {s.structure === "votes" && (
            <label>
              Voting change (%)
              <input
                type="number"
                min={0}
                max={100}
                step="any"
                value={s.voting}
                onChange={(e) => set("voting", e.target.value)}
              />
            </label>
          )}
          {s.structure !== "assignment" && (
            <>
              {options("§1.19 exclusions apply", "exception", {
                unknown: "Needs review",
                yes: "Assume an exclusion",
                no: "Assume no exclusion",
              })}
              {options("Third party active in a competing product", "product", {
                unknown: "Needs review",
                yes: "Assume yes",
                no: "Assume no",
              })}
            </>
          )}
          {date("Closing date", "closing")}
          {triggered && (
            <>
              {options("Option to model", "route", {
                all: "Compare all options",
                sell: "Divestiture",
                stop: "Cessation",
                end: "Termination",
              })}
              {["sell", "all"].includes(s.route) &&
                date("Binding agreement date", "agreement")}
              {["end", "all"].includes(s.route) && (
                <>
                  {date("First commercial sale", "firstSale")}
                  {date("Written notice date", "notice")}
                </>
              )}
            </>
          )}
        </div>
        <div className="preview-record">
          <b>{summary}</b>
          {issues.map((i) => (
            <p key={i}>{i}</p>
          ))}
        </div>
        {tasks.map((t) => (
          <button
            className="task-line"
            key={t.label}
            onClick={() => {
              pick(t.id);
              document
                .getElementById("scenario-source")
                ?.scrollIntoView({ block: "start" });
            }}
          >
            <span>
              {t.label}
              <small>
                §{t.id} · {t.basis}
              </small>
            </span>
            <strong>{t.date || "Check"}</strong>
            <ArrowRight />
          </button>
        ))}
        <p className="foot">
          Original Vyera terms only. Calendar arithmetic excludes the start date
          and clamps month ends. Check counting conventions, redactions and
          alternative routes with counsel. These assumptions stay separate from
          actual transfers.
        </p>
        <button className="quiet" disabled={!tasks.length} onClick={download}>
          <DownloadSimple />
          Export scenario
        </button>
      </div>
    </div>
  );
}
