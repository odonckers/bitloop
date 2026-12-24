// Run from the pinned packages/core directory with Bun. See retry.md.
import { AIError } from "@opencode/ai/effect"
import { Clock, Duration, Effect, Random } from "effect"
import { make } from "./src/session/runner/retry.ts"

const sessionID = "ses_retry"
const assistantMessageID = "msg_reply"
const error = { type: "synthetic", message: 'test "é"\n', status: 503 }
const agent = "test"
const model = { id: "local", providerID: "test" }
const provider = (retryAfterMs) =>
  new AIError.Provider({ message: "busy", problem: "internal", retryAfterMs })
const network = (code, message = "offline") =>
  new AIError.Network({ code, message, transport: "http", operation: "request" })
const timeout = new AIError.Timeout({ message: "slow" })
const rate = new AIError.RateLimit({ message: "busy", retryAfterMs: 999999 })
const step = (reason = provider(), options = {}) => ({
  cause: new AIError({ reason }), error, agent, model, retry: true,
  now: 1000, random: 0.5, elapsed: 1, ...options,
})
const offline = network("ENOTFOUND")
const certificates = [
  "ERR_CERT_", "ERR_TLS_CERT_", "DEPTH_ZERO_SELF_SIGNED_CERT", "SELF_SIGNED_CERT_IN_CHAIN",
  "UNABLE_TO_VERIFY_LEAF_SIGNATURE", "UNABLE_TO_GET_ISSUER_CERT", "CERT_HAS_EXPIRED",
  "CERT_NOT_YET_VALID", "CERT_SIGNATURE_FAILURE", "CERT_REVOKED", "HOSTNAME_MISMATCH",
  "UNKNOWN_CA", "certificate verify failed", "self signed certificate", "self-signed certificate",
]
const cases = [
  certificates.map((text) => step(network("ENOTFOUND", "error: " + text.toLowerCase()),
    { hook: { retry: true, delay: 1 } })),
  [step(network("ECONNREFUSED", "other certificate")), step(network("enotfound")),
    step(new AIError.QuotaExceeded({ message: "busy", retryAfterMs: 99999 })),
    step(new AIError.Provider({ message: "ERR_CERT_", problem: "unknown" }))],
  [step(timeout, { retry: false }), step(timeout), step(timeout),
    step(timeout, { hook: { retry: true, delay: -0.5 } })],
  [...Array.from({ length: 10 }, () => step(provider(), { retry: false })),
    step(rate, { hook: { retry: true, delay: 0 } }), step(offline)],
  [step(offline, { now: 0 }), step(offline, { now: 3600000 }),
    step(offline, { now: 3600001 }), step(provider(9999999))],
  [step(rate, { hook: { retry: true, delay: 900001.1 } }),
    step(timeout, { hook: { retry: true, delay: NaN } }),
    step(timeout, { hook: { retry: true, delay: Infinity } })],
  ...Array.from({ length: 32 }, (_, i) => [
    step(provider(), { random: (i + 0.25) / 32, elapsed: i * 100 }),
    step(offline, { random: (i + 0.001) / 32 }),
  ]),
  [step(provider(3333)), step(rate), step(provider(1), { elapsed: 99999 })],
  Array.from({ length: 12 }, (_, i) => step(provider(), { random: [0, 0.123456789, 0.999999, 0.5][i % 4] })),
  [step(timeout), step(timeout), step(provider()), step(timeout), step(timeout), step(provider())],
  [step(offline), step(network("EAI_AGAIN")), step(network("ENETUNREACH")),
    step(network("EHOSTUNREACH")), step(network("ENETDOWN"), { random: 0.99 }),
    step(offline, { now: 3601000 }), step(offline, { now: 3601001 }), step(network("ECONNREFUSED"))],
  [step(network("err_tls_cert_altname_invalid")), step(network("OTHER", "self-signed certificate")),
    step(network("ENOTFOUND", "CERTIFICATE VERIFY FAILED")), step(offline, { retry: false }), step(offline)],
  [step(provider(), { retry: false, hook: { retry: true, delay: 1.25 } }),
    step(rate, { hook: { retry: false } }), step(provider(), { hook: { retry: true, delay: -1 } }),
    step(timeout, { hook: { retry: true, delay: 0 } }), step(rate, { hook: { retry: true, delay: null } })],
  [step(provider(), { random: 0.5000000001 }), step(provider(), { random: 0.500000001 })],
]
const inputs = []
const emit = (value) => console.log(JSON.stringify(value))
let now = 0
let random = 0
let elapsed = 0
const bus = {
  publish: (event, payload) => Effect.sync(() => {
    emit(event.type)
    emit(payload)
    now += elapsed
  }),
}
const program = Effect.gen(function* () {
  const live = yield* Clock.Clock
  const rng = yield* Random.Random
  yield* Effect.gen(function* () {
    for (const group of cases) {
      const runner = yield* make(bus, sessionID)
      for (const [index, item] of group.entries()) {
        now = item.now
        random = item.random
        elapsed = item.elapsed
        inputs.push(JSON.stringify({ reset: index === 0, sessionID, assistantMessageID, ...item }))
        const decision = yield* runner.decide({
          cause: item.cause, retry: item.retry, agent, model, error,
          hook: (event) => Effect.sync(() => {
            emit(event)
            if (item.hook) event.decision = item.hook
          }),
        })
        emit(decision)
        if (decision.retry) yield* runner.wait({ decision, assistantMessageID, error })
      }
    }
  }).pipe(
    Effect.provideService(Random.Random, { ...rng, nextDoubleUnsafe: () => random }),
    Effect.provideService(Clock.Clock, {
      ...live,
      currentTimeMillis: Effect.sync(() => now),
      currentTimeMillisUnsafe: () => now,
      sleep: (duration) => Effect.sync(() => emit(Duration.toMillis(duration))),
    }),
  )
})
await Effect.runPromise(program)
await Bun.write(Bun.argv[2], inputs.join("\n") + "\n")
