import { useId } from "react";
import { partyName, type RoomCase } from "./room";
import type { EventRow } from "./review";

type Edge = {
  start: string;
  end: string;
  caption: string;
  key: string;
  warning: boolean;
};
type Vertex = { id: string; label: string; level: number; row: number };
export function EvidenceTree({
  data,
  transfers,
  selected,
  focus,
  choose,
  pick,
}: {
  data: RoomCase;
  transfers: boolean;
  selected?: EventRow;
  focus: string;
  choose: (id: string) => void;
  pick: (id: string) => void;
}) {
  const marker = useId().replace(/:/g, "");
  const names = new Map<string, string>();
  const links: Edge[] = [];
  if (transfers) {
    for (const e of [...data.all, ...(data.report ? [data.report] : [])]) {
      names.set(e.src, partyName(e, data.all));
      names.set(e.dst, e.name);
      links.push({
        start: e.src,
        end: e.dst,
        key: e.source + e.dst,
        caption:
          e.source === "filing"
            ? "Disclosure"
            : e.source === "license"
              ? "Grant"
              : e.partial
                ? "Limited"
                : "Assignment",
        warning: data.issues.some((i) => i.rows.includes(e)),
      });
    }
  } else {
    const paths = Object.values(data.paths).flat();
    for (const step of paths) {
      if (links.some((e) => e.start === step.start && e.end === step.end))
        continue;
      for (const id of [step.start, step.end])
        names.set(id, data.sections[id]?.label ?? "Unavailable");
      links.push({
        start: step.start,
        end: step.end,
        key: step.end,
        caption: step.kind === "USES_DEFINITION" ? "Definition" : "Reference",
        warning: false,
      });
    }
  }
  if (!links.length) return null;
  const nodes = new Map<string, Vertex>();
  const counts: number[] = [];
  const roots = [...names.keys()].filter(
    (id) => !links.some((e) => e.end === id),
  );
  function put(id: string, level: number) {
    if (nodes.has(id)) return;
    const row = counts[level] ?? 0;
    counts[level] = row + 1;
    nodes.set(id, { id, level, row, label: names.get(id) ?? id });
  }
  roots.forEach((id) => put(id, 0));
  for (const id of [...roots, ...names.keys()]) {
    if (nodes.has(id) && !roots.includes(id)) continue;
    put(id, 0);
    const todo = [id];
    for (const n of todo)
      for (const link of links.filter((l) => l.start === n)) {
        if (!nodes.has(link.end)) {
          put(link.end, nodes.get(n)!.level + 1);
          todo.push(link.end);
        }
      }
  }
  const max = Math.max(...counts);
  const width = counts.length * 178 - 16,
    height = max * 76 + 12;
  const x = (n: Vertex) => 14 + n.level * 178;
  const y = (n: Vertex) => 14 + ((max - counts[n.level]) * 0.5 + n.row) * 76;
  const current = transfers ? selected?.dst : focus;
  const route = transfers ? [] : (data.paths[focus] ?? []);
  return (
    <div className="network-wrap">
      <div
        className="network"
        tabIndex={0}
        role="region"
        aria-label="Interactive relationship graph"
      >
        <div style={{ width, height, position: "relative" }}>
          <svg width={width} height={height} aria-hidden="true">
            <defs>
              <marker
                id={marker}
                viewBox="0 0 10 10"
                refX="9"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M0 0L10 5L0 10Z" fill="context-stroke" />
              </marker>
            </defs>
            {links.map((e) => {
              const a = nodes.get(e.start)!,
                b = nodes.get(e.end)!;
              const start = x(a) + 132,
                end = x(b) - 4,
                top = y(a) + 28,
                bottom = y(b) + 28;
              const on = transfers
                ? !!selected && selected.source + selected.dst === e.key
                : route.some((v) => v.start === e.start && v.end === e.end);
              return (
                <path
                  key={e.key + e.start}
                  d={
                    end > start
                      ? "M" +
                        start +
                        " " +
                        top +
                        " C " +
                        (start + 22) +
                        " " +
                        top +
                        ", " +
                        (end - 22) +
                        " " +
                        bottom +
                        ", " +
                        end +
                        " " +
                        bottom
                      : "M" +
                        start +
                        " " +
                        top +
                        " Q " +
                        (start + 14) +
                        " " +
                        (top + 34) +
                        " " +
                        start +
                        " " +
                        (top + 35) +
                        " L " +
                        end +
                        " " +
                        (bottom + 35) +
                        " L " +
                        end +
                        " " +
                        bottom
                  }
                  fill="none"
                  stroke={e.warning ? "#ba6615" : on ? "#12634e" : "#91aa9e"}
                  strokeWidth={on ? 2.7 : 1.6}
                  strokeDasharray={e.warning ? "4 3" : ""}
                  markerEnd={"url(#" + marker + ")"}
                />
              );
            })}
          </svg>
          {[...nodes.values()].map((n) => {
            const edges = links.filter((l) => l.end === n.id);
            const edge = edges[0] ?? links.find((l) => l.start === n.id)!;
            return (
              <button
                key={n.id}
                className={
                  "vertex " + (edges.some((e) => e.warning) ? "disputed" : "")
                }
                style={{ left: x(n), top: y(n) }}
                aria-pressed={current === n.id}
                title={n.label}
                onClick={() => (transfers ? pick(edge.key) : choose(n.id))}
              >
                <small>
                  {transfers
                    ? edges.length
                      ? edge.caption
                      : "Origin"
                    : "§" + n.id}
                </small>
                <b>{n.label}</b>
              </button>
            );
          })}
        </div>
      </div>
      <small>
        Choose a node to inspect its source.{" "}
        {transfers
          ? "Dashed lines flag claims for review."
          : "The selected reference path appears in green."}
      </small>
    </div>
  );
}
