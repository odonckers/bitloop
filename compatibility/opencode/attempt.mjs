import assert from "node:assert/strict"
import { readFileSync, writeFileSync } from "node:fs"
import { execFileSync } from "node:child_process"
import { Clock, Deferred, Effect, Exit, Layer, Stream } from "effect"
import { ai, StreamEvent } from "@opencode/ai/effect"
import { TestLLM } from "@opencode/ai/testing"
import { ChatCompletions } from "@opencode/ai/apis"
import { languageModel } from "../ai/test/lib/model"
import { LayerNode } from "@opencode/util/effect/layer-node"
import { SessionStep } from "./src/session/runner/step"
import { SessionRunnerModel } from "./src/session/runner/model"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"
import { Permission } from "./src/permission"
import { Bus } from "./src/bus"
import { Agent } from "./src/agent"
import { Config } from "./src/config"
import { Location } from "./src/location"
import { Environment } from "./src/environment/index"
import { Flag } from "./src/flag"
import { Machines } from "./src/machine/machines"
import { SessionStore } from "./src/session/store"
import { PermissionSaved } from "./src/permission/saved"

const { CASE: name, HOME, OUT } = process.env
const repo = HOME + "/repo"
const file = repo + "/value.js"
const edit = { filePath: "value.js", oldString: "1", newString: "2" }
const cases = {
  read: ["Reading", "read", { filePath: "value.js" }],
  edit: ["Editing", "edit", edit],
  test: ["Testing", "bash", { command: "bun test.js" }],
  stop: ["Tests passed."],
  denied: ["Editing", "edit", { ...edit, oldString: "2", newString: "3" }],
  last: ["Reading", "read", { filePath: "value.js" }],
}
const [text, tool, input] = cases[name]
const sessionID = "ses_reference"
const assistantMessageID = "msg_" + name
const agent = "build"
const clock = 1700000000000
const lastStep = name === "last"
const decision = tool && !lastStep ? { id: "per_" + name, reply: name === "denied" ? "reject" : "once" } : undefined
const model = SessionRunnerModel.resolved(languageModel({
  id: "test-model", provider: "test",
  api: ChatCompletions.with({ baseURL: "https://provider.invalid/v1", metadataKey: "openai" }),
}), {
  capabilities: { tools: true, input: ["text"], output: ["text"] },
  cost: [], limit: { context: 100000, output: 1000 },
})
const prompt = name === "denied" ? "Change 2 to 3 in value.js." : "Read value.js, change 1 to 2 and run bun test.js."
const request = ai.request({ model: model.model, prompt })
const id = "text_" + name
const events = TestLLM.complete({
  reason: tool ? "tool-calls" : "stop",
  usage: { inputTokens: 15, outputTokens: 6, nonCachedInputTokens: 10,
    cacheReadInputTokens: 3, cacheWriteInputTokens: 2, reasoningTokens: 2 },
}, StreamEvent.textStart({ id }), StreamEvent.textDelta({ id, text: text.slice(0, 2) }),
StreamEvent.textDelta({ id, text: text.slice(2) }), StreamEvent.textEnd({ id }),
...(tool ? [StreamEvent.toolCall({ id: "call_" + name, name: tool, input })] : []))

const rows = []
const emit = row => rows.push(JSON.stringify(row))
const streamed = Deferred.makeUnsafe()
const asked = Deferred.makeUnsafe()
const bus = {
  subscribe: () => Stream.empty,
  publish: ({ type, durability, durable }, data) => Effect.gen(function* () {
    emit({ publish: [{ type, durability, durable }, data] })
    if (type === "session.step.streamed") yield* Deferred.succeed(streamed, undefined)
    if (type === "permission.asked") yield* Deferred.succeed(asked, data.id)
  }),
}
const permissions = LayerNode.compile(Permission.node, { replacements: [
  Bus.node.mock(bus),
  Config.node.mock({ entries: () => Effect.succeed([]) }),
  Environment.node.mock({ local: true, id: Environment.localID, caseInsensitive: false }),
  Location.node.mock({ directory: "/project", project: { id: "global" }, workspaceID: undefined }),
  Flag.node.mock({}),
  Machines.node.mock({}),
  Agent.node.mock({ resolve: () => Effect.succeed({ permissions: [{ action: "*", resource: "*", effect: "ask" }] }) }),
  SessionStore.node.mock({ get: () => Effect.succeed({ agent }) }),
  PermissionSaved.node.mock({ list: () => Effect.succeed([]) }),
] })

