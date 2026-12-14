import { createRoot } from "react-dom/client";
import Portable from "./src/Portable";
createRoot(document.getElementById("root")!).render(
  <Portable initialScores={window.location.hash === "#benchmarks"} />,
);
