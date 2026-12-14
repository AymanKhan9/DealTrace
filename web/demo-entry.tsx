import { createRoot } from "react-dom/client";
import Demo from "./src/Demo";

createRoot(document.getElementById("root")!).render(
  <Demo initialScores={window.location.hash === "#benchmarks"} />,
);
