import { Brand, Theme } from "./Brand";
import { useState } from "react";
import { ChartBar, FileText } from "@phosphor-icons/react";
import "@fontsource-variable/dm-sans";
import "@fontsource/source-serif-4/latin-400.css";
import "./style.css";
import { FileReview } from "./Nda";
import { checkScreen, type Screen } from "./nda";
import V6Results from "./V6Results";
import "./demo.css";

const [saved] = Object.values(
  import.meta.glob<Screen>("../../results/v6-example.json", {
    import: "default",
    eager: true,
  }),
);
const example = checkScreen(saved);
const start = example.rows.find((r) => r.title === "Retention after return");

export default function Demo({
  initialScores = false,
}: {
  initialScores?: boolean;
}) {
  const [scores, showScores] = useState(initialScores);
  return (
    <div className="n-app d-sample">
      <header>
        <Brand
          subtitle="Fictional NDA · Saved analysis"
          home={
            typeof location !== "undefined" &&
            location.pathname.endsWith("/demo/")
              ? "../"
              : null
          }
        />
        <nav aria-label="Demo">
          <button aria-pressed={!scores} onClick={() => showScores(false)}>
            <FileText /> Review
          </button>
          <button aria-pressed={scores} onClick={() => showScores(true)}>
            <ChartBar /> Benchmarks
          </button>
        </nav>
        <div className="n-utilities">
          <Theme />
        </div>
      </header>
      <div className="n-content" hidden={scores}>
        <FileReview
          report={example}
          name="Birch Point × Harbor Street"
          initialIndex={start?.index}
        />
      </div>
      {scores && (
        <div className="d-study">
          <V6Results />
        </div>
      )}
      <footer>
        This demo uses a saved SelfGraph and HydraDB analysis. Reviews stay in
        this tab. Live document screening runs in the local app.
      </footer>
    </div>
  );
}
