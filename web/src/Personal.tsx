import { useEffect, useRef, useState } from "react";
import { LockSimple, Key, X } from "@phosphor-icons/react";
import type { Screen } from "./nda";
import {
  asBase64,
  checkAccount,
  protectKey,
  unlockKey,
  type Account,
  type Envelope,
} from "./deviceKey";

function session() {
  if (
    typeof window === "undefined" ||
    window.location.hostname !== "127.0.0.1" ||
    window.location.protocol !== "http:"
  )
    return;
  return (
    document.querySelector<HTMLMetaElement>('meta[name="local-session"]') ??
    undefined
  );
}

async function request(packet: object) {
  const token = session()?.content;
  if (!token) throw Error("Open the local launcher to use a personal key.");
  const res = await fetch("/personal", {
    method: "POST",
    credentials: "omit",
    referrerPolicy: "same-origin",
    redirect: "error",
    cache: "no-store",
    headers: { "Content-Type": "application/json", "X-Local-Session": token },
    body: JSON.stringify(packet),
    signal: AbortSignal.timeout(300000),
  }).catch(() => {
    throw Error(
      "Cannot reach the local helper. Check your account before retrying a write.",
    );
  });
  const result = await res.json().catch(() => null);
  if (!res.ok || !result)
    throw Error(result?.message || "Reopen your local launcher and try again.");
  return result;
}

export function useShip() {
  const local = session();
  const [saved, record] = useState<Envelope | null>();
  const [name, identify] = useState("");
  const [busy, working] = useState(false);
  const [status, say] = useState("");
  const [consent, authorize] = useState(false);
  const [connected, setConnected] = useState(false);
  const current = useRef<Account | null>(null);
  const timer = useRef<number | undefined>(undefined);
  const epoch = useRef(0);
  const input = useRef<HTMLInputElement>(null);
  const database = useRef<HTMLInputElement>(null);
  const secret = useRef<HTMLInputElement>(null);
  const repeat = useRef<HTMLInputElement>(null);

  function clear() {
    for (const r of [input, secret, repeat])
      if (r.current) r.current.value = "";
  }
  function lock() {
    epoch.current++;
    window.clearTimeout(timer.current);
    current.current = null;
    clear();
    identify("");
    setConnected(false);
    authorize(false);
    say("Locked. Unlock again to use Ship.");
  }
  function reset() {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(lock, 15 * 60 * 1000);
  }
  useEffect(() => {
    if (!local) return;
    let active = true;
    request({ action: "load" })
      .then((res) => {
        if (active) record(res.record);
      })
      .catch(() => {
        if (active)
          say("Could not open the local key store. Restart the helper.");
      });
    window.addEventListener("pagehide", lock);
    return () => {
      active = false;
      epoch.current++;
      window.removeEventListener("pagehide", lock);
      window.clearTimeout(timer.current);
      current.current = null;
    };
  }, [local]);
  async function run(fn: () => Promise<string>) {
    if (busy) return;
    const start = epoch.current;
    working(true);
    say("Working on your request…");
    try {
      const result = await fn();
      if (start === epoch.current) say(result);
    } catch (e) {
      if (start === epoch.current)
        say(e instanceof Error ? e.message : "Operation failed.");
    } finally {
      working(false);
      authorize(false);
    }
  }
  function enter(remember: boolean) {
    const start = epoch.current;
    return run(async () => {
      const pass = secret.current?.value ?? "";
      let account: Account;
      if (saved) {
        clear();
        account = await unlockKey(saved, pass);
      } else {
        account = checkAccount({
          key: input.current?.value.trim() ?? "",
          database: database.current?.value.trim() ?? "",
        });
        if (remember) {
          if (!pass || repeat.current?.value !== pass)
            throw Error("Enter the same passphrase twice.");
          const encrypted = await protectKey(account, pass);
          if (start !== epoch.current) return "";
          await request({ action: "save", record: encrypted });
          record(encrypted);
        }
        clear();
      }
      if (start !== epoch.current) return "";
      current.current = account;
      identify(account.database);
      reset();
      return remember || saved
        ? "Unlocked on this device. Check the connection to enable full screening."
        : "Using a session key. Check the connection to enable full screening.";
    });
  }
  function forget() {
    if (
      !saved ||
      !window.confirm(
        "Remove this encrypted key from this device? Existing Ship graphs will remain in your account.",
      )
    )
      return;
    lock();
    void run(async () => {
      await request({ action: "forget", record: saved });
      record(null);
      return "Saved key removed from this device.";
    });
  }
  function check() {
    const start = epoch.current;
    setConnected(false);
    return run(async () => {
      if (!current.current) throw Error("Unlock the key first.");
      reset();
      const res = await request({ action: "check", ...current.current });
      if (start === epoch.current) setConnected(true);
      return res.message;
    });
  }
  function store(report: Screen) {
    if (!consent || !connected) return;
    return run(async () => {
      if (!current.current) throw Error("Unlock the key first.");
      reset();
      return (
        await request({
          action: "store",
          ...current.current,
          links: report.provisions,
        })
      ).message;
    });
  }
  async function screen(bytes: Uint8Array, format: string) {
    if (
      !connected ||
      !consent ||
      !current.current ||
      busy ||
      local?.dataset.full !== "yes"
    )
      throw Error("Check your account and authorize screening first.");
    reset();
    authorize(false);
    say("");
    const response = await request({
      action: "full",
      ...current.current,
      source: asBase64(bytes),
      format,
      confirm: true,
    });
    return response as { report: Screen; collection: string | null };
  }
  return {
    available: Boolean(local),
    full: local?.dataset.full === "yes",
    saved,
    name,
    busy,
    status,
    consent,
    authorize,
    connected,
    input,
    database,
    secret,
    repeat,
    clear,
    lock,
    forget,
    enter,
    check,
    store,
    screen,
  };
}

