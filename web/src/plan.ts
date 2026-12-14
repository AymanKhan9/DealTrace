export type Scenario = {
  structure: string;
  voting: string;
  exception: string;
  product: string;
  closing: string;
  agreement: string;
  firstSale: string;
  notice: string;
  route: string;
};
export const initialScenario: Scenario = {
  structure: "unknown",
  voting: "",
  exception: "unknown",
  product: "unknown",
  closing: "",
  agreement: "",
  firstSale: "",
  notice: "",
  route: "all",
};
export type Action = { id: string; label: string; date: string; basis: string };
function plus(value: string, days: number, months = 0) {
  if (!value) return "";
  const d = new Date(value + "T00:00:00Z");
  if (!Number.isFinite(d.getTime()) || d.toISOString().slice(0, 10) !== value)
    return "";
  const n = d.getUTCDate();
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + months);
  const end = new Date(
    Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0),
  ).getUTCDate();
  d.setUTCDate(Math.min(n, end) + days);
  return d.toISOString().slice(0, 10);
}
export function simulateDeal(s: Scenario) {
  const tasks: Action[] = [];
  const issues: string[] = [];
  const vote = Number(s.voting);
  const votesKnown =
    s.voting.trim() !== "" && Number.isFinite(vote) && vote >= 0 && vote <= 100;
  const control =
    s.structure === "unknown" ||
    s.structure === "assignment" ||
    s.exception === "yes"
      ? false
      : s.structure === "votes"
        ? votesKnown && vote > 50
        : true;
  if (s.structure === "unknown")
    issues.push("Select the transaction structure.");
  if (s.structure === "votes" && !votesKnown)
    issues.push("Enter the aggregate voting change between 0 and 100%.");
  if (control && s.exception === "unknown")
    issues.push(
      "Check affiliate and continuing shareholder exclusions under §1.19.",
    );
  if (control && s.product === "unknown")
    issues.push(
      "Resolve the redacted definition in §1.27 and confirm the buyer’s activities.",
    );
  const triggered = control && s.exception === "no" && s.product === "yes";
  const summary =
    s.structure === "assignment"
      ? "Direct assignment · Check consent and exceptions"
      : triggered
        ? "Conditional actions under §2.6"
        : issues.length
          ? "Trigger unresolved"
          : control
            ? "Change of control · Review assignment terms"
            : "Change of control not established by these assumptions";
  if (s.structure !== "unknown")
    tasks.push({
      id: "14.6",
      label: "Check consent, permitted successors and written assumption",
      basis: "Review before closing",
      date: "",
    });
  if (triggered) {
    if (!s.closing)
      issues.push("Enter closing to calculate the planning dates.");
    const disposition = plus(s.closing, 180);
    if (["all", "sell"].includes(s.route)) {
      const by = plus(s.closing, 90),
        complete = plus(s.agreement, 90);
      tasks.push(
        {
          id: "2.6",
          label: "Sign binding divestiture agreement",
          basis: "Closing + 90 days",
          date: by,
        },
        {
          id: "2.6",
          label: "Complete divestiture",
          basis: "Binding agreement + 90 days",
          date: complete,
        },
      );
      if (s.agreement && by && s.agreement > by)
        issues.push(
          "The binding agreement date is beyond the 90-day planning window.",
        );
      if (s.agreement && s.closing && s.agreement < s.closing)
        issues.push(
          "The agreement predates closing. Check the assumed sequence.",
        );
    }
    if (["all", "stop"].includes(s.route)) {
      const date = plus(s.closing, 0, 6);
      tasks.push({
        id: "2.6",
        label: "Cease competing activities",
        basis: "Closing + 6 calendar months",
        date,
      });
      if (date && date > disposition)
        issues.push(
          "Six calendar months extends beyond 180 days. Check the separate disposition condition.",
        );
    }
    if (["all", "end"].includes(s.route)) {
      const anniversary = plus(s.firstSale, 0, 24);
      tasks.push(
        {
          id: "11.2",
          label: "Check eligibility after this anniversary",
          basis: "First commercial sale + 2 years",
          date: anniversary,
        },
        {
          id: "11.2",
          label: "Check end of termination notice",
          basis: "Written notice + 180 days",
          date: plus(s.notice, 180),
        },
      );
      if (s.notice && (!anniversary || s.notice <= anniversary))
        issues.push(
          "Confirm a notice date after the second anniversary of first commercial sale.",
        );
      if (s.notice && disposition && s.notice >= disposition)
        issues.push(
          "Check whether the election precedes the end of the disposition period.",
        );
    }
    tasks.push({
      id: "2.6",
      label: "Check disposition conditions separately",
      basis: "Closing + 180 days",
      date: disposition,
    });
  }
  return { tasks, issues, summary, triggered };
}
