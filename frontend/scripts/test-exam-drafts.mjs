/** 按用户/任务隔离、草稿TTL、登出清理与存储故障回归。 */
import assert from "node:assert/strict";
import { examKey } from "../lib/examKey.ts";
import { clearExamDrafts, examDraftKey, readExamDraft, removeExamDraft, saveExamDraft } from "../lib/examDrafts.ts";
const cryptoDescriptor = Object.getOwnPropertyDescriptor(globalThis, "crypto");
const nativeCrypto = globalThis.crypto;
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
try {
  // HTTPS/localhost 使用原生 UUID；内网 HTTP 只有 getRandomValues。
  let nativeCalls = 0;
  Object.defineProperty(globalThis, "crypto", { configurable: true, value: {
    randomUUID() { nativeCalls++; return nativeCrypto.randomUUID(); },
    getRandomValues() { throw Error("native UUID should be preferred"); },
  } });
  assert.match(examKey(), uuidPattern);
  assert.equal(nativeCalls, 1);
  Object.defineProperty(globalThis, "crypto", { configurable: true, value: {
    getRandomValues: nativeCrypto.getRandomValues.bind(nativeCrypto),
  } });
  const keys = Array.from({ length: 1000 }, () => examKey());
  for (const key of keys) {
    assert.match(key, uuidPattern);
    assert.ok(key.length >= 8 && key.length <= 100, "API idempotency/submission key constraints");
  }
  assert.equal(new Set(keys).size, keys.length);
} finally {
  Object.defineProperty(globalThis, "crypto", cryptoDescriptor);
}
const items = {};
globalThis.sessionStorage = {
  getItem: key => items[key] ?? null,
  setItem: (key, value) => { items[key] = value; },
  removeItem: key => { delete items[key]; },
};
// Storage 在浏览器支持枚举自身键；替身以 Proxy 提供同样语义。
globalThis.sessionStorage = new Proxy(globalThis.sessionStorage, {
  ownKeys: () => Object.keys(items),
  getOwnPropertyDescriptor: () => ({ enumerable: true, configurable: true }),
});
const a = examDraftKey("a", 1, "q1", "1");
const b = examDraftKey("b", 1, "q1", "1");
const body = { submission_id: "retry-same-key", question_id: "q1", answer: "A", reasoning: "草稿" };
saveExamDraft(a, body);
assert.deepEqual(readExamDraft(a), body);
assert.equal(readExamDraft(b), null);
assert.equal(readExamDraft(examDraftKey("a", 2, "q1", "1")), null);
assert.equal(readExamDraft(examDraftKey("a", 1, "q1", "2")), null);
items[a] = JSON.stringify({ at: Date.now() - 86_400_001, data: body });
assert.equal(readExamDraft(a), null);
saveExamDraft(a, body);
removeExamDraft(a);
assert.equal(readExamDraft(a), null);
saveExamDraft(a, body);
saveExamDraft(b, body);
items.other = "keep";
clearExamDrafts();
assert.equal(items.other, "keep");
assert.equal(readExamDraft(a), null);
assert.equal(readExamDraft(b), null);
globalThis.sessionStorage = { getItem() { throw Error("unavailable"); }, setItem() { throw Error("full"); }, removeItem() { throw Error("unavailable"); } };
assert.doesNotThrow(() => saveExamDraft(a, body));
assert.equal(readExamDraft(a), null);
assert.doesNotThrow(clearExamDrafts);
console.log("exam drafts: HTTP/HTTPS keys, isolation, retry key, TTL, logout and storage failure passed");
await import("./test-exam-interactions.mjs");
