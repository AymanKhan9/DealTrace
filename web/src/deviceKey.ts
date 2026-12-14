// The helper stores only this sealed envelope. The passphrase never leaves this tab.
export type Account = { key: string; database: string };
export type Envelope = { salt: string; iv: string; ciphertext: string };
const utf8 = new TextEncoder();
const purpose = utf8.encode("dealtrace:personal:ship:v1");
export function asBase64(bytes: Uint8Array) {
  let out = "";
  for (let i = 0; i < bytes.length; i += 16384)
    out += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return btoa(out);
}
const unpack = (value: string) =>
  Uint8Array.from(atob(value), (c) => c.charCodeAt(0));

export function checkAccount(account: Account) {
  if (typeof account?.key !== "string" || !/^[!-~]{1,2048}$/.test(account.key))
    throw Error("Enter your HydraDB API key.");
  if (
    typeof account.database !== "string" ||
    !/^[a-zA-Z0-9_-]{1,96}$/.test(account.database)
  )
    throw Error("Check your Ship database name.");
  return { key: account.key, database: account.database };
}

async function derive(secret: string, salt: Uint8Array) {
  const base = await crypto.subtle.importKey(
    "raw",
    utf8.encode(secret),
    "PBKDF2",
    false,
    ["deriveKey"],
  );
  return crypto.subtle.deriveKey(
    { name: "PBKDF2", salt: salt.slice(), iterations: 600000, hash: "SHA-256" },
    base,
    { name: "AES-GCM", length: 256 },
    false,
    ["encrypt", "decrypt"],
  );
}

export async function protectKey(
  account: Account,
  secret: string,
): Promise<Envelope> {
  if (secret.trim().length < 12 || secret === account.key)
    throw Error("Use a separate passphrase with at least 12 characters.");
  const salt = crypto.getRandomValues(new Uint8Array(16));
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await derive(secret, salt);
  const data = await crypto.subtle.encrypt(
    { name: "AES-GCM", iv, additionalData: purpose },
    key,
    utf8.encode(JSON.stringify(checkAccount(account))),
  );
  return {
    salt: asBase64(salt),
    iv: asBase64(iv),
    ciphertext: asBase64(new Uint8Array(data)),
  };
}

export async function unlockKey(
  record: Envelope,
  secret: string,
): Promise<Account> {
  try {
    const key = await derive(secret, unpack(record.salt));
    const decrypted = await crypto.subtle.decrypt(
      { name: "AES-GCM", iv: unpack(record.iv), additionalData: purpose },
      key,
      unpack(record.ciphertext),
    );
    return checkAccount(JSON.parse(new TextDecoder().decode(decrypted)));
  } catch {
    throw Error(
      "Could not unlock. Check your passphrase or remove the saved key and start again.",
    );
  }
}
