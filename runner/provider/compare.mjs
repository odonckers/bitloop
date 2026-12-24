// Test only. Run inside packages/core at the pin in README.md.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { AI, AIError, StreamEvent } from "@opencode/ai/effect"
import { TestLLM } from "@opencode/ai/testing"
import { Clock, Context, Effect, Exit, Option, Stream } from "effect"
import { Bus } from "./src/bus"
import { SessionStep } from "./src/session/runner/step"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"

assert.equal(execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim(),
  "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac")
const [binary, reference] = process.argv.slice(2)
const requests = readFileSync(reference + "/approved.jsonl", "utf8").split("\n")
  .filter(row => row.startsWith('{"request":')).map(row => {
    const { request } = JSON.parse(row)
    assert.equal(JSON.stringify({ request }), row)
    return request
  })
assert.equal(requests.length, 4)
const { events: stop, fiberId: recordedFiber, ...base } = JSON.parse(readFileSync(reference + "/stop/input.json"))
const options = { webSocket: { session: "offline", idleTimeout: false } }
const marker = Context.Service("test/provider")
const limited = new AIError({ reason: new AIError.RateLimit({ message: "slow", retryAfterMs: 3333 }) })
const prefix = [StreamEvent.textStart({ id: "t" }), StreamEvent.textDelta({ id: "t", text: "a\nβ" })]
const cases = [
  ["recorded stop", stop],
  ["post finish", [...TestLLM.text("hi", "t"), ...TestLLM.text("late", "tail").slice(0, 3)], options],
  ["failure", TestLLM.failAfter(limited), {}],
  ["partial failure", TestLLM.failAfter(limited, ...prefix), options],
  ["failure after finish", TestLLM.failAfter(limited, ...TestLLM.text("done", "t")), options],
  ["empty EOF", []],
  ["partial EOF", prefix, {}],
  ["native key", [{...prefix[0],native:{openai:{source:"real"} , fake:{source:"wrong"}}},prefix[1],{type:"finish",reason:"stop"}]],
  ["interrupt before snapshot", Stream.fromEffect(Effect.interrupt)],
  ["interrupt after snapshot", Stream.fromEffect(Effect.yieldNow.pipe(Effect.andThen(Effect.interrupt)))],
  ["interrupt", Stream.concat(Stream.fromIterable(prefix), Stream.fromEffect(Effect.interrupt))],
]

for (const [index, [name, response, opts]] of cases.entries()) {
  const request = requests[(index + 3) % requests.length]
  const contextId = opts ? 7 : null
  const args = [request, opts ?? null, contextId].map(value => JSON.stringify(value))
  const child = Bun.spawn([binary, JSON.stringify({ request, options: opts }), args[2], JSON.stringify(base)], {
    stdin: "pipe", stdout: "pipe", stderr: "inherit", env: {},
  })
  try {
    const reader = child.stdout.getReader()
    const expected = Buffer.from(args.join("\n") + "\n")
    let received = Buffer.alloc(0)
    while (received.length < expected.length) {
      const next = await reader.read()
      assert.ok(!next.done, name)
      received = Buffer.concat([received, next.value])
    }
    assert.ok(received.equals(expected), name + " request, options or context")
    const [rawRequest, rawOptions, rawContext] = received.toString().split("\n")
    const context = rawContext === "null" ? undefined : Context.make(marker, JSON.parse(rawContext))
    const rows = []
    const events = []
    let snapshotReady = false
    let observed
    let streamExit
    let fiberId
    const bus = {
      publish: ({ type, durability, durable }, data) => Effect.sync(() => {
        rows.push(JSON.stringify({ publish: [{ type, durability, durable }, data] }))
      }),
    }
    const program = Effect.gen(function* () {
      const test = yield* TestLLM.Test
      const ai = yield* AI.Service
      fiberId = yield* Effect.fiberId
      yield* test.serve(observed => {
        assert.equal(JSON.stringify(observed), rawRequest)
        return response
      })
      const stream = (actual, options) => {
        assert.equal(JSON.stringify(actual), rawRequest)
        assert.equal(JSON.stringify(options ?? null), rawOptions)
        return ai.stream(actual, options).pipe(
          Stream.tap(event => Effect.gen(function* () {
            const provided = yield* Effect.serviceOption(marker)
            assert.equal(JSON.stringify(Option.getOrNull(provided)), rawContext)
            const raw = JSON.stringify(event)
            events.push(raw)
            child.stdin.write(raw + "\n")
            child.stdin.flush()
          })),
          Stream.onExit(exit => Effect.sync(() => { streamExit = exit; observed = snapshotReady })),
        )
      }
      const step = yield* SessionStep.make.pipe(Effect.provideService(AI.Service, { ...ai, stream }))
      return yield* step.attempt({
        ...base,
        model: { ref: base.model, model: request.model, cost: base.cost },
        isLocationClosed: () => false,
        prepared: { request: JSON.parse(rawRequest), options: JSON.parse(rawOptions) ?? undefined, context },
        retry: () => Effect.succeed({ retry: false }),
        recoverOverflow: Effect.succeed(false),
        recoverSignature: Effect.succeed(false),
      })
    })
    const clock = Object.create(Effect.runSync(Clock.Clock))
    clock.currentTimeMillis = Effect.succeed(base.clock)
    const exit = await Effect.runPromiseExit(program.pipe(
      Effect.provide(TestLLM.layer()),
      Effect.provideService(Bus.Service, bus),
      Effect.provideService(Snapshot.Service, { capture: () => name === "interrupt before snapshot" ? Effect.never : Effect.sync(() => { snapshotReady = true }) }),
      Effect.provideService(ToolOutput.Service, { truncate: x => Effect.succeed(x) }),
      Effect.provideService(Clock.Clock, clock),
    ))
    assert.ok(streamExit, JSON.stringify(exit))
    let terminal = ""
    if (Exit.hasInterrupts(streamExit)) {
      assert.ok(Exit.hasInterrupts(exit))
      assert.equal(streamExit.cause.reasons[0].fiberId, fiberId)
      terminal = JSON.stringify(fiberId)
    } else if (Exit.isFailure(streamExit)) {
      const error = Option.getOrThrow(Exit.findErrorOption(streamExit))
      terminal = JSON.stringify(error)
    }
    if (terminal) child.stdin.write(terminal + "\n")
    if (Exit.hasInterrupts(streamExit)) child.stdin.write(JSON.stringify(observed) + "\n")
    child.stdin.end()
    rows.push(JSON.stringify(Exit.isSuccess(exit) ? { outcome: exit.value } : { failure: exit.cause }))
    const trace = Buffer.from(rows.join("\n") + "\n")
    if (index === 0) assert.ok(trace.equals(readFileSync(reference + "/stop/trace.jsonl")))
    const chunks = []
    while (true) {
      const next = await reader.read()
      if (next.done) break
      chunks.push(next.value)
    }
    assert.equal(await child.exited, 0, name)
    const actual = Buffer.concat(chunks)
    const want = Buffer.concat([Buffer.from("[" + events.join(",") + "]\n" + terminal + "\n"), trace])
    assert.equal(actual.toString(), want.toString(), name)
    assert.ok(actual.equals(want))
    console.log(name, events.length, actual.length)
  } finally {
    if (child.exitCode === null) child.kill()
  }
}
