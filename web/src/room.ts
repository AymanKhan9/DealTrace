import type { Case, EventRow, Params } from "./review";
export type DocumentClaim = {
  id: string;
  title: string;
  text: string;
  from: string;
  to: string;
  effective: string;
  available: string;
  quote: string;
  offset: number;
  scope: "full" | "partial";
  created: string;
  example: boolean;
  history: { at: string; active: boolean; reason: string }[];
};
export type ClaimInput = Pick<
  DocumentClaim,
  "from" | "to" | "effective" | "available" | "scope" | "quote"
>;
export type Issue = { kind: string; detail: string; rows: EventRow[] };
export type RoomCase = Case & {
  issues: Issue[];
  extra: EventRow[];
  all: EventRow[];
};
export const roomKey = "dealtrace:cytodyn:documents:v1";
export const partyNames: Record<string, string> = {
  "company:cytodyn": "CytoDyn Inc.",
  "company:vyera": "Vyera Pharmaceuticals, LLC",
  "company:sevenscore": "SevenScore Pharmaceuticals, LLC",
  "company:regnum": "Regnum Corp.",
};
const normalize = (s: string) =>
  s.toLowerCase().replace(/[.,]/g, "").replace(/\s+/g, " ").trim();
export function party(s: string) {
  const clean = normalize(s);
  return (
    Object.keys(partyNames).find(
      (k) => normalize(partyNames[k]) === clean || clean === k.slice(8),
    ) ?? "party:" + clean
  );
}
export function isoDate(s: string) {
  return (
    /^\d{4}-\d\d-\d\d$/.test(s) &&
    s >= "1900-01-01" &&
    s <= "2100-12-31" &&
    Number.isFinite(Date.parse(s)) &&
    new Date(s).toISOString().slice(0, 10) === s
  );
}
export function today() {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 10);
}
export const dateToken =
  /\b(?:\d{4}-\d{2}-\d{2}|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+\d{1,2},?\s+\d{4})\b/gi;
