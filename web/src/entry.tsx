import { createRoot, hydrateRoot } from "react-dom/client";
import "@fontsource-variable/dm-sans";
import Landing from "./Landing";

const search = new URLSearchParams(location.search);
const target = document.getElementById("root")!;
const standalone = import.meta.env.MODE === "site";
if (
  !standalone &&
  ["view", "effective", "cutoff", "baseline"].some((key) => search.has(key))
) {
  target.replaceChildren();
  document.title =
    search.get("view") === "nda"
      ? "DealTrace | NDA review"
      : search.get("view") === "desk"
        ? "DealTrace | Rights review"
        : "DealTrace · CytoDyn diligence";
  import("./main").catch(() => {
    document.getElementById("root")!.textContent =
      "Could not open your workspace. Refresh to try again.";
  });
} else {
  const view = <Landing standalone={standalone} />;
  if (target.hasChildNodes()) hydrateRoot(target, view);
  else createRoot(target).render(view);
}
