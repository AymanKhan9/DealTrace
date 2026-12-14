import type { Cite, Provision, Screen, Verdict } from "./nda";

type Task = { classes: number[]; coef: number[][]; bias: number[] };
type Meta = {
  normalizer: string;
  reader: string;
  threshold: number;
  claims: string[];
  titles: string[];
  choices: Verdict[];
  bias: number[];
  terms: string[];
  rank: number[];
  tasks: Task[];
  trees: number[][][][];
  intercept: number[];
  cues: string[][];
  scope: Record<string, string[]>;
};
const encode = new TextEncoder();
export async function sha(bytes: Uint8Array) {
  const digest = await crypto.subtle.digest("SHA-256", bytes.slice());
  return Array.from(new Uint8Array(digest), (b) =>
    b.toString(16).padStart(2, "0"),
  ).join("");
}

export async function loadReader(bytes: Uint8Array) {
  const stream = new Blob([bytes.slice()])
    .stream()
    .pipeThrough(new DecompressionStream("gzip"));
  const data = await new Response(stream).arrayBuffer();
  const size = new DataView(data).getUint32(0, true);
  const meta: Meta = JSON.parse(
    new TextDecoder().decode(new Uint8Array(data, 4, size)),
  );
  const terms = new Map(meta.terms.map((w, i) => [w, i]));
  const weights = new Float32Array(data, 4 + size);
  if (weights.length !== terms.size * 52 || meta.tasks.length !== 17)
    throw Error("Incomplete reader.");
  meta.terms = [];
  return { meta, terms, weights };
}
type Reader = Awaited<ReturnType<typeof loadReader>>;

export function parseText(bytes: Uint8Array) {
  if (bytes.length === 0 || bytes.length > 5 * 1024 * 1024)
    throw Error("Choose nonempty UTF-8 text up to 5 MiB.");
  const input = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  if (
    input.length > 360000 ||
    /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(input)
  )
    throw Error("Use plain UTF-8 text with at most 180,000 characters.");
  const chars: string[] = [],
    raw: number[] = [],
    positions: number[] = [];
  let offset = bytes[0] === 239 && bytes[1] === 187 && bytes[2] === 191 ? 3 : 0,
    unit = 0;
  for (let i = 0; i < input.length;) {
    const c = String.fromCodePoint(input.codePointAt(i)!);
    i += c.length;
    raw.push(offset);
    positions[unit] = chars.length;
    unit += c.length;
    offset +=
      c.length === 2
        ? 4
        : c.charCodeAt(0) < 128
          ? 1
          : c.charCodeAt(0) < 2048
            ? 2
            : 3;
    if (c === "\r" && input[i] === "\n") {
      i++;
      offset++;
    }
    chars.push(c === "\r" ? "\n" : c);
  }
  raw.push(offset);
  positions[unit] = chars.length;
  if (chars.length > 180000)
    throw Error("Use up to 180,000 readable characters.");
  const text = chars.join("");
  const spans: Cite[] = [];
  const cut =
    /\n+|(?<=[.!?;])\s+(?=[A-Z(\d•])|(?<!\s)\s+(?=\([a-z0-9]{1,3}\)\s)/g;
  let last = 0;
  const add = (from: number, end: number) => {
    const prev = spans.at(-1);
    let start = from;
    if (prev && /^(?:section\s+)?\d+(?:\.\d+)*\.$/i.test(prev.quote)) {
      start = prev.start;
      spans.pop();
    }
    spans.push({
      start,
      end,
      quote: chars.slice(start, end).join(""),
      raw_start: raw[start],
      raw_end: raw[end],
    });
    if (spans.length > 600)
      throw Error("Choose a shorter agreement with up to 600 passages.");
  };
  for (const end of [
    ...Array.from(text.matchAll(cut), (m) => positions[m.index!]),
    chars.length,
  ]) {
    let a = last,
      b = end;
    last = end;
    while (a < b && /\s/u.test(chars[a])) a++;
    while (b > a && /\s/u.test(chars[b - 1])) b--;
    while (b - a > 1500) {
      let p = a + 1500;
      while (p >= a + 600 && chars[p] !== " ") p--;
      if (p < a + 600) p = a + 1500;
      add(a, p);
      a = p;
      while (a < b && /\s/u.test(chars[a])) a++;
    }
    if (b > a) add(a, b);
  }
  if (spans.length < 3) throw Error("At least three passages are required.");
  return { text, spans };
}

// Mirrors the provision rules for local inspection, with no database dependency.
export function relationships(spans: string[]) {
  const item =
    /^\s*(?:[•▪–-]|\((?:\d{1,2}|[a-z]|[ivx]{1,5})\)|(?:[a-z]|[ivx]{1,5}|\d{1,2})[.)]\s)/i;
  const exception =
    /\b(?:except|provided,? however|unless|but excluding|shall not (?:include|apply)|notwithstanding|other than|exclusions?|does not include|excluding|exceptions?)\b/i;
  const nodes = new Map<string, number>();
  const edges = new Map<string, Provision>();
  function link(i: number, kind: string, j: number) {
    edges.set([i, kind, j].join("/"), [i, kind, j]);
  }
  for (const [i, s] of spans.entries()) {
    const m = s.match(/^\s*(?:section\s+)?(\d+(?:\.\d+)*)(?:[.)\s]|$)/i);
    if (m) nodes.set(m[1], nodes.has(m[1]) ? -1 : i);
  }
  let head = -1;
  for (const [i, txt] of spans.entries()) {
    const prev = spans[i - 1] ?? "";
    if (
      i &&
      (/[:,;]$| (?:or|and)$/.test(prev) ||
        item.test(txt) ||
        /^\p{Ll}/u.test(txt))
    ) {
      if (head === -1 || prev.endsWith(":") || i - head > 12) head = i - 1;
      link(i, exception.test(spans[head]) ? "EXCEPTION" : "GOVERNED_BY", head);
      if (head < i - 1) link(i, "SIBLING", i - 1);
    } else head = -1;
    if (i && exception.test(Array.from(txt).slice(0, 90).join("")))
      link(i, "EXCEPTION", i - 1);
    if (
      i &&
      Array.from(prev).length < 74 &&
      !/[.;]$/.test(prev) &&
      Array.from(txt).length > 60
    )
      link(i, "HEADING", i - 1);
    for (const ref of txt.matchAll(
      /(?:\b(?:section|paragraph|clause|article)\s+|§\s*)(\d+(?:\.\d+)*)/gi,
    )) {
      const to = nodes.get(ref[1]) ?? -1;
      if (to >= 0 && to !== i) link(i, "REFERENCES", to);
    }
  }
  return Array.from(edges.values()).sort(
    (a, b) =>
      a[0] - b[0] || (a[1] === b[1] ? a[2] - b[2] : a[1] < b[1] ? -1 : 1),
  );
}