function execute(call) {
  assert.deepEqual(call.input, input)
  assert.equal(call.name, tool)
  if (tool === "read") return readFileSync(file, "utf8")
  if (tool === "edit") {
    const before = readFileSync(file, "utf8")
    assert.ok(before.includes(input.oldString))
    const after = before.replace(input.oldString, input.newString)
    writeFileSync(file, after)
    return readFileSync(file, "utf8")
  }
  assert.equal(tool, "bash")
  return execFileSync(process.execPath, ["test.js"], { cwd: repo, encoding: "utf8" })
}

let toolResult, stopReason
const run = Effect.gen(function* () {
  const llm = yield* TestLLM.Test
  const permission = yield* Permission.Service
  const step = yield* SessionStep.make
  yield* llm.push(events)
  const fiberId = yield* Effect.fiberId
  const exit = yield* step.attempt({
    sessionID, assistantMessageID, agent, model, lastStep,
    isLocationClosed: () => false,
    stopReason: value => Effect.sync(() => { stopReason = value }),
    retry: () => Effect.succeed({ retry: false }),
    recoverContinuation: true, recoverOverflow: Effect.succeed(false), recoverSignature: Effect.succeed(false),
    prepared: {
      request, options: {}, retry: () => Effect.void,
      executeTool: ({ call }) => Effect.gen(function* () {
        yield* Deferred.await(streamed)
        const answer = Deferred.await(asked).pipe(
          Effect.flatMap(requestID => permission.reply({ requestID, reply: decision.reply })),
        )
        yield* Effect.forkScoped(answer)
        yield* permission.assert({
          id: decision.id, sessionID, agent, action: call.name,
          resources: [call.input.filePath ?? call.input.command],
          source: { type: "tool", messageID: assistantMessageID, id: call.id },
        }, { aliases: {} }).pipe(Effect.catchDefect(error =>
          error instanceof Permission.DeclinedError ? Effect.fail(error) : Effect.die(error)))
        toolResult = { content: [{ type: "text", text: execute(call) }] }
        return toolResult
      }),
    },
  }).pipe(Effect.exit)
  emit(Exit.isSuccess(exit) ? { outcome: exit.value } : { failure: exit.cause })
  const requests = yield* llm.requests()
  assert.equal(requests.length, 1)
  const tape = { sessionID, assistantMessageID, agent, clock, fiberId, model: model.ref, cost: model.cost,
    lastStep, messages: requests[0].messages, events, decision, toolResult }
  writeFileSync(OUT + "/input.json", JSON.stringify(tape, null, 2) + "\n")
  writeFileSync(OUT + "/trace.jsonl", rows.join("\n") + "\n")
  assert.equal(stopReason, name === "denied" ? "user" : undefined)
})
const fixed = Object.create(Effect.runSync(Clock.Clock))
fixed.currentTimeMillis = Effect.succeed(clock)
await Effect.runPromise(run.pipe(Effect.scoped, Effect.provide(Layer.mergeAll(
  TestLLM.layer(), permissions, Layer.mock(Bus.Service)(bus),
  Layer.mock(Snapshot.Service)({ capture: () => Effect.succeed(undefined) }),
  Layer.mock(ToolOutput.Service)({ truncate: result => Effect.succeed(result) }),
)), Effect.provideService(Clock.Clock, fixed)))
