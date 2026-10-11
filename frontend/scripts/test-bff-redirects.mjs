import assert from "node:assert/strict";
import { slashRedirect } from "../lib/upstreamRedirect.ts";

const upstream = "http://127.0.0.1:8000/api/profile?x=1";
assert.equal(slashRedirect(upstream, 307, "/api/profile/?x=1"), "http://127.0.0.1:8000/api/profile/?x=1");
assert.equal(slashRedirect("http://127.0.0.1:8000/api/profile/", 308, "/api/profile"), "http://127.0.0.1:8000/api/profile");
for (const location of ["http://example.test/api/profile/?x=1", "http://127.0.0.1:8001/api/profile/?x=1",
  "http://user:password@127.0.0.1:8000/api/profile/?x=1", "/api/profile/?x=2",
  "/api/profile/?x=1#fragment", "/api/auth/me?x=1", "/api/profile?x=1", "http://["]) {
  assert.equal(slashRedirect(upstream, 307, location), null);
}
assert.equal(slashRedirect(upstream, 302, "/api/profile/?x=1"), null);
assert.equal(slashRedirect(upstream, 307, null), null);
console.log("BFF slash redirects: same-origin replay and unsafe redirects rejected");