const sum = (xs: number[]) => xs.reduce((x, y) => x + y, 0);
const dot = (x: number[], w: number[]) =>
  w.reduce((s, v, k) => s + v * x[k], 0);
const order = (xs: number[]) =>
  xs.map((_, k) => k).sort((a, b) => xs[b] - xs[a]);
const norm = (x: number[]) => {
  const s = sum(x);
  return x.map((v) => v / s);
};
const softmax = (x: number[]) => {
  const m = Math.max(...x);
  return norm(x.map((v) => Math.exp(v - m)));
};

function margins(s: string, { terms, weights, meta }: Reader) {
  const tokens =
    s
      .toLowerCase()
      .normalize("NFKD")
      .replace(/\p{M}/gu, "")
      .match(/[\p{L}\p{N}_]{2,}/gu) ?? [];
  const freq = new Map<number, number>();
  function bump(word: string) {
    const id = terms.get(word);
    if (id !== undefined) freq.set(id, (freq.get(id) ?? 0) + 1);
  }
  tokens.forEach((t, i) => {
    bump(t);
    if (i) bump(tokens[i - 1] + " " + t);
  });
  const values = meta.bias.map(() => 0);
  let length = 0;
  for (const [id, count] of freq) {
    const w = (1 + Math.log(count)) * weights[id * 52];
    length += w * w;
    for (let i = 0; i < 51; i++) values[i] += w * weights[id * 52 + 1 + i];
  }
  return values.map((v, i) => meta.bias[i] + v / (Math.sqrt(length) || 1));
}

function rank(raw: number[][], edges: Provision[], j: number, w: number[]) {
  const a = raw.map((x) => x[j * 3]);
  const best = Math.max(...a);
  const clip = (x: number) => Math.max(-1, Math.min(x, 3));
  const v = a.map((score, i) => [
    score,
    score * Math.max(-1, Math.min(1, score)),
    score - best,
    Math.max(raw[i][3 * j + 1], raw[i][3 * j + 2]),
    ...[1, -1, 2, -2].map((k) => clip(a[i - k] ?? -2)),
  ]);
  for (const group of [
    ["GOVERNED_BY", "EXCEPTION"],
    ["REFERENCES", "HEADING"],
    ["SIBLING"],
  ]) {
    const links = edges.filter((e) => group.includes(e[1]));
    const parent = a.map(() => -2),
      child = a.map(() => -2),
      sib = a.map(() => -2);
    for (const [i, , k] of links) {
      parent[i] = Math.max(parent[i], a[k]);
      child[k] = Math.max(child[k], a[i]);
    }
    for (const [i, , k] of links) sib[i] = Math.max(sib[i], child[k]);
    v.forEach((row, i) =>
      row.push(clip(parent[i]), clip(child[i]), clip(sib[i])),
    );
  }
  return order(v.map((x) => dot(x, w)))
    .slice(0, 3)
    .sort((x, y) => x - y);
}

