// Execute from packages/core in the pinned OpenCode artifact. No provider or network.
import { AIError } from "@opencode/ai/effect"
import { toSessionError } from "./src/session/to-session-error"
import { strict as assert } from "node:assert"
import { spawnSync } from "node:child_process"

const url = "https://API.Example.test:443/path?query=x"
const http = (status, hint) => ({ status, headers: hint ? { "x-should-retry": hint } : {}, url })
let count = 0
function probe(tag, fields = {}) {
  const reason = new AIError[tag]({ message: 'limit "x"\n→', ...fields })
  const error = new AIError({ reason })
  const input = JSON.stringify(error)
  const expected = JSON.stringify(toSessionError(error)) + "\n" + error.isRetryable + "\n"
  if (process.env.CLASSIFIER) {
    const child = spawnSync(process.env.CLASSIFIER, [input])
    assert.equal(child.status, 0, input + "\n" + child.stderr)
    assert.deepEqual(child.stdout, Buffer.from(expected), input + "\n" + child.stdout + "expected " + expected)
  } else console.log(input, expected)
  count++
}

const network = { transport: "http", operation: "request" }
const reasons = {
  RateLimit: { retryAfterMs: 0 }, QuotaExceeded: { retryAfterMs: 234 },
  ContextOverflow: {}, PayloadTooLarge: {}, MediaLimit: {}, InvalidReasoning: {},
  InvalidRequest: { parameter: "test" }, Authentication: {}, ContentFilter: {},
  Provider: { problem: "internal", retryAfterMs: 4500 }, InvalidOutput: {},
  Timeout: { scope: "chunk", timeoutMs: 100 }, Network: network,
  Unsupported: { operation: "generate" }, ProviderConfiguration: { provider: "test" },
  Incomplete: { finish: { reason: "stop" } }, JobIncomplete: { jobId: "job", state: "running" },
}
for (const [tag, fields] of Object.entries(reasons)) {
  probe(tag, fields)
  for (const status of [200, 399, 400, 429, 503]) {
    for (const hint of ["true", "false", "TRUE"]) probe(tag, { ...fields, http: http(status, hint), body: '{"detail":"busy"}' })
  }
}
for (const scope of [undefined, "headers", "chunk", "total", "poll"]) {
  probe("Timeout", { scope })
  probe("Timeout", { scope, http: http(408, "true") })
}
for (const problem of ["unknown", "incomplete-stream"]) probe("Provider", { problem })
for (const reason of ["length", "content-filter", "tool-calls", "unknown", "error"]) probe("Incomplete", { finish: { reason } })
for (const operation of ["request", "read", "write"]) {
  for (const delivery of [undefined, "not-sent", "rejected", "ambiguous", "accepted"]) {
    probe("Network", { transport: "websocket", operation, delivery })
  }
}
for (const code of ["ENOTFOUND","EAI_AGAIN","ENETUNREACH","EHOSTUNREACH","ENETDOWN","ECONNREFUSED","ERR_TLS_CERT_ALTNAME_INVALID","UNKNOWN_CA"]) {
  for (const address of [url, undefined, "invalid", "wss://socket.example.test:8080", "https://[2001:db8::1]:443", "http://127.0.0.1:1234"]) {
    probe("Network", { ...network, code, url: address })
  }
}
for (const message of ["Self-signed certificate", "certificate VERIFY failed", "self signed certificate"]) probe("Network", { ...network, message })
for (const body of ["FreeLimitGoActiveError","FreeUsageLimitError","BudgetLimitError",'BudgetLimitError "coverage" : "models"',"GoUsageLimitError",'GoUsageLimitError "limitName": "weekly"']) {
  probe("QuotaExceeded", { body, http: http(429, "true"), retryAfterMs: 500 })
}
for (const reason of ["paused","unknown","lapsed"]) {
  for (const workspace of ["wrk_x","org_a-b","other","wrk_"]) probe("Authentication", { http: http(403), body: JSON.stringify({metadata:{reason,workspace}}) })
}
for (const body of ["subscription_sharing_user_not_eligible","subscription_sharing_usage_limit_exceeded",
  "subscription_sharing_workplace_individual_usage_limit_exceeded","subscription_sharing_usage_unavailable",
  "subscription_sharing_unsupported_capability","subscription_sharing_route_not_supported","subscription_sharing_invalid_user",
  "subscription_sharing_user_unavailable","chatpass_v2_scope_not_authorized","chatpass_v2_invalid_authorization_context",""]) {
  probe("InvalidRequest", { body })
}
console.log(count, process.env.CLASSIFIER ? "byte comparisons passed" : "reference cases")