export default function Personal({
  ship: s,
  report,
  reading,
}: {
  ship: ReturnType<typeof useShip>;
  report?: Screen;
  reading: boolean;
}) {
  const [remember, choose] = useState(false);
  const disabled = s.busy || reading;
  const canSend = report ? report.links > 0 && report.links <= 500 : s.full;
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    function openFromLink() {
      if (location.hash === "#hydradb" && !dialog.current?.open)
        dialog.current?.showModal();
    }
    openFromLink();
    window.addEventListener("hashchange", openFromLink);
    return () => window.removeEventListener("hashchange", openFromLink);
  }, []);
  return (
    <>
      <button
        type="button"
        className="p-trigger"
        aria-haspopup="dialog"
        onClick={() => dialog.current?.showModal()}
        disabled={disabled}
      >
        <Key />
        {s.connected ? "HydraDB connected" : "HydraDB key"}
      </button>
      <dialog
        className="p-account"
        ref={dialog}
        aria-labelledby="p-settings"
        onClose={() => {
          s.clear();
          if (report) s.authorize(false);
          if (location.hash === "#hydradb" && location.protocol !== "file:")
            history.replaceState(null, "", location.pathname + location.search);
        }}
      >
        <div className="p-top">
          <div className="n-cap">
            <Key />
            {s.available ? "Local settings" : "Personal setup"}
          </div>
          <button
            aria-label="Close settings"
            onClick={() => dialog.current?.close()}
          >
            <X />
          </button>
        </div>
        <h2 id="p-settings">
          {s.name
            ? (s.connected ? "Connected to " : "Unlocked for ") + s.name
            : s.saved
              ? "Unlock saved HydraDB key"
              : "Connect your own HydraDB key"}
        </h2>
        {!s.available ? (
          <>
            <p>
              Browser screening needs no key. For an encrypted saved key and
              full V6 screening, extract the personal package and run the
              following command in that folder with uv and Git installed.
            </p>
            <code>
              uv run --frozen --no-dev --python 3.12 connect.py --full
            </code>
            <p>
              Only enter your key in the local 127.0.0.1 window. The first full
              launch downloads the required packages and models.
            </p>
            {typeof location !== "undefined" &&
              location.protocol !== "file:" && (
                <a href="./dealtrace-personal.zip" download>
                  Download personal package
                </a>
              )}
          </>
        ) : (
          <>
            {s.saved === undefined ? (
              <p>Opening local key store…</p>
            ) : !s.name ? (
              <fieldset disabled={disabled}>
                {!s.saved && (
                  <>
                    <div className="p-fields">
                      <label>
                        Database
                        <input
                          ref={s.database}
                          defaultValue="default-tenant"
                          maxLength={96}
                          autoComplete="off"
                        />
                      </label>
                      <label>
                        HydraDB API key
                        <input
                          ref={s.input}
                          type="password"
                          autoComplete="off"
                          placeholder="Paste your key"
                          maxLength={2048}
                        />
                      </label>
                    </div>
                    <label className="p-approve">
                      <input
                        type="checkbox"
                        checked={remember}
                        onChange={(e) => choose(e.target.checked)}
                      />
                      Remember this key on this device
                    </label>
                  </>
                )}
                {(s.saved || remember) && (
                  <>
                    <div className="p-fields">
                      <label>
                        Local passphrase
                        <input
                          key={s.saved ? "unlock" : "new"}
                          type="password"
                          autoComplete="off"
                          ref={s.secret}
                          placeholder={
                            s.saved ? "Unlock your key" : "12+ characters"
                          }
                          maxLength={512}
                        />
                      </label>
                      {!s.saved && (
                        <label>
                          Repeat passphrase
                          <input
                            ref={s.repeat}
                            type="password"
                            autoComplete="off"
                            maxLength={512}
                          />
                        </label>
                      )}
                    </div>
                    <p>
                      {s.saved
                        ? "Unlock the encrypted key for this session."
                        : "Use a unique passphrase. Encryption happens in this tab. A lost passphrase cannot be recovered."}
                    </p>
                  </>
                )}
                <div className="p-actions">
                  <button
                    className="n-primary"
                    onClick={() => s.enter(remember)}
                  >
                    {s.saved
                      ? "Unlock"
                      : remember
                        ? "Save encrypted key"
                        : "Use for this session"}
                  </button>
                  {s.saved && (
                    <button onClick={s.forget}>Forget saved key</button>
                  )}
                </div>
              </fieldset>
            ) : (
              <>
                <div className="p-actions">
                  <button
                    className="n-primary"
                    disabled={disabled}
                    onClick={s.check}
                  >
                    {s.connected ? "Recheck connection" : "Check connection"}
                  </button>
                  <button disabled={disabled} onClick={s.lock}>
                    <LockSimple />
                    Lock
                  </button>
                  {s.saved && (
                    <button disabled={disabled} onClick={s.forget}>
                      Forget saved key
                    </button>
                  )}
                </div>
                <p>
                  {s.saved ? "Encrypted on this device." : "Session only."}{" "}
                  Locks 15 minutes after the last key use. Checking reads
                  account status and collection access. Ship may meter requests.
                </p>
                {!s.full && (
                  <p>
                    Start with{" "}
                    <code>
                      uv run --frozen --no-dev --python 3.12 connect.py --full
                    </code>{" "}
                    for full V6 screening.
                  </p>
                )}
                {s.connected && canSend && (
                  <label className="p-approve">
                    <input
                      type="checkbox"
                      checked={s.consent}
                      disabled={disabled}
                      onChange={(e) => s.authorize(e.target.checked)}
                    />
                    {report
                      ? "Send " +
                        report.links +
                        " numbered links to my account."
                      : "Use full V6 for the next document and send its numbered links to my account."}{" "}
                    This reveals structure and may incur charges. Text and notes
                    stay on this device.
                  </label>
                )}
                {report &&
                  s.connected &&
                  (canSend ? (
                    <button
                      className="n-primary"
                      disabled={!s.consent || disabled}
                      onClick={() => s.store(report)}
                    >
                      Save and verify links
                    </button>
                  ) : (
                    <p>Only graphs with 1-500 links can be saved.</p>
                  ))}
              </>
            )}
            <p role="status">{s.status}</p>
          </>
        )}
        {s.connected && !report && (
          <button
            className="n-primary"
            disabled={disabled}
            onClick={() => dialog.current?.close()}
          >
            Return to review
          </button>
        )}
      </dialog>
    </>
  );
}
