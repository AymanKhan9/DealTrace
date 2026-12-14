export const outcomes = {
  Entailment: "Supported",
  Contradiction: "Contradicted",
  NotMentioned: "No clear match",
} as const;
export type Verdict = keyof typeof outcomes;
export type Provision = [number, string, number];
export type Finding = {
  index: number;
  title: string;
  claim: string;
  verdict: Verdict;
  priority: boolean;
  confidence: number;
  hits: number[];
  links: Provision[];
};
export type Cite = {
  start: number;
  end: number;
  raw_start: number;
  raw_end: number;
  quote: string;
};
export type Screen = {
  source_sha256: string;
  text_sha256: string;
  normalizer: string;
  model: string;
  flan: boolean;
  text: string;
  spans: Cite[];
  rows: Finding[];
  links: number;
  provisions: Provision[];
  threshold: number;
};
export type Review = {
  decision: Verdict | "Escalate";
  note: string;
  at: string;
};
export type Decisions = Record<number, Review>;

export function linkedPassages(report: Screen, index: number) {
  return report.provisions
    .filter(([a, , b]) => a === index || b === index)
    .map(([from, kind, to]) => ({
      from,
      kind,
      to,
      destination: from === index ? to : from,
    }));
}

export function checkScreen(report: Screen) {
  const text = Array.from(report.text);
  if (
    !report.source_sha256 ||
    report.rows.length !== 17 ||
    report.provisions.length !== report.links ||
    report.provisions.some(
      ([a, kind, b]) =>
        !Number.isInteger(a) ||
        !Number.isInteger(b) ||
        a === b ||
        !report.spans[a] ||
        !report.spans[b] ||
        ![
          "HEADING",
          "EXCEPTION",
          "GOVERNED_BY",
          "SIBLING",
          "REFERENCES",
        ].includes(kind),
    ) ||
    report.spans.some(
      (c) =>
        c.start < 0 ||
        c.end > text.length ||
        c.end <= c.start ||
        c.raw_start < 0 ||
        c.raw_end <= c.raw_start ||
        text.slice(c.start, c.end).join("") !== c.quote,
    ) ||
    report.rows.some(
      (row, i) =>
        row.index !== i ||
        !Object.hasOwn(outcomes, row.verdict) ||
        row.hits.length !== 3 ||
        new Set(row.hits).size !== 3 ||
        row.hits.some((k) => !report.spans[k]) ||
        JSON.stringify(row.links) !==
          JSON.stringify(
            report.provisions.filter(
              ([a, , b]) => row.hits.includes(a) && row.hits.includes(b),
            ),
          ),
    )
  ) {
    throw Error(
      "The source references do not match this review. Screen the document again.",
    );
  }
  return report;
}

function safeCell(val: unknown) {
  const value = String(val);
  const safe = /^\s*[=+@-]/.test(value) ? "'" + value : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

export function schedule(s: Screen, reviews: Decisions, name: string) {
  checkScreen(s);
  const header = [
    "File",
    "SHA-256",
    "Reader fingerprint",
    "Topic",
    "Claim",
    "Model verdict",
    "Model score",
    "Review priority",
    "Analyst decision",
    "Note",
    "Reviewed UTC",
    ...[1, 2, 3].flatMap((n) => [
      "Quote " + n,
      "Text start " + n,
      "Text end " + n,
      "Byte start " + n,
      "Byte end " + n,
    ]),
    "Links between excerpts",
  ];
  const rows = s.rows.map((r) => {
    const saved = reviews[r.index];
    return [
      name,
      s.source_sha256,
      s.model,
      r.title,
      r.claim,
      outcomes[r.verdict],
      r.confidence.toFixed(4),
      r.priority ? "High" : "Standard",
      !saved
        ? "Pending"
        : saved.decision === "Escalate"
          ? "Escalated"
          : outcomes[saved.decision],
      saved?.note ?? "",
      saved?.at ?? "",
      ...r.hits.flatMap((k) => {
        const c = s.spans[k];
        return [c.quote, c.start, c.end, c.raw_start, c.raw_end];
      }),
      r.links
        .map(([a, t, b]) =>
          [r.hits.indexOf(a) + 1, t, r.hits.indexOf(b) + 1].join(" "),
        )
        .join(" | "),
    ];
  });
  return [header, ...rows].map((r) => r.map(safeCell).join(",")).join("\r\n");
}

export function restoreDecisions(
  report: Screen,
  current: Decisions,
  contents: string,
) {
  const incoming = JSON.parse(contents);
  if (JSON.stringify(incoming?.report) !== JSON.stringify(report))
    throw Error(
      "The source, selected excerpts or reader changed. Start a separate review.",
    );
  if (
    !incoming.reviews ||
    typeof incoming.reviews !== "object" ||
    Array.isArray(incoming.reviews)
  )
    throw Error("Missing review decisions.");
  const merged: Decisions = { ...current };
  for (const [id, raw] of Object.entries(incoming.reviews)) {
    const i = Number(id),
      value = raw as Review;
    if (
      !Number.isInteger(i) ||
      String(i) !== id ||
      i < 0 ||
      i >= report.rows.length ||
      !value ||
      typeof value.decision !== "string" ||
      (!Object.hasOwn(outcomes, value.decision) &&
        value.decision !== "Escalate") ||
      typeof value.at !== "string" ||
      !Number.isFinite(Date.parse(value.at)) ||
      !/(Z|[+-]\d\d:\d\d)$/.test(value.at) ||
      typeof value.note !== "string" ||
      value.note.length > 1500 ||
      (value.decision !== report.rows[i].verdict && !value.note.trim())
    ) {
      throw Error(
        "A review entry is incomplete. Choose an unmodified Evidence JSON export.",
      );
    }
    if (
      current[i] &&
      (current[i].at !== value.at ||
        current[i].decision !== value.decision ||
        current[i].note !== value.note)
    )
      throw Error(
        "This export conflicts with a decision in this tab. Your entries are unchanged.",
      );
    merged[i] = { decision: value.decision, note: value.note, at: value.at };
  }
  return merged;
}
