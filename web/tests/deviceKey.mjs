import { test } from "node:test";
import assert from "node:assert/strict";
import {
  protectKey,
  unlockKey,
  checkAccount,
  asBase64,
} from "../src/deviceKey.ts";
const account = { key: "fictional-only-key", database: "example-db" };
const phrase = "local shared sample phrase";
test("Saved credential is randomized and survives reopening with the same passphrase", async () => {
  const record = await protectKey(account, phrase);
  const copy = await protectKey(account, phrase);
  assert.notDeepEqual(copy, record);
  assert.deepEqual(Object.keys(record).sort(), ["ciphertext", "iv", "salt"]);
  for (const item of [account.key, account.database, phrase])
    assert.equal(JSON.stringify(record).includes(item), false);
  assert.deepEqual(
    await unlockKey(JSON.parse(JSON.stringify(record)), phrase),
    account,
  );
  await assert.rejects(
    () => unlockKey(record, "another passphrase"),
    /Could not unlock/,
  );
  const data = Buffer.from(record.ciphertext, "base64");
  data[4] ^= 1;
  await assert.rejects(
    () => unlockKey({ ...record, ciphertext: data.toString("base64") }, phrase),
    /Could not unlock/,
  );
});
test("No empty accounts, weak passphrases or key reuse", async () => {
  assert.throws(() => checkAccount({ ...account, key: "" }));
  assert.throws(() => checkAccount({ ...account, database: "wrong db" }));
  for (const v of ["", "too short", account.key])
    await assert.rejects(() => protectKey(account, v));
  const bytes = crypto.getRandomValues(new Uint8Array(50000));
  assert.equal(asBase64(bytes), Buffer.from(bytes).toString("base64"));
});
