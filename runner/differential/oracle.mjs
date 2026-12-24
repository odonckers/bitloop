import assert from "node:assert/strict"
import { mkdirSync, readFileSync, writeFileSync } from "node:fs"
import { Clock, Deferred, Effect, Exit, Layer, Random, Stream } from "effect"
import { ai } from "@opencode/ai/effect"
import { TestLLM } from "@opencode/ai/testing"
import { ChatCompletions } from "@opencode/ai/apis"
import { languageModel } from "../ai/test/lib/model"
import { SessionStep } from "./src/session/runner/step"
import { SessionRunnerRetry } from "./src/session/runner/retry"
import { SessionRunnerModel } from "./src/session/runner/model"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"
import { Permission } from "./src/permission"
import { Bus } from "./src/bus"
import { permissions } from "./permissions.mjs"
import { cases } from "./cases.mjs"

const sessionID = "ses_reference"
const agent = "build"
const clock = 1700000000000
const model = SessionRunnerModel.resolved(
  languageModel({
    id: "test-model",
    provider: "test",
    api: ChatCompletions.with({ baseURL: "https://provider.invalid/v1", metadataKey: "openai" }),
  }),
  {
    capabilities: { tools: true, input: ["text"], output: ["text"] },
    cost: [],
    limit: { context: 100000, output: 1000 },
  },
)
const metadataKey = model.model.api.metadataKey ?? model.model.provider

for (const { name, events, options, decision } of cases) {
  const { reject, lastStep = false, streamFailure, retryPolicy, ...opts } = options
  const assistantMessageID = "msg_" + name
  const request = ai.request({ model: model.model, prompt: "x" })
  const dir = process.env.OUT + "/" + name
  mkdirSync(dir)
  const rows = []
  const streamed = Deferred.makeUnsafe()
  const asked = Deferred.makeUnsafe()
  const bus = {
    subscribe: () => Stream.empty,
    publish: ({ type, durability, durable }, data) =>
      Effect.gen(function* () {
        rows.push(JSON.stringify({ publish: [{ type, durability, durable }, data] }))
        if (type === "session.step.streamed") yield* Deferred.succeed(streamed, undefined)
        if (type === "permission.asked") yield* Deferred.succeed(asked, data.id)
      }),
  }

  let firstFiber, snapshotReady
  const capture = () =>
    Effect.withFiber((fiber) => {
      firstFiber ??= fiber
      return name === "snap-pending" ? Effect.never : Effect.void
    })
  const interrupt = Effect.suspend(() => {
    snapshotReady = Boolean(firstFiber?.pollUnsafe())
    return Effect.interrupt
  })
  const response = opts.streamInterrupted
    ? Stream.fromIterable(events).pipe(
        Stream.concat(
          Stream.fromEffect(
            name === "snap-complete" ? Effect.andThen(Effect.yieldNow, interrupt) : interrupt,
          ),
        ),
      )
    : streamFailure
      ? TestLLM.failAfter(streamFailure, ...events)
      : events

  const toolResult =
    decision?.reply === "once" && !opts.streamInterrupted
      ? { content: [{ type: "text", text: readFileSync(process.env.HOME + "/value.js", "utf8") }] }
      : undefined

  const run = Effect.gen(function* () {
    const llm = yield* TestLLM.Test
    const permission = yield* Permission.Service
    const step = yield* SessionStep.make
    yield* llm.push(response)
    const policy = yield* SessionRunnerRetry.policy(sessionID)
    const rng = yield* Random.Random
    const fiberId = yield* Effect.fiberId
    const tape = {
      sessionID,
      assistantMessageID,
      agent,
      clock,
      fiberId,
      model: model.ref,
      cost: model.cost,
      lastStep,
      messages: request.messages,
      events,
      decision,
      toolResult,
      streamFailure,
      retryPolicy,
      ...opts,
    }
    const save = (file, data) => writeFileSync(dir + "/" + file, JSON.stringify(data, null, 2) + "\n")
    save("original.json", tape)

    const retry = (cause, error, retry) => {
      if (!retryPolicy) return Effect.succeed({ retry: false })
      const hook = (event) =>
        Effect.sync(() => {
          if (retryPolicy.hook) event.decision = retryPolicy.hook
        })
      return policy({ cause, error, retry, agent, model: model.ref, hook }).pipe(
        Effect.provideService(Random.Random, { ...rng, nextDoubleUnsafe: () => retryPolicy.random }),
      )
    }
    const executeTool = ({ call }) =>
      Effect.gen(function* () {
        yield* Deferred.await(streamed)
        const answer = Deferred.await(asked).pipe(
          Effect.flatMap((requestID) => permission.reply({ requestID, reply: decision.reply })),
        )
        yield* Effect.forkScoped(answer)
        yield* permission
          .assert(
            {
              id: decision.id,
              sessionID,
              agent,
              action: call.name,
              resources: [call.input.filePath],
              source: { type: "tool", messageID: assistantMessageID, id: call.id },
            },
            { aliases: {} },
          )
          .pipe(
            Effect.catchDefect((error) =>
              error instanceof Permission.DeclinedError ? Effect.fail(error) : Effect.die(error),
            ),
          )
        assert.equal(call.name, "read")
        assert.equal(call.input.filePath, "value.js")
        assert.ok(toolResult)
        return toolResult
      })
    const exit = yield* step
      .attempt({
        sessionID,
        assistantMessageID,
        agent,
        model,
        lastStep,
        retry,
        isLocationClosed: () => false,
        stopReason: () => Effect.void,
        recoverContinuation: !!opts.recoverContinuation,
        endsTurnTool: opts.endsTurnTool,
        recoverMedia: () => Effect.succeed(!!opts.recoverMedia),
        recoverOverflow: Effect.succeed(!!opts.recoverOverflow),
        recoverSignature: Effect.succeed(false),
        prepared: { request, options: {}, retry: () => Effect.void, executeTool },
      })
      .pipe(Effect.exit)
    save("input.json", { ...tape, metadataKey, snapshotReady })
    rows.push(JSON.stringify(Exit.isSuccess(exit) ? { outcome: exit.value } : { failure: exit.cause }))
    writeFileSync(dir + "/trace.jsonl", rows.join("\n") + "\n")
    assert.equal((yield* llm.requests()).length, 1)
  })
  const fixed = Object.create(Effect.runSync(Clock.Clock))
  fixed.currentTimeMillis = Effect.succeed(clock)
  await Effect.runPromise(
    run.pipe(
      Effect.scoped,
      Effect.provide(
        Layer.mergeAll(
          TestLLM.layer(),
          permissions(bus, agent),
          Layer.mock(Bus.Service)(bus),
          Layer.mock(Snapshot.Service)({ capture }),
          Layer.mock(ToolOutput.Service)({ truncate: (result) => Effect.succeed(result) }),
        ),
      ),
      Effect.provideService(Clock.Clock, fixed),
    ),
  )
}
