import type { RoomCase } from "./room";
import type { EventRow, Finding } from "./review";
import type { Action } from "./plan";
export type Answer = {
  headline: string;
  detail: string;
  clauses: string[];
  rows: EventRow[];
  unknown?: boolean;
};
export function answer(
  question: string,
  d: RoomCase,
  items: Finding[],
  actions: Action[],
): Answer {
  const q = question.trim().toLowerCase();
  const out = (
    headline: string,
    detail: string,
    clauses: string[] = [],
    rows: EventRow[] = [],
  ): Answer => ({ headline, detail, clauses, rows });
  const abstain = (reason: string) => ({
    ...out("Insufficient evidence", reason),
    unknown: true,
  });
  const refs = [
    ...new Set(
      [...q.matchAll(/(?:§\s*|sections?\s+|\b)(\d{1,3}\.\d{1,3})\b/g)].map(
        (m) => m[1],
      ),
    ),
  ];
  const proof = [...d.chain, ...d.extra, ...(d.report ? [d.report] : [])];
  if (!d.chain.length)
    return abstain(
      "No grant is visible at these dates. Check the rights date and evidence cutoff.",
    );
  if (refs.length)
    return refs.every((id) => d.sections[id])
      ? out(
          "Source text · " + refs.map((id) => "§" + id).join(", "),
          "Read the linked sections and their reference paths.",
          refs,
        )
      : abstain("One or more requested sections are missing from the license.");
  if (
    /\b(patents?|copyrights?|trademarks?|equity|shares?|europe|canada|worldwide|pricing|revenue|valuation|purchase price|financials?)\b/.test(
      q,
    )
  )
    return abstain(
      "This room tracks the US commercialization license for leronlimab in HIV treatment.",
    );
  if (/\b(conflicts?|contradictions?|inconsisten\w*|disagree\w*)\b/.test(q))
    return out(
      d.issues.length
        ? d.issues.map((i) => i.kind).join(" · ")
        : "No conflicting transfer found",
      d.issues.map((i) => i.detail).join(" ") ||
        "The check covers dated transfer claims, scope and connected parties in this room.",
      [],
      proof,
    );
  if (/\b(recheck|reopen\w*|outstanding|review queue)\b/.test(q)) {
    const pending = items.filter((f) =>
      q.includes("outstanding")
        ? f.status !== "Reviewed"
        : f.status === "Recheck",
    );
    return out(
      pending.length + " matching findings",
      pending
        .map(
          (f) =>
            "§" +
            f.id +
            " · " +
            f.title +
            " · " +
            (f.prior?.owner || "Unassigned"),
        )
        .join("\n") || "No matching decisions in this browser.",
      pending.map((f) => f.id),
      proof,
    );
  }
  if (/\b(missing|gaps?|redact\w*|request|unverified)\b/.test(q))
    return out(
      "Evidence requests",
      [
        d.chain.some((e) => /recital/i.test(e.section))
          ? "Obtain the original 2020 transfer described in the later recital."
          : d.chain.length === 1
            ? "Obtain the subsequent transfer history."
            : "",
        d.redacted
          ? "Request the unredacted Competitive Product definition."
          : "",
        ...d.issues.map((v) => v.detail),
      ]
        .filter(Boolean)
        .join(" "),
      ["1.27"],
      proof,
    );
  if (/\b(8-?k|filing|reported|entry date)\b/.test(q)) {
    if (!d.report)
      return abstain("No connected filing is visible for these dates.");
    const edge = d.all.find(
      (e) => e.source === "assignment" && e.dst === d.report?.src,
    );
    return out(
      "Reported entry · " + d.report.when,
      edge
        ? "The assignment states an effective date of " +
            edge.when +
            ". The filing describes entry, a separate event."
        : "The filing alone cannot establish an effective date.",
      [],
      [...(edge ? [edge] : []), d.report],
    );
  }
  if (
    /\b(deadlines?|due|how long|notice|days?|divest\w*|terminate\w*|termination)\b/.test(
      q,
    )
  )
    return out(
      "Conditional planning windows",
      actions.some((a) => a.date)
        ? actions.map((t) => t.label + " · " + (t.date || t.basis)).join("\n")
        : "Divestiture uses two separate 90-day windows. Cessation uses six months. Check the separate 180-day disposition period and the notice conditions in §11.2(c). Use Acquisition review to model dates.",
      ["2.6", "11.2"],
    );
  if (/\b(?:original (?:licensee|grant)|first licensee|licensor)\b/.test(q)) {
    const grant = d.chain[0];
    if (grant.source !== "license")
      return abstain("The grant could not be identified.");
    return out("Original grant · " + grant.when, grant.note, ["2.1"], [grant]);
  }
  if (
    /\b(transfer\w*|assign\w*|receive\w*|succeed\w*|predecessor|successor|before|after)\b/.test(
      q,
    ) &&
    !/\b(consent|assignability|notice|permission)\b/.test(q)
  ) {
    const named = (name: string) =>
      name.split(" ")[0].length > 2 &&
      q.split(/[^a-z0-9]+/).includes(name.split(" ")[0].toLowerCase());
    const direction =
      /\b(before|predecessor|receive\w*|who assigned|who transferred|to (?!whom\b)[a-z]+\b)/.test(
        q,
      ) && !/who did|to whom|successor|after /.test(q);
    const matches = d.all.filter((r) =>
      direction
        ? named(r.name)
        : named(
            r.fromName ??
              d.all.find((a) => a.dst === r.src)?.name ??
              r.src.split(":")[1] ??
              "",
          ),
    );
    if (matches.length > 0) {
      if (
        matches.length > 1 ||
        matches.some((r) => d.issues.some((i) => i.rows.includes(r)))
      )
        return out(
          "Multiple or disputed records",
          "Check the transfer sources before drawing a conclusion.",
          [],
          matches,
        );
      const r = matches[0];
      return out(
        "Transfer record · " + r.when,
        r.note +
          (/recital/i.test(r.section)
            ? " · Recital only. Verify the signed instrument."
            : ""),
        [],
        matches,
      );
    }
    if (
      /\b(before|after|predecessor|successor|who did|who assigned|who transferred|when did)\b/.test(
        q,
      )
    )
      return abstain(
        "No matching transfer is visible for the named party in this direction. Check the dates and the exact party name.",
      );
  }
  if (
    /\b(change of control|acqui\w*|merger|consent|assignability|acquisition|compet\w*)\b/.test(
      q,
    )
  )
    return out(
      "Review the transaction and its exceptions",
      "Check the assignment and change-of-control provisions, then the buyer’s activities. The public definition is redacted. The trigger cannot be resolved from this text alone.",
      ["14.6", "1.19", "2.6", "1.27"],
    );
  if (
    /\b(territory|field|scope|exclusive|commerciali[sz]\w*)\b/.test(q) &&
    !/\bwho\b/.test(q)
  )
    return out(
      "Scope of the original grant",
      "Check the grant against the field, product and territory definitions.",
      ["2.1", "1.49", "1.70", "1.104"],
    );
  if (
    /\b(hold\w*|held|owns?|owned|ownership|licensee|assignee|transfers?|assigned|assignments?|who has|chain of title)\b/.test(
      q,
    )
  ) {
    if (
      /\b(patents?|copyrights?|trademarks?|equity|shares?|europe|canada|worldwide)\b/.test(
        q,
      )
    )
      return abstain(
        "This room tracks only the US commercialization license for leronlimab in HIV treatment.",
      );
    return out(
      d.holder ? "Last connected party · " + d.holder : "Unresolved transfer",
      [
        d.issues.length
          ? "Review outstanding transfer issues before relying on this path."
          : "",
        d.chain.some((e) => /recital/i.test(e.section))
          ? "The first transfer relies on a later recital."
          : "The path reflects only the available sources.",
        "This is a limited evidence set.",
      ]
        .filter(Boolean)
        .join(" "),
      ["2.1"],
      proof,
    );
  }
  return abstain(
    "Ask about the licensee, transfer history, conflicts, missing evidence, deadlines, consent or a numbered section.",
  );
}