export function readDate(s: string) {
  if (isoDate(s)) return s;
  const m = s.match(/^([a-z]+)\.?\s+(\d{1,2}),?\s+(\d{4})$/i);
  if (!m) return "";
  const month =
    "jan feb mar apr may jun jul aug sep oct nov dec"
      .split(" ")
      .indexOf(m[1].slice(0, 3).toLowerCase()) + 1;
  const d =
    m[3] + "-" + String(month).padStart(2, "0") + "-" + m[2].padStart(2, "0");
  return isoDate(d) ? d : "";
}
export function suggest(text: string): ClaimInput {
  const lines = text.split(/\r?\n/);
  const line =
    lines.find((l) =>
      /\b(assigns?|assigned|transfers?|transferred)\b.*?\bto\s+\S/i.test(l),
    ) ??
    lines.find((l) => l.trim()) ??
    "";
  const hit = line.match(
    /(?:^|:\s+|\d{4},\s+)(?:\d+(?:\.\d+)*\s+)?(.{2,100}?)\s+(?:hereby\s+)?(?:assigns?|assigned|transfers?|transferred)\s+(?:(?:.{1,180}?)\s+)?to\s+(.{2,100}?)(?=,?\s+(?:effective|as of|on |with effect)|[.;]?\s*$)/i,
  );
  const date =
    line
      .match(/(?:effective(?:\s+as\s+of)?|as of)[:\s]+(.+)/i)?.[1]
      .match(dateToken)?.[0] ??
    line.match(dateToken)?.[0] ??
    "";
  return {
    from: hit?.[1]?.trim() ?? "",
    to: hit?.[2]?.trim() ?? "",
    quote: line.trim().slice(0, 2500),
    scope:
      /\b(partial|excludes?|except|non.exclusive|portion|outside|limited to)\b/i.test(
        line,
      )
        ? "partial"
        : "full",
    effective: readDate(date),
    available: today(),
  };
}
export function validateClaim(input: ClaimInput, text: string) {
  const { from, to, effective, available, quote, scope } = input;
  if (
    !text.trim() ||
    text.includes("\0") ||
    new TextEncoder().encode(text).length > 250000
  )
    throw Error("Use UTF-8 text up to 250 KB.");
  if (!quote.trim() || !text.includes(quote) || quote.length > 2500)
    throw Error(
      "Copy a verbatim excerpt of up to 2,500 characters from the source.",
    );
  if (!/\b(assign\w*|transfer\w*|convey\w*)\b/i.test(quote))
    throw Error("Include the transfer language in your excerpt.");
  if (
    ![from, to].every(
      (v) =>
        normalize(v).length >= 2 &&
        v.length <= 120 &&
        normalize(quote).includes(normalize(v)),
    ) ||
    party(from) === party(to)
  )
    throw Error("Enter two distinct parties named in the excerpt.");
  if (
    !isoDate(effective) ||
    !(quote.match(dateToken) ?? []).some((d) => readDate(d) === effective)
  )
    throw Error(
      "The effective date must appear in the excerpt in ISO or English month-day-year format.",
    );
  if (!isoDate(available) || available < "2019-12-17")
    throw Error("Choose a valid evidence arrival date.");
  if (!["full", "partial"].includes(scope))
    throw Error("Choose the scope of the transfer.");
}
export const isActive = (d: DocumentClaim) => d.history.at(-1)?.active ?? true;
export async function hashText(value: string) {
  const hash = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(value),
  );
  return Array.from(new Uint8Array(hash), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
}
export function readRoom(raw: string | null): DocumentClaim[] {
  const docs = JSON.parse(raw ?? "[]");
  if (!Array.isArray(docs) || docs.length > 100) throw Error("Invalid inbox");
  if (new Set(docs.map((d) => d.id)).size !== docs.length)
    throw Error("Duplicate inbox record");
  for (const d of docs) {
    if (
      !d ||
      !/^doc-[0-9a-f]{64}$/.test(d.id) ||
      typeof d.title !== "string" ||
      typeof d.example !== "boolean" ||
      !Array.isArray(d.history) ||
      !d.history.every(
        (h: { at: string; active: boolean; reason: string }) =>
          h &&
          typeof h.active === "boolean" &&
          typeof h.reason === "string" &&
          typeof h.at === "string",
      ) ||
      d.offset !== d.text.indexOf(d.quote)
    )
      throw Error("Invalid evidence record");
    validateClaim(d, d.text);
  }
  return docs;
}
export function toEvent(d: DocumentClaim): EventRow {
  return {
    src: party(d.from),
    dst: party(d.to),
    when: d.effective,
    available: d.available,
    source: d.id,
    section:
      (d.example ? "Illustrative · " : "") +
      d.title +
      " · " +
      d.offset +
      "-" +
      (d.offset + d.quote.length),
    name: d.to,
    note: d.quote,
    predecessors: [],
    fromName: d.from,
    partial: d.scope === "partial",
  };
}
export function project(
  full: Case,
  documents: DocumentClaim[],
  dates: Params,
): RoomCase {
  const urls = { ...full.urls };
  const added = documents
    .filter(
      (d) =>
        isActive(d) &&
        d.available <= dates.cutoff &&
        d.effective <= dates.effective,
    )
    .map((d) => {
      urls[d.id] = "?view=inbox&source=" + d.id;
      return toEvent(d);
    });
  const all = [
    ...full.chain.filter(
      (e) => e.available <= dates.cutoff && e.when <= dates.effective,
    ),
    ...added,
  ].sort((a, b) => a.when.localeCompare(b.when));
  const issues: Issue[] = [];
  const note = (kind: string, detail: string, rows: EventRow[]) =>
    issues.push({ kind, detail, rows });
  const candidates = all.filter((e) => !e.partial);
  for (const row of all.filter((e) => e.partial)) {
    const other = candidates.find(
      (e) => e.src === row.src || e.dst === row.src,
    );
    note(
      "Scope mismatch",
      "A partial or different right cannot replace the full US license. Confirm territory, field and exclusivity.",
      other ? [other, row] : [row],
    );
  }
  const chain: EventRow[] = [];
  const used = new Set<EventRow>();
  let node = "company:cytodyn";
  let blocked = false;
  while (chain.length <= all.length) {
    const edges = candidates.filter((e) => e.src === node && !used.has(e));
    if (!edges.length) break;
    const first = edges[0];
    if (edges.some((e) => e.dst !== first.dst || e.when !== first.when)) {
      const branch = edges.some((e) => e.dst !== first.dst);
      note(
        branch ? "Competing assignees" : "Effective dates disagree",
        branch
          ? "The same party appears to transfer the right to different recipients."
          : "The same transfer has incompatible effective dates.",
        edges,
      );
      edges.forEach((e) => used.add(e));
      blocked = true;
      break;
    }
    const prior = chain.at(-1);
    if (prior && first.when < prior.when) {
      note(
        "Date order",
        "The assignor appears to transfer the right before receiving it.",
        [prior, first],
      );
      edges.forEach((e) => used.add(e));
      blocked = true;
      break;
    }
    if (chain.some((e) => e.src === first.dst)) {
      note(
        "Return transfer",
        "A prior party reappears. Verify whether this is a reassignment or a duplicate.",
        [...chain, first],
      );
      edges.forEach((e) => used.add(e));
      blocked = true;
      break;
    }
    chain.push(
      first.source.startsWith("doc-")
        ? { ...first, predecessors: chain.map((e) => e.name) }
        : first,
    );
    edges.forEach((e) => used.add(e));
    node = first.dst;
  }
  for (const e of candidates.filter((e) => !used.has(e)))
    note(
      "Unconnected transfer",
      "The assignor is outside the connected path at these dates. Check party names and missing intermediates.",
      [e],
    );
  const report =
    full.report &&
    full.report.available <= dates.cutoff &&
    all.some((e) => e.dst === full.report?.src)
      ? full.report
      : null;
  const extra = all.filter(
    (e) =>
      !chain.some(
        (c) => c.source === e.source && c.dst === e.dst && c.when === e.when,
      ),
  );
  return {
    ...full,
    urls,
    all,
    chain,
    report,
    issues,
    extra,
    holder: blocked ? null : (chain.at(-1)?.name ?? null),
    verified:
      !issues.length &&
      chain.length >= 3 &&
      chain.at(-1)?.dst === "company:regnum",
  };
}
export function partyName(row: EventRow, all: EventRow[]) {
  return (
    row.fromName ??
    partyNames[row.src] ??
    all.find((e) => e.dst === row.src)?.name ??
    row.src
  );
}
