// Run with Bun from the pinned fork's packages/core. This drives the real
// attempt and retry effects. No session database, shell tools or provider.
import { strict as assert } from "node:assert"
import { spawnSync } from "node:child_process"
import { AI, AIError } from "@opencode/ai/effect"
import { Bus } from "./src/bus"
import { SessionStep } from "./src/session/runner/step"
import { SessionRunnerRetry } from "./src/session/runner/retry"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"
import { Clock, Effect, Exit, Random, Stream } from "effect"

const id = "fragment"
const text = [{ type: "text-start", id }, { type: "text-delta", id, text: "a" }]
const call = { type: "tool-call", id: "call", name: "read", input: { path: "a" } }
const start = { type: "tool-input-start", id: call.id, name: call.name }
const partial = [start, { ...start, type: "tool-input-delta", text: '{"arg":' }]
const finish = (reason) => ({ type: "finish", reason })
const limited = new AIError.RateLimit({ message: "slow", retryAfterMs: 3333 })
const overflow = new AIError.ContextOverflow({ message: "full" })
const busy = new AIError.Provider({ message: "busy", problem: "internal" })
const recover = new AIError.Network({ message: "offline", transport: "http", operation: "read", recovery: "retry-full" })
const hosted = { ...call, providerExecuted: true, native: { test: { call: 1 } } }
const native = { test: { a: 1, b: "old" }, other: { drop: true } }
const malformed = {...start, type:"tool-input-error", raw:"{"}
const cases = {
  "filter then error": {events:[finish("content-filter")],reason:busy,retryPolicy:{random:0.5}},
  "filter then rate limit after output": {events:[...text,finish("content-filter")],reason:limited,retryPolicy:{random:0}},
  "filter then interrupt": {events:[finish("content-filter")],streamInterrupted:true,retryPolicy:{random:0.5}},
  "malformed then local": {events:[malformed,call,finish("tool-calls")]},
  "malformed then local end": {events:[start,malformed,call,finish("stop")]},
  "malformed then hosted": {events:[malformed,hosted,finish("tool-calls")]},
  "step markers": {events:[{type:"step-start",index:0},...text,{type:"step-finish",index:0,reason:"stop"},finish("stop")]},
  "only markers": {events:[{type:"step-start",index:0},{type:"step-finish",index:0,reason:"stop"}]},
  "content filter error": {reason:new AIError.ContentFilter({message:"blocked"}),retryPolicy:{random:0.375}},
  "quota": {reason:new AIError.QuotaExceeded({message:"quota"}),retryPolicy:{random:0.375}},
  "invalid request": {reason:new AIError.InvalidRequest({message:"bad"}),retryPolicy:{random:0.375}},
  "metadata": {reason:new AIError.Provider({message:"overloaded",problem:"internal",body:"temporary",http:{url:"https://provider.invalid/v1",status:503,headers:{"x-should-retry":"false"}}}),retryPolicy:{random:0.375}},
  "network offline": {reason:new AIError.Network({message:"offline",transport:"http",operation:"read",code:"ENOTFOUND"}),retryPolicy:{random:0.375}},
  "network interrupted": {events:text,reason:new AIError.Network({message:"disconnected",transport:"http",operation:"read",delivery:"rejected"}),retryPolicy:{random:0.375}},
  "network rejected": {reason:new AIError.Network({message:"rejected",transport:"http",operation:"request",delivery:"rejected"}),retryPolicy:{random:0.375}},
  "transport timeout": { reason: new AIError.Timeout({message:"x"}), retryPolicy:{random:0.375} },
  "poll timeout": { reason: new AIError.Timeout({message:"x", scope:"poll"}), retryPolicy:{random:0.375} },
  "whitespace": { events: [text[0], {...text[1], text:"\u00a0"}, finish("stop")] },
  "all whitespace": { events: [text[0], {...text[1], text:"\t\v\f\r\n \u00a0\u1680\u2000\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"}, finish("stop")] },
  "zero width": { events: [text[0], {...text[1], text:"\u200b"}, finish("stop")] },
  "unicode input": { events:[start, {...partial[1],text:"Ω🚦"},finish("length")] },
  "long input": { events:[start, {...partial[1],text:"x".repeat(2049)},finish("length")] },
  "native text": { events:[{...text[0],native}, {...text[1],native:{test:{b:2,c:1}}}, {type:"text-end",id,native:{test:{d:3}}}, {...finish("stop"),native}] },
  "native reasoning": { events:[{type:"reasoning-start",id,native}, {type:"reasoning-delta",id,text:"x",native:{test:{b:2}}}, {...finish("content-filter"),native}] },
  "hosted JSON": { events: [{...call, providerExecuted:true}, {...call, type:"tool-result",result:{type:"json",value:"no"}}, finish("stop")] },
  "native hosted JSON": { events: [hosted, {...hosted, type:"tool-result",result:{type:"json",value:"no"},native}, finish("stop")] },
  "native hosted error": { events: [hosted, {...hosted, type:"tool-result",result:{type:"error",value:"no"},native}, finish("stop")] },
  "pending snapshot": { streamInterrupted:true, snapshotReady:false },
  "completed snapshot": { streamInterrupted:true, snapshotReady:true },
  "empty stop": { events: [finish("stop")] },
  "output limit": { events: [...text, finish("length")] },
  "trailing batch": { events: [...text, ...["b", "c"].map(t => ({ ...text[1], text: t })), finish("stop")] },
  "reasoning only": { events: [{type:"reasoning-start", id}, {type:"reasoning-delta", id, text:"x"}, finish("stop")] },
  "unknown finish": { events: [finish("unknown")] },
  "content filter": { events: [...text, finish("content-filter")] },
  "duplicate start": { events: [...partial, start] },
  "incomplete arguments": { events: [...partial, finish("length")] },
  "malformed arguments": { events: [{ ...start, type: "tool-input-error", raw: "bad" }, finish("stop")] },
  "duplicate tool call": { events: [call, call] },
  "hosted missing": { events: [{ ...call, providerExecuted: true }, finish("tool-calls")] },
  "end tool": { events: [call, finish("tool-calls")], endsTurnTool: "read" },
  "provider failure": { reason: busy },
  "provider retry": { reason: busy, retryPolicy: { random: 0.5 } },
  "rate limit floor": { reason: limited, retryPolicy: { random: 0 } },
  "rate limit after output": { events: text, reason: limited, retryPolicy: { random: 0.2 } },
  "veto": { reason: busy, retryPolicy: { random: 0.25, hook: { retry: false } } },
  "context overflow": { reason: overflow },
  "compaction": { reason: overflow, recoverOverflow: true },
  "overflow after output": { events: text, reason: overflow, recoverOverflow: true },
  "continuation failure": { reason: recover },
  "stream interrupt": { events: text, streamInterrupted: true },
}