function features(m: number[][], words: string[], j: number, meta: Meta) {
  const text = words.map((s) => s.toLowerCase().trim().replace(/\s+/g, " "));
  const column = (k: number) => m.map((row) => row[3 * j + k]);
  const xs = column(0),
    [i, k] = order(xs),
    max = [0, 1, 2].map((c) => Math.max(...column(c)));
  function flags(rules: string[]) {
    const regex = rules.map((s) => new RegExp(s));
    return text.map((t) => regex.map((r) => Number(r.test(t))));
  }
  const cues = flags(meta.cues[j]);
  const total = meta.cues[j].map((_, c) => Math.max(...cues.map((r) => r[c])));
  const [p, q, r, t] = total;
  const marks = flags(meta.scope[j] ?? []);
  const counts = marks[0].map((_, c) => sum(marks.map((row) => row[c])));
  const scope = counts.length
    ? [
        ...counts.map((v) => Math.min(1, v)),
        ...counts.map((v) => Math.min(2, v) * 0.5),
      ]
    : Array(12).fill(0);
  return [
    ...max,
    ...[0, 1, 2].map((c) => sum(column(c)) / 3),
    ...m[k].slice(j * 3, j * 3 + 3),
    column(1)[i] - column(2)[i],
    xs[i] - xs[k],
    max[1] - max[2],
    Math.max(...cues.map(sum)),
    sum(total),
    xs.filter((v) => v > 0).length,
    Math.log1p(sum(text.map((s) => Array.from(s).length))) / 4,
    ...total,
    ...cues[i],
    p * q,
    p * r,
    q * r,
    p * t,
    ...meta.titles.map((_, c) => Math.max(...m.map((row) => row[3 * c]))),
    ...meta.titles.map((_, c) => Number(c === j)),
    ...scope,
  ];
}

function predict(x: number[], j: number, meta: Meta) {
  const design = x.flatMap((v, k) =>
    k < 6
      ? [v]
      : k < 12
        ? [v * 0.45]
        : k < 16
          ? [v * 0.16]
          : k < 28
            ? [v * 0.48]
            : k < 45
              ? [v * 0.22]
              : k < 62
                ? []
                : [0.6 * v],
  );
  const task = meta.tasks[j];
  const logits = task.coef.map((w, k) => dot(design, w) + task.bias[k]);
  const proba = softmax(logits.length === 1 ? [0, logits[0]] : logits);
  const linear = norm(
    meta.choices.map((_, k) =>
      Math.max(1e-6, proba[task.classes.indexOf(k)] ?? 0),
    ),
  );
  const pooled = meta.intercept.slice();
  for (const step of meta.trees)
    step.forEach((tree, k) => {
      let node = tree[0];
      while (node.length > 1)
        node = tree[x[node[0]] <= node[1] ? node[2] : node[3]];
      pooled[k] += node[0];
    });
  return norm(
    softmax(pooled).map((v, i) => Math.max(1e-6, 0.6 * linear[i] + 0.4 * v)),
  );
}

export async function screenText(
  raw: Uint8Array,
  reader: Reader,
  model: string,
) {
  const { text, spans } = parseText(raw),
    { meta } = reader;
  const quotes = spans.map((s) => s.quote);
  const provisions = relationships(quotes);
  const m = quotes.map((s) => margins(s, reader));
  const probabilities: number[][] = [];
  const rows = meta.titles.map((title, index) => {
    const hits = rank(m, provisions, index, meta.rank);
    const v = features(
      hits.map((i) => m[i]),
      hits.map((i) => quotes[i]),
      index,
      meta,
    );
    const p = predict(v, index, meta);
    probabilities.push(p);
    const [id] = order(p);
    return {
      index,
      title,
      claim: meta.claims[index],
      hits,
      links: provisions.filter(
        ([a, , b]) => hits.includes(a) && hits.includes(b),
      ),
      verdict: meta.choices[id],
      confidence: p[id],
      priority: p[id] < meta.threshold,
    };
  });
  const report: Screen = {
    rows,
    spans,
    text,
    model: "browser-" + model,
    normalizer: meta.normalizer,
    source_sha256: await sha(raw),
    text_sha256: await sha(encode.encode(text)),
    provisions,
    links: provisions.length,
    flan: false,
    threshold: meta.threshold,
  };
  return { report, probabilities };
}
