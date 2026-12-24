// Run from packages/core via stdin. See README.md for pins and adapter boundaries.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { Cause, Effect, Exit, Layer } from "effect"
import { LayerNode } from "@opencode/util/effect/layer-node"
import { PluginHooks } from "./src/plugin/hooks"
import { App } from "./src/app"
import { SessionModelRequest } from "./src/session/model-request"
import { SessionModelTransport } from "./src/session/model-transport"
import { SessionRunnerModel } from "./src/session/runner/model"
import { languageModel } from "../ai/test/lib/model"
import { ChatCompletions } from "@opencode/ai/apis"
import { Message, ToolDefinition, ToolResultPart } from "@opencode/ai/effect"
import { SessionStep } from "./src/session/runner/step"
import { TestLLM } from "@opencode/ai/testing"
import { Bus } from "./src/bus"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"
import { Tool } from "./src/tool"
import { Permission } from "./src/permission"
import { QuestionTool } from "./src/tool/plugin/question"

const json = JSON.stringify
const record = (op, args, result) => console.log(json([op, ...args, json(result)]))
const tape = name => JSON.parse(readFileSync(process.env.TAPES + "/" + name + "/input.json"))
const definition = name => new ToolDefinition({
  name, description: "", inputSchema: { type: "object" },
})
const run = Effect.gen(function* () {
  const service = yield* SessionModelRequest.Service
  const llm = yield* TestLLM.Test
  const step = yield* SessionStep.make
  let attempts = 0
  for (const name of ["read", "edit", "test", "stop", "denied", "last"]) {
    const { sessionID, assistantMessageID, agent, model: ref, messages, events, toolResult, lastStep } = tape(name)
    const model = SessionRunnerModel.resolved(languageModel({
      id: ref.id, provider: ref.providerID,
      api: ChatCompletions.with({ baseURL: "https://provider.invalid/v1", metadataKey: "openai" }),
    }), {
      capabilities: { tools: true, input: ["text"], output: ["text"] },
      cost: [], limit: { context: 100000, output: 1000 },
    })
    const call = events.find(event => event.type === "tool-call")
    const definitions = call ? [definition(call.name)] : []
    const session = { id: sessionID, projectID: "global" }
    let received, outcome
    const tools = {
      definitions,
      execute({ progress, cancel, ...input }) {
        received = { ...input, definitions: Array.from(input.definitions) }
        return outcome
      },
    }
    const input = { session, agent, model, tools, system: [], messages }
    const prepare = function* (kind, data) {
      const prepared = yield* service[kind](data)
      const { event, request, options } = prepared
      record("prepare", [kind, json(data)], { event, request, options })
      return prepared
    }
    const prepared = yield* prepare("primary", input)
    outcome = toolResult ? Effect.succeed(toolResult) : Effect.die(new Permission.DeclinedError())
    yield* llm.push(events)
    const result = yield* Effect.exit(step.attempt({
      sessionID, assistantMessageID, agent, model, prepared, lastStep,
      isLocationClosed: () => false, retry: () => Effect.succeed({ retry: false }),
      recoverContinuation: true, recoverOverflow: Effect.succeed(false), recoverSignature: Effect.succeed(false),
    }))
    const requests = yield* llm.requests()
    assert.equal(requests.length, ++attempts)
    assert.equal(json(requests.at(-1)), json(prepared.request))
    assert.equal(Exit.hasInterrupts(result), name === "denied")
    if (name !== "denied") assert.ok(Exit.isSuccess(result))
    assert.equal(received !== undefined, !!call && !lastStep)
    if (call && !lastStep) {
      const args = { sessionID, agent, messageID: assistantMessageID, call }
      record("toolRequest", [json(args), json(definitions)], received)
      const effects = [outcome]
      if (name === "read") {
        const error = new Tool.Error({ message: "oops" })
        effects.push(Effect.fail(error), Effect.failCause(Cause.combine(
          Cause.fail(error), Cause.combine(Cause.die(new Permission.CancelledError()), Cause.die(new Permission.DeclinedError())),
        )))
        for (const failure of [new Permission.DeclinedError(), new Permission.CancelledError(), new QuestionTool.CancelledError()]) {
          effects.push(Effect.die(failure), Effect.fail(new Tool.Error({ message: "oops", error: failure })))
        }
      }
      for (outcome of effects) {
        const before = yield* Effect.exit(outcome)
        const after = yield* Effect.exit(prepared.executeTool(args))
        assert.ok(Exit.isExit(after))
        record("executeTool", [json(before)], after)
      }
    }
    if (toolResult) {
      const { id, name } = call
      for (const result of [
        { type: "text", value: toolResult.content[0].text },
        { type: "content", value: toolResult.content },
      ]) {
        yield* prepare("primary", { ...input, messages: [
          ...messages,
          { ...Message.make({ role: "assistant", id: assistantMessageID, content: [call] }), metadata: { a: 1 } },
          Message.make({ role: "tool", content: [ToolResultPart.make({ id, name, result })] }),
        ] })
      }
    }
    if (name !== "stop") continue
    for (const names of [[], ["edit"], ["edit", "write", "shell"]]) {
      const tools = { ...input.tools, definitions: names.map(definition) }
      for (const override of ["", "override", "é 🌊\n\"quoted\""]) {
        const initial = override ? [{ key: "first", text: "A" }, { key: "second", text: "B" }] : []
        const { system } = SessionModelRequest.baseTranscript({
          model, messages: [], agent: { system: override }, tools, initial,
        })
        record("baseSystem", [override, json(tools.definitions), json(initial)], system)
        const history = [{ id: "msg_user", ...messages[0], metadata: { a: 5 } },
          { role: "assistant", content: [{ type: "text", text: "Yes.\n" }] }]
        for (const kind of ["primary", "generate", "compaction", "title"]) {
          yield* prepare(kind, {
            ...input, tools, system, messages: history,
            session: { ...session, parentID: "ses_" + "a".repeat(64) },
            model: { ...model, limit: { context: 10000, output: 0 } },
            inputTokens: { measured: 3000, estimated: 101 },
          })
        }
      }
    }
    for (const [context, output, measured, estimated] of [
      [0, 0, 0, 0], [500000, 400000, 0, 0], [10000, 4000, 12000, 60], [20000, 1000, 20000, 2],
    ]) {
      yield* prepare("primary", { ...input, tools: undefined,
        session: { ...session, fork: { sessionID: "ses_source" } },
        model: { ...model, limit: { context, output } }, inputTokens: { measured, estimated } })
    }
  }
})
await Effect.runPromise(run.pipe(
  Effect.scoped,
  Effect.provide(Layer.mergeAll(
    TestLLM.layer(),
    Layer.mock(Bus.Service)({ publish: () => Effect.void }),
    Layer.mock(Snapshot.Service)({ capture: () => Effect.succeed(undefined) }),
    Layer.mock(ToolOutput.Service)({ truncate: result => Effect.succeed(result) }),
  )),
  Effect.provide(SessionModelRequest.layer),
  Effect.provide(LayerNode.compile(PluginHooks.node)),
  Effect.provide(App.layer()),
  Effect.provide(LayerNode.compile(SessionModelTransport.node)),
))
