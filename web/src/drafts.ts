import type { Case, Step } from "./review";

export type Clause = { text: string; start: number };
export type Sections = Record<string, Clause>;
type Link = Step & { offset?: number };
type Index = { incoming: Map<string, Link[]>; unresolved: Link[] };
export type Revision = {
  id: string;
  from?: Clause;
  to?: Clause;
  status: "Added" | "Removed" | "Edited";
};
export type Impact = {
  id: string;
  path: Link[];
  version: "Earlier" | "Revised";
};
export type Comparison = {
  original: Sections;
  revised: Sections;
  changes: Revision[];
  before: Index;
  after: Index;
};
export const maxBytes = 250000;
const clean = (s: string) => s.replace(/\s+/gu, " ").trim();
export function parseSections(text: string): Sections {
  if (new TextEncoder().encode(text).length > maxBytes)
    throw Error("Choose a text under 250 KB.");
  if (text.includes("\0")) throw Error("Use UTF-8 plain text.");
  const heads = [
    ...text.matchAll(
      /^[ \t]*(?:(?:Section\b|§)[ \t]*(\d{1,4}(?:\.\d{1,4})*)|(\d{1,4}(?:\.\d{1,4})+|\d{1,4}(?=[.)])))[.)]?(?=[ \t]|\r?$)/gim,
    ),
  ];
  if (!heads.length)
    throw Error(
      "No numbered headings found. Start each section on a new line, for example 2.1 Grant.",
    );
  if (heads.length > 1000)
    throw Error("Compare up to 1,000 numbered sections per document.");
  const out: Sections = {};
  const first = heads[0].index!;
  if (text.slice(0, first).trim())
    out.Preamble = { text: text.slice(0, first), start: 0 };
  heads.forEach((m, i) => {
    const id = m[1] ?? m[2],
      start = m.index!;
    if (out[id])
      throw Error(
        "Repeated heading §" +
          id +
          ". Remove duplicate numbering or the table of contents.",
      );
    out[id] = { text: text.slice(start, heads[i + 1]?.index), start };
  });
  return out;
}
function dependencies(sections: Sections, stored: Step[] = []): Index {
  const incoming = new Map<string, Link[]>(),
    unresolved: Link[] = [];
  const seen = new Set<string>();
  const add = (edge: Link) => {
    const key = JSON.stringify([edge.start, edge.end]);
    if (edge.start === edge.end || seen.has(key) || !sections[edge.start])
      return;
    if (seen.size >= 10000)
      throw Error("Too many clause links. Compare a shorter extract.");
    seen.add(key);
    if (!sections[edge.end]) {
      unresolved.push(edge);
      return;
    }
    const list = incoming.get(edge.end) ?? [];
    list.push(edge);
    incoming.set(edge.end, list);
  };
  stored.forEach(add);
  if (stored.length) return { incoming, unresolved };
  const terms = new Map<string, string>();
  for (const [id, { text }] of Object.entries(sections)) {
    for (const m of text.matchAll(
      /["“]([^"”\n]{2,80})["”]\s+(?:shall mean|means|has the meaning)\b/gi,
    )) {
      const term = m[1];
      if (!/\p{L}/u.test(term) || term.includes("[***]")) continue;
      if (terms.has(term) && terms.get(term) !== id)
        throw Error(
          "Ambiguous definition of “" +
            term +
            "”. Compare one agreement at a time.",
        );
      terms.set(term, id);
    }
  }
  if (terms.size > 400) throw Error("Compare up to 400 defined terms at once.");
  const escape = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = terms.size
    ? new RegExp(
        "(?<![\\p{L}\\p{N}_])(" +
          [...terms.keys()]
            .sort((a, b) => b.length - a.length)
            .map(escape)
            .join("|") +
          ")(?![\\p{L}\\p{N}_])",
        "gu",
      )
    : null;
  for (const [start, { text }] of Object.entries(sections)) {
    for (const m of text.matchAll(
      /(?:\bSections?\s+|§{1,2}\s*)(\d{1,4}(?:\.\d{1,4})*)(?![\w]|\.\d)/gi,
    )) {
      add({
        start,
        end: m[1],
        kind: "REFERENCES",
        quote: m[0],
        offset: m.index,
      });
      if (/^(Sections|§§)/i.test(m[0])) {
        const more =
          /[ \t]*(?:,[ \t]*(?:(?:and|or)[ \t]+)?|(?:and|or)[ \t]+)(\d{1,4}(?:\.\d{1,4})*)(?![\w]|\.\d)/iy;
        more.lastIndex = m.index! + m[0].length;
        let next;
        while ((next = more.exec(text)))
          add({
            start,
            end: next[1],
            kind: "REFERENCES",
            quote: next[1],
            offset: more.lastIndex - next[1].length,
          });
      }
    }
    if (pattern)
      for (const m of text.matchAll(pattern)) {
        add({
          start,
          end: terms.get(m[1])!,
          kind: "USES_DEFINITION",
          quote: m[0],
          offset: m.index,
        });
      }
  }
  return { incoming, unresolved };
}
export function compare(
  original: Sections,
  revised: Sections,
  stored: Step[] = [],
): Comparison {
  const changes: Revision[] = [];
  for (const id of new Set([
    ...Object.keys(original),
    ...Object.keys(revised),
  ])) {
    const from = original[id],
      to = revised[id];
    if (from && to && clean(from.text) === clean(to.text)) continue;
    changes.push({
      id,
      from,
      to,
      status: !from ? "Added" : !to ? "Removed" : "Edited",
    });
  }
  return {
    original,
    revised,
    changes,
    before: dependencies(original, stored),
    after: stored.length
      ? { incoming: new Map(), unresolved: [] }
      : dependencies(revised),
  };
}
export function simulate(data: Case, id: string, proposed: string) {
  if (!data.sections[id]) throw Error("Select a source section.");
  const revised: Sections = { ...data.sections };
  if (!proposed.trim()) delete revised[id];
  else {
    const parsed = parseSections(proposed);
    if (!parsed[id] || Object.keys(parsed).length !== 1)
      throw Error(
        "Keep the §" +
          id +
          " heading and edit only its body, or clear it to model removal.",
      );
    revised[id] = parsed[id];
  }
  const links = Object.values(data.paths).flat();
  if (!links.length) throw Error("The case has no stored paths to inspect.");
  return compare(data.sections, revised, links);
}
export function impacts(c: Comparison, id: string): Impact[] {
  const out = new Map<string, Impact>();
  // Walk each version independently. Joining edges from different drafts can invent a dependency.
  for (const version of ["Earlier", "Revised"] as const) {
    const index = version === "Earlier" ? c.before : c.after;
    const queue: Impact[] = [{ id, path: [], version }];
    const seen = new Set([id]);
    for (const cur of queue) {
      if (cur.path.length >= 4) continue;
      for (const edge of index.incoming.get(cur.id) ?? []) {
        if (seen.has(edge.start)) continue;
        seen.add(edge.start);
        const next = { id: edge.start, version, path: [edge, ...cur.path] };
        queue.push(next);
        const prev = out.get(edge.start);
        if (!prev || prev.path.length > next.path.length)
          out.set(edge.start, next);
      }
    }
  }
  return [...out.values()].sort((a, b) => a.path.length - b.path.length);
}
export const label = (id: string) => (id === "Preamble" ? id : "§" + id);
export function trail(item: Impact) {
  return [item.id, ...item.path.map((e) => e.end)].map(label).join(" → ");
}
type Run = { op: "equal" | "del" | "ins"; text: string };
export function redline(before: string, after: string): Run[] {
  const tokens = (s: string) =>
    s.match(/[\p{L}\p{N}_]+|\s+|[^\p{L}\p{N}_\s]/gu) ?? [];
  const a = tokens(before),
    b = tokens(after),
    runs: Run[] = [];
  const add = (op: Run["op"], text: string) => {
    if (!text) return;
    const last = runs.at(-1);
    if (last?.op === op) last.text += text;
    else runs.push({ op, text });
  };
  let i = 0,
    j = 0,
    x = a.length,
    y = b.length;
  while (i < x && j < y && a[i] === b[j]) {
    i++;
    j++;
  }
  add("equal", a.slice(0, i).join(""));
  while (i < x && j < y && a[x - 1] === b[y - 1]) {
    x--;
    y--;
  }
  // Bound memory even when both versions contain one very long section.
  if (i === x || j === y || (x - i) * (y - j) > 350000) {
    add("del", a.slice(i, x).join(""));
    add("ins", b.slice(j, y).join(""));
  } else {
    const width = y - j + 1,
      start = i,
      base = j;
    const dp = new Uint32Array((x - i + 1) * width);
    for (let p = x - 1; p >= i; p--)
      for (let q = y - 1; q >= j; q--) {
        const k = (p - start) * width + q - base;
        dp[k] =
          a[p] === b[q]
            ? 1 + dp[k + width + 1]
            : Math.max(dp[k + width], dp[k + 1]);
      }
    while (i < x || j < y) {
      const k = (i - start) * width + j - base;
      if (i < x && j < y && a[i] === b[j]) {
        add("equal", a[i++]);
        j++;
      } else if (j === y || (i < x && dp[k + width] >= dp[k + 1]))
        add("del", a[i++]);
      else add("ins", b[j++]);
    }
  }
  add("equal", a.slice(x).join(""));
  return runs;
}
