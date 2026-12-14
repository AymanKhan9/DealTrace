import type { Case, EventRow, Finding, Params } from "./review";

export type WindowDates = Params & { baseline: string };
export const roomStart = "2019-12-17";
export const roomEnd = "2022-01-07";
export const displayDate = (iso: string) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  });
export function comparisonDates(p: Params): WindowDates {
  if (p.cutoff > roomEnd) return { ...p, baseline: roomEnd };
  return {
    effective: p.effective,
    baseline:
      p.cutoff < roomEnd
        ? p.cutoff
        : p.effective < roomEnd
          ? p.effective
          : "2022-01-06",
    cutoff: roomEnd,
  };
}
export function validDates(d: WindowDates) {
  return (
    [d.effective, d.baseline, d.cutoff].every(
      (x) =>
        /^\d{4}-\d{2}-\d{2}$/.test(x) &&
        x >= roomStart &&
        x <= "2100-12-31" &&
        Number.isFinite(Date.parse(x)) &&
        new Date(x).toISOString().slice(0, 10) === x,
    ) && d.baseline <= d.cutoff
  );
}
export function records(data: Case) {
  return [
    ...data.chain,
    ...(data.extra ?? []),
    ...(data.report ? [data.report] : []),
  ];
}
export function eventLabel(e: EventRow) {
  if (e.partial) return "Partial scope";
  if (e.source === "filing") return "Reported entry";
  if (e.source === "license") return "Original grant";
  return e.section === "Third recital"
    ? "Transfer in recital"
    : "Effective transfer";
}
export function changeSet(before: Case, after: Case, findings: Finding[]) {
  const key = (e: EventRow) =>
    JSON.stringify([
      e.src,
      e.dst,
      e.name,
      e.when,
      e.available,
      e.source,
      e.section,
      e.note,
    ]);
  const old = new Set(records(before).map(key));
  const current = new Set(records(after).map(key));
  const added = records(after).filter((e) => !old.has(key(e)));
  const removed = records(before).filter((e) => !current.has(key(e)));
  const changed = !!(
    added.length ||
    removed.length ||
    before.holder !== after.holder
  );
  const dependent = findings.filter((f) => changed && f.trackHolder);
  const recheck = findings.filter((f) => f.status === "Recheck");
  const requests: { id: string; text: string }[] = [];
  for (const issue of after.issues ?? [])
    requests.push({ id: "2.1", text: issue.kind + " · " + issue.detail });
  if (after.chain.some((e) => /recital/i.test(e.section)))
    requests.push({
      id: "2.1",
      text: "Obtain the signed 2020 assignment. The later exhibit describes this transfer only in a recital.",
    });
  else if (after.chain.length === 1 && after.holder)
    requests.push({
      id: "2.1",
      text: "Request the assignment history through the effective date. The original grant alone cannot confirm later transfers.",
    });
  else if (!after.chain.length)
    requests.push({
      id: "2.1",
      text: "Request evidence of the original grant. No licensee is documented for these dates.",
    });
  if (after.redacted && after.chain.length)
    requests.push({
      id: "1.27",
      text: "Request the unredacted Competitive Product definition before assessing the acquisition trigger.",
    });
  return { added, removed, changed, dependent, recheck, requests };
}
export function saveText(name: string, contents: string, mime = "text/plain") {
  const url = URL.createObjectURL(
    new Blob([contents], { type: mime + ";charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
