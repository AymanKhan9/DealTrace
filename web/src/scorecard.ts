export function buildReport(template: string, source?: string) {
  const payload = source?.match(
    /<script type="application\/json" id="data">([^<]+)<\/script>/,
  )?.[1];
  if (!payload) return;
  try {
    const report = JSON.parse(payload);
    const n = report.n;
    if (
      n?.questions !== 123 * 17 ||
      n?.reader !== "FLAN-T5-small" ||
      !n.arms?.graph ||
      !report.curves?.filtered
    )
      return;
    const near = n.comparisons.nearby;
    const net = near.complete.wins - near.complete.losses;
    const multi = near.multi.wins - near.multi.losses;
    const delta = (
      100 *
      (n.arms.graph.accuracy - n.arms.hybrid.accuracy)
    ).toFixed(2);
    return {
      net,
      multi,
      delta,
      html: template.replace("__BENCH5_DATA__", () =>
        JSON.stringify(report).replaceAll("<", "\\u003c"),
      ),
    };
  } catch {
    return;
  }
}

// srcdoc is isolated from the workspace. Follow the host color scheme without modifying scored data.
export function themedStudy(html: string) {
  return html.replace(
    "</head>",
    `<style>
    :root{color-scheme:light dark;
      --foreground:light-dark(#101e19,#eff6f1);--border:light-dark(#dce4df,#32443b);
      --background:light-dark(#fefefd,#18221e);--muted-foreground:light-dark(#52615b,#b3c4ba);
      --secondary:light-dark(#f1f6f3,#203c31);--chart-2:light-dark(#046644,#83dbac);
      --chart-4:light-dark(#805920,#f2c582)}
    .track{background:transparent}
    button:focus-visible,select:focus-visible{outline:2px solid var(--chart-2);outline-offset:2px}
  </style></head>`,
  );
}
