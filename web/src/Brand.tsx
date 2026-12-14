import { useState, useEffect } from "react";
import { TreeStructure, Sun, Moon } from "@phosphor-icons/react";
import "./brand.css";

export function Brand({
  home = "./",
  subtitle,
}: {
  home?: string | null;
  subtitle?: string;
}) {
  const word = (
    <>
      <TreeStructure weight="bold" aria-hidden />
      DealTrace
    </>
  );
  return (
    <div className="dt-identity">
      {home ? (
        <a className="dt-mark" href={home} aria-label="DealTrace home">
          {word}
        </a>
      ) : (
        <strong className="dt-mark">{word}</strong>
      )}
      {subtitle && <span>{subtitle}</span>}
    </div>
  );
}

export function personalHome() {
  // Key controls only exist on literal loopback in the full local app.
  return typeof location !== "undefined" &&
    location.hostname === "localhost" &&
    location.port === "8731" &&
    location.protocol === "http:"
    ? "http://127.0.0.1:8731/browser/"
    : "./browser/";
}

const pref = "dealtrace:appearance";
function mode() {
  if (typeof document === "undefined") return "";
  try {
    const m = localStorage.getItem(pref);
    if (m === "light" || m === "dark") return m;
  } catch {}
  return "";
}
if (typeof document !== "undefined" && mode())
  document.documentElement.dataset.theme = mode();
export function Theme() {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    function sync() {
      const saved = mode();
      if (saved) document.documentElement.dataset.theme = saved;
      else delete document.documentElement.dataset.theme;
      setDark(saved ? saved === "dark" : media.matches);
    }
    sync();
    window.addEventListener("storage", sync);
    media.addEventListener("change", sync);
    return () => {
      window.removeEventListener("storage", sync);
      media.removeEventListener("change", sync);
    };
  }, []);
  const label = dark ? "Use light mode" : "Use dark mode";
  return (
    <button
      type="button"
      className="dt-theme"
      title={label}
      aria-label={label}
      onClick={() => {
        const next = dark ? "light" : "dark";
        document.documentElement.dataset.theme = next;
        try {
          localStorage.setItem(pref, next);
        } catch {}
        setDark(!dark);
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}
