// Keep the reviewed text and event sequence so changes are local to each finding.
export type EventRow = {
  predecessors: string[];
  fromName?: string;
  partial?: boolean;
  when: string;
  available: string;
  section: string;
  name: string;
  note: string;
  source: string;
  src: string;
  dst: string;
};
export type Step = { start: string; end: string; kind: string; quote?: string };
export type Case = {
  graph_store?:
    | { store: "local" }
    | {
        store: "ship";
        collection: string;
        revision: string;
        nodes: number;
        edges: number;
        two_hop_paths: number;
      };
  inbox_store?: boolean;
  issues?: { kind: string; detail: string; rows: EventRow[] }[];
  extra?: EventRow[];
  holder: string | null;
  verified: boolean;
  chain: EventRow[];
  report: EventRow | null;
  sections: Record<string, { label: string; start: number; text: string }>;
  review: string[];
  paths: Record<string, Step[]>;
  redacted: boolean;
  urls: Record<string, string>;
  sha: string;
};
export type Params = { effective: string; cutoff: string };
export type Decision = "Open" | "Investigate" | "Reviewed";
export type Draft = {
  decision: Decision;
  owner: string;
  due: string;
  note: string;
  trackHolder: boolean;
};
export type Entry = Draft &
  Params & {
    timestamp: string;
    holder: string | null;
    chain: string[];
    evidence: string;
    sha: string;
  };
export type Ledger = Record<string, Entry[]>;
export type Finding = {
  id: string;
  title: string;
  trackHolder: boolean;
  evidence: string;
  chain: string[];
  history: Entry[];
  prior?: Entry;
  status: Decision | "Recheck";
  sourceChanged: boolean;
  chainChanged: boolean;
  additions: EventRow[];
  exclusions: number;
};
export const ledgerKey = "dealtrace:cytodyn:license1:reviews:v1";
export const decisions: Decision[] = ["Open", "Investigate", "Reviewed"];

export function parseLedger(raw: string | null): Ledger {
  if (!raw) return {};
  const data = JSON.parse(raw);
  if (!data || typeof data !== "object" || Array.isArray(data))
    throw Error("Invalid review records");
  for (const [key, history] of Object.entries(data)) {
    if (
      !/^\d+(\.\d+)*$/.test(key) ||
      !Array.isArray(history) ||
      !history.every(
        (e) =>
          e &&
          decisions.includes(e.decision) &&
          Array.isArray(e.chain) &&
          e.chain.every((v: unknown) => typeof v === "string") &&
          typeof e.trackHolder === "boolean" &&
          (e.holder === null || typeof e.holder === "string") &&
          [
            "owner",
            "due",
            "note",
            "timestamp",
            "effective",
            "cutoff",
            "sha",
            "evidence",
          ].every((k) => typeof e[k] === "string"),
      )
    )
      throw Error("Invalid review records");
  }
  return data;
}

export function buildFindings(data: Case, ledger: Ledger): Finding[] {
  const ids = [...new Set(["2.1", ...data.review, ...Object.keys(ledger)])];
  const events = [
    ...data.chain,
    ...(data.extra ?? []),
    ...(data.report ? [data.report] : []),
  ];
  const chain = events.map((e) =>
    JSON.stringify([
      e.src,
      e.dst,
      e.name,
      e.when,
      e.available,
      e.note,
      e.section,
      data.urls[e.source],
    ]),
  );
  return ids.map((id) => {
    const history = ledger[id] || [];
    const prior = history.at(-1);
    const trackHolder = prior?.trackHolder ?? (id === "2.1" || id === "14.6");
    const path = data.paths[id] ?? [];
    const sources = [
      ...new Set([id, ...path.flatMap((e) => [e.start, e.end])]),
    ];
    const evidence = JSON.stringify([
      data.urls.license,
      path,
      sources.map((s) => [s, data.sections[s]?.text]),
    ]);
    const sourceChanged = !!prior && prior.evidence !== evidence;
    const chainChanged =
      !!prior &&
      trackHolder &&
      (prior.holder !== data.holder ||
        JSON.stringify(prior.chain) !== JSON.stringify(chain));
    const status =
      prior?.decision === "Reviewed" && (sourceChanged || chainChanged)
        ? "Recheck"
        : (prior?.decision ?? "Open");
    return {
      id,
      title:
        id === "2.1"
          ? "Licensee of record"
          : (data.sections[id]?.label ?? "Source unavailable"),
      trackHolder,
      evidence,
      chain,
      history,
      prior,
      status,
      sourceChanged,
      chainChanged,
      additions: chainChanged
        ? events.filter((_, i) => !prior.chain.includes(chain[i]))
        : [],
      exclusions: chainChanged
        ? prior.chain.filter((e) => !chain.includes(e)).length
        : 0,
    };
  });
}

export function record(
  ledger: Ledger,
  item: Finding,
  draft: Draft,
  data: Case,
  dates: Params,
): Ledger {
  if (
    (!data.sections[item.id] ||
      (draft.trackHolder && (!data.holder || !!data.issues?.length))) &&
    draft.decision === "Reviewed"
  )
    throw Error("Missing source");
  const saved: Entry = {
    ...draft,
    ...dates,
    owner: draft.owner.trim(),
    note: draft.note.trim(),
    timestamp: new Date().toISOString(),
    holder: data.holder,
    chain: item.chain,
    evidence: item.evidence,
    sha: data.sha,
  };
  return { ...ledger, [item.id]: [...item.history, saved] };
}

export function csv(rows: string[][]) {
  return rows
    .map((row) =>
      row
        .map((value) => {
          const safe = /^\s*[=+@\-\t\r]/.test(value) ? "'" + value : value;
          return '"' + safe.replaceAll('"', '""') + '"';
        })
        .join(","),
    )
    .join("\r\n");
}