const model = { ref: { id: "fixture", providerID: "test" }, model: { api: {}, provider: "test" }, cost: [] }
const sessionID = "ses_step"
const assistantMessageID = "msg_step"
const agent = "build"

for (const [name, test] of Object.entries(cases)) {
  const { events = [], reason, streamInterrupted, recoverOverflow, retryPolicy, endsTurnTool } = test
  const rows = []
  const bus = {
    publish: ({ type, durability, durable }, data) => Effect.sync(() => {
      rows.push(JSON.stringify({ publish: [{ type, durability, durable }, data] }))
    }),
  }
  let snapshotDone = false, snapshotReady
  let stream = Stream.fromArray(events)
  const streamFailure = reason && new AIError({ reason })
  if (streamFailure) stream = Stream.concat(stream, Stream.fail(streamFailure))
  if (test.snapshotReady) stream = Stream.drain(Stream.fromEffect(Effect.yieldNow))
  if (streamInterrupted) stream = Stream.concat(stream, Stream.fromEffect(Effect.suspend(() => { snapshotReady = snapshotDone; return Effect.interrupt })))
  let toolResult
  let fiberId
  const program = Effect.gen(function* () {
    fiberId = yield* Effect.fiberId
    const attempts = yield* SessionStep.make
    const retry = yield* SessionRunnerRetry.make(bus, sessionID)
    return yield* attempts.attempt({
      sessionID, assistantMessageID, agent, model, endsTurnTool,
      isLocationClosed: () => false,
      prepared: {
        request: { model: model.model }, options: {},
        executeTool: () => Effect.sync(() => toolResult = { content: [{ type: "text", text: "OK" }] }),
      },
      retry: (cause, error, proposed) => retryPolicy ? retry.decide({
        cause, error, agent, model: model.ref, retry: proposed,
        hook: event => Effect.sync(() => {
          if (retryPolicy.hook) event.decision = retryPolicy.hook
        }),
      }) : Effect.succeed({ retry: false }),
      recoverOverflow: Effect.succeed(!!recoverOverflow), recoverContinuation: true,
      recoverSignature: Effect.succeed(false),
    })
  })
  const clock = Object.create(Effect.runSync(Clock.Clock))
  clock.currentTimeMillis = Effect.succeed(0)
  const rng = Object.create(Effect.runSync(Random.Random))
  rng.nextDoubleUnsafe = () => retryPolicy?.random ?? 0.5
  const exit = await Effect.runPromiseExit(program.pipe(
    Effect.provideService(Clock.Clock, clock),
    Effect.provideService(Random.Random, rng),
    Effect.provideService(Bus.Service, bus),
    Effect.provideService(Snapshot.Service, { capture: () => test.snapshotReady === false ? Effect.never : Effect.sync(() => { snapshotDone = true }) }),
    Effect.provideService(ToolOutput.Service, { truncate: x => Effect.succeed(x) }),
    Effect.provideService(AI.Service, { stream: () => stream }),
  ))
  rows.push(JSON.stringify(Exit.isSuccess(exit) ? { outcome: exit.value } : { failure: exit.cause }))
  const input = JSON.stringify({
    sessionID, assistantMessageID, agent, model: model.ref, metadataKey:model.model.api.metadataKey ?? model.model.provider, clock: 0, cost: [], fiberId,
    events, streamFailure, streamInterrupted, snapshotReady, recoverContinuation: true, recoverOverflow,
    retryPolicy, endsTurnTool, toolResult,
  })
  const result = spawnSync(process.env.RUNNER, [], { input, env: {}, timeout: 10000 })
  assert.equal(result.status, 0, name + " " + result.stderr.toString())
  const expected = Buffer.from(rows.join("\n") + "\n")
  if (!result.stdout.equals(expected)) {
    console.error(name, result.stdout.toString(), expected.toString())
    process.exit(1)
  }
  console.log(name, expected.length)
}
