const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {test} = require("node:test");
const {runInNewContext} = require("node:vm");

const script = readFileSync(require.resolve("../static/js/pin-receipt.js"), "utf8");

function receipt(text, writeText) {
  const pin = {textContent: text};
  const status = {hidden: true};
  const button = {hidden: true, textContent: "Copiar PIN"};
  const listeners = {};
  const on = (name, handle) => { listeners[name] = handle; };
  button.addEventListener = on;
  const elements = {"issued-pin": pin, "copy-pin": button, "pin-copy-status": status};
  runInNewContext(script, {
    document: {getElementById: id => elements[id]},
    window: {addEventListener: on, getSelection: () => null},
    navigator: {clipboard: writeText && {writeText}},
  });
  return {pin, status, button, ...listeners};
}

test("copies all six digits, including leading zeroes, and clears the receipt on exit", async () => {
  const writes = [];
  const page = receipt("000172", async value => writes.push(value));
  assert.equal(page.button.hidden, false);
  await page.click();
  assert.deepEqual(writes, ["000172"]);
  assert.equal(page.button.textContent, "PIN copiado");
  page.pagehide();
  assert.equal(page.button.hidden, true);
  assert.equal(page.pin.textContent, "••••••");
});

test("never writes an empty, incomplete or masked PIN or reports success for it", async () => {
  const writes = [];
  for (const text of ["", "12345", "••••••"]) {
    const page = receipt("000172", async value => writes.push(value));
    page.pin.textContent = text;
    await page.click();
    assert.notEqual(page.button.textContent, "PIN copiado");
    assert.equal(page.status.hidden, false);
  }
  assert.deepEqual(writes, []);
});

test("offers manual copying when clipboard access is missing or denied", async () => {
  const unsupported = receipt("000172");
  assert.equal(unsupported.button.hidden, true);
  assert.match(unsupported.status.textContent, /Selecciona/);
  const denied = receipt("000172", async () => { throw new Error("Denied"); });
  await denied.click();
  assert.notEqual(denied.button.textContent, "PIN copiado");
  assert.match(denied.status.textContent, /Selecciona/);
  assert.equal(denied.pin.textContent, "000172");
});
