import type { Case, EventRow, Finding } from "./review";

type Disposition =
  | "Connected"
  | "Excluded"
  | "Recital withheld"
  | "Disconnected"
  | "Report only";
type Trace = { event: EventRow; state: Disposition };

export function isRecital(row: EventRow) {
  return /\brecital\b/i.test(row.section);
}

// Only the dated transfer path returned by the case graph is in scope.
// A disclosure about an agreement never supplies a missing transfer edge.
export function stressTest(
  data: Case,
  excluded: string[],
  strict: boolean,
  findings: Finding[],
) {
  const trail: Trace[] = [];
  const reachable: EventRow[] = [];
  let cursor = "company:cytodyn";
  for (const event of data.chain) {
    const state = excluded.includes(event.source)
      ? "Excluded"
      : strict && isRecital(event)
        ? "Recital withheld"
        : event.src !== cursor
          ? "Disconnected"
          : "Connected";
    trail.push({ event, state });
    if (state === "Connected") {
      reachable.push(event);
      cursor = event.dst;
    }
  }
  if (data.report)
    trail.push({
      event: data.report,
      state: excluded.includes(data.report.source) ? "Excluded" : "Report only",
    });
  const holder = reachable.at(-1)?.name ?? null;
  const broken = reachable.length !== data.chain.length;
  const sourceChanged =
    broken || !!(data.report && excluded.includes(data.report.source));
  const affected = findings.filter(
    (f) => sourceChanged && (f.trackHolder || excluded.includes("license")),
  );
  const explanations: string[] = [];
  const requests: string[] = [];
  if (!data.chain.length)
    explanations.push("The selected dates already exclude the grant.");
  else if (!reachable.length)
    explanations.push(
      "The original grant is missing. Later transfers cannot establish a path from the licensor.",
    );
  else if (broken)
    explanations.push(
      "The path stops at " +
        holder +
        ". The remaining evidence cannot establish who held the right on the selected date.",
    );
  else if (sourceChanged)
    explanations.push(
      "Removing the filing leaves the transfer path intact. The reported entry date loses its separate source.",
    );
  else if (reachable.some(isRecital))
    explanations.push(
      "The path relies on a recital for the first transfer. Withhold that recital to test the gap.",
    );
  else
    explanations.push(
      "This view connects the original grant only. Later assignments remain unconfirmed.",
    );
  if (data.report && !excluded.includes(data.report.source) && broken)
    explanations.push(
      "The 8-K reports entry into the agreement. It cannot supply a missing transfer or its effective date.",
    );
  if (!reachable.length)
    requests.push(
      "Obtain the signed original license and its grant provision.",
    );
  if (data.chain.some(isRecital))
    requests.push(
      "Obtain the signed 2020 assignment from Vyera to SevenScore.",
    );
  if (
    data.chain.some((e) => e.source === "assignment" && !isRecital(e)) &&
    excluded.includes("assignment")
  )
    requests.push(
      "Obtain the SevenScore to Regnum assignment with its operative effective date.",
    );
  if (data.report && excluded.includes(data.report.source))
    requests.push("Obtain the 8-K to corroborate the reported entry date.");
  if (data.chain.length === 1)
    requests.push("Confirm the assignment history through the rights date.");
  return { holder, broken, affected, trail, requests, explanations };
}
