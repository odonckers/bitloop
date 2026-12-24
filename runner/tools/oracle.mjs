// Prepend compatibility/opencode/permissions.mjs from the pinned reference.
import { Clock, Context, Deferred, Exit, Layer } from "effect"
import { makeLocationNode } from "@opencode/util/effect/app-node"
import { FSUtil } from "@opencode/util/fs-util"
import { Global } from "@opencode/util/global"
import { SessionStep } from "./src/session/runner/step"
import { SessionModelRequest } from "./src/session/model-request"
import { SessionModelTransport } from "./src/session/model-transport"
import { SessionRunnerModel } from "./src/session/runner/model"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"
import { TestLLM } from "@opencode/ai/testing"
import { App } from "./src/app"
import { PluginHooks } from "./src/plugin/hooks"
import { languageModel } from "../ai/test/lib/model"
import { ChatCompletions } from "@opencode/ai/apis"
import { Tool } from "./src/tool"
import { FileAccess } from "./src/file-access"
import { FileWrite } from "./src/file-write"
import { FileMutation } from "./src/file-mutation"
import { Formatter } from "./src/formatter"
import { Skill } from "./src/skill"
import { Image } from "./src/image"
import { SessionInstructions } from "./src/session/instructions"
import { InstructionDiscovery } from "./src/instruction-discovery"
import { ReadTool } from "./src/tool/plugin/read"
import { EditTool } from "./src/tool/plugin/edit"
import { AppNodeBuilder } from "./src/effect/app-node-builder"
import { registerToolPlugin } from "./test/lib/tool"
import { hostEnvironmentLayer } from "./test/fixture/environment"
import { location } from "./test/fixture/location"
import { readFileSync, writeFileSync, readdirSync } from "node:fs"
import assert from "node:assert/strict"

const network = []
globalThis.fetch = () => {
  network.push("fetch")
  throw new Error("unexpected network request")
}
const root = process.env.ROOT
const path = "value.js"
const binary = process.env.BINARY
const tape = (name) => JSON.parse(readFileSync(process.env.TAPES + "/" + name + "/input.json"))
const initial = {
  "value.js": tape("read").toolResult.content[0].text,
  "lines.txt": "one\ntwo\nthree\n",
  "empty.txt": "",
  "plain.txt": "no newline",
}
const restore = (files) => {
  for (const [name, bytes] of Object.entries(files)) writeFileSync(root + "/" + name, bytes)
}
const files = () => Object.fromEntries(Object.keys(initial).map((name) => [name, readFileSync(root + "/" + name)]))
assert.deepEqual(readdirSync(root), [])
restore(initial)
const json = JSON.stringify
const traces = []
let queries
const verify = Effect.fnUntraced(function* (permission, args, expected, expectedQueries) {
  const child = Bun.spawn([binary, root, json(args)], { stdin: "pipe", stdout: "pipe", stderr: "inherit" })
  const reader = child.stdout.getReader()
  let pending = Buffer.alloc(0)
  let index = 0
  try {
    while (true) {
      const { value, done } = yield* Effect.promise(() => reader.read())
      if (done) break
      pending = Buffer.concat([pending, value])
      if (pending.toString("utf8").split("\n").length < 4) continue
      assert.deepEqual(pending, Buffer.from(expectedQueries[index++]))
      const [op, input, opts] = pending.toString("utf8").split("\n")
      assert.ok(op === "assert" || op === "allows")
      const answer = yield* permission[op](JSON.parse(input), JSON.parse(opts)).pipe((effect) =>
        op === "assert" ? Effect.exit(effect) : effect,
      )
      child.stdin.write(json(answer) + "\n")
      yield* Effect.promise(async () => child.stdin.flush())
      pending = Buffer.alloc(0)
    }
    assert.equal(yield* Effect.promise(() => child.exited), 0)
    assert.equal(index, expectedQueries.length)
    assert.deepEqual(pending, Buffer.from(expected))
    return pending.toString("utf8")
  } finally {
    child.stdin.end()
    child.kill()
  }
})
const cases = [
  ["read", { path }],
  ["edit", { path, oldString: "1", newString: "2" }],
  ["read", { path }],
  ["edit", { path, oldString: "2", newString: "3" }, "reject"],
  ["read", { path }, "reject"],
  ["edit", { path, oldString: "missing", newString: "3" }],
  ["edit", { path, oldString: "2", newString: "2" }],
  ["read", {}],
  ["read", { path }, "unattended"],
  ["edit", { path, oldString: "2", newString: "3" }, "unattended"],
  ["edit", { path, oldString: "2" }],
  ["edit", { path: "absent.js", oldString: "1", newString: "2" }],
  ["read", { path: "absent.js" }],
  ["edit", { path, oldString: "2", newString: "3" }, "reject", "keep it"],
  ["read", { path: 7 }],
  ["edit", {}],
  ["edit", { path, oldString: "2", newString: "2 2" }],
  ["edit", { path, oldString: "2", newString: "3" }],
  ["edit", { path, oldString: "2", newString: "3", replaceAll: true }],
  ["edit", { path, oldString: "", newString: "4" }],
  ["read", { path }],
  ["read", { path: "empty.txt" }],
  ["read", { path: "plain.txt" }],
  ["edit", { path: "plain.txt", oldString: "no", newString: "missing" }],
  ["read", { path: "plain.txt" }],
  ["edit", { path: "empty.txt", oldString: "a", newString: "b" }],
  ["read", { path: "lines.txt", limit: 1 }],
  ["edit", { path, oldString: "3", newString: "5", replaceAll: true }, "close"],
  ["read", { path: "lines.txt" }],
  ["read", { path: "lines.txt", offset: 2, limit: 1 }],
  ["edit", { path: "lines.txt", oldString: "two", newString: "second" }],
  ["read", { path: "lines.txt", offset: 2 }],
  ["read", { path: "lines.txt", offset: 99 }],
  ["edit", { path: "lines.txt", oldString: "second   ", newString: "2nd" }],
  ["read", { path: "lines.txt" }],
  ["edit", { path: "lines.txt", oldString: "second", newString: "last", replaceAll: "yes" }],
]
let asked, events, serial, unattended, streamed
const bus = {
  publish: ({ type, durability, durable }, data) =>
    Effect.gen(function* () {
      events.push([{ type, durability, durable }, data])
      if (type === "session.step.streamed") yield* Deferred.succeed(streamed, undefined)
      if (type === "permission.asked") yield* Deferred.succeed(asked, data.id)
    }),
}
const plugins = makeLocationNode({
  name: "test/heme-files",
  layer: Layer.effectDiscard(Effect.all([registerToolPlugin(ReadTool.Plugin), registerToolPlugin(EditTool.Plugin)])),
  deps: [
    Tool.node,
    FileAccess.node,
    FileWrite.node,
    FileMutation.node,
    Image.node,
    Permission.node,
    SessionInstructions.node,
    InstructionDiscovery.node,
    Skill.node,
    FSUtil.node,
    Environment.node,
    Location.node,
    Config.node,
    Flag.node,
  ],
})
// Exercise the actual consumer of Snapshot.execute. Keep the tape's stream barrier
// so the comparison does not depend on child process startup latency.
const attempts = Effect.fnUntraced(function* (snapshot, permission, service) {
  const requests = yield* SessionModelRequest.Service
  const step = yield* SessionStep.make
  const llm = yield* TestLLM.Test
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
  unattended = false
  restore(initial)
  for (const name of ["read", "edit", "denied"]) {
    const data = tape(name)
    const { sessionID, assistantMessageID, agent, messages, decision } = data
    const providerEvents = data.events.map((event) => {
      if (event.type !== "tool-call") return event
      const { filePath, ...args } = event.input
      assert.equal(filePath, path)
      return { ...event, input: { path: filePath, ...args } }
    })
    const before = files()
    let expected, expectedQueries, expectedExit
    for (const native of [false, true]) {
      restore(before)
      events = []
      queries = []
      serial = name
      asked = Deferred.makeUnsafe()
      streamed = Deferred.makeUnsafe()
      yield* Effect.forkScoped(
        Deferred.await(asked).pipe(Effect.flatMap((requestID) => service.reply({ requestID, reply: decision.reply }))),
      )
      const tools = {
        definitions: snapshot.definitions,
        execute: Effect.fnUntraced(function* (input) {
          yield* Deferred.await(streamed)
          if (!native) {
            const result = yield* Effect.exit(snapshot.execute(input))
            expectedExit = json(result)
            return yield* result
          }
          const { progress, cancel, definitions, ...args } = input
          const bytes = yield* verify(
            permission,
            { ...args, definitions: [...definitions] },
            expectedExit,
            expectedQueries,
          )
          const exit = JSON.parse(bytes)
          if (exit._tag === "Success") return exit.value
          assert.equal(exit.cause.reasons[0].defect._tag, "Permission.DeclinedError")
          return yield* Effect.die(new Permission.DeclinedError())
        }),
      }
      const prepared = yield* requests.primary({
        session: { id: sessionID, projectID: "global" },
        agent,
        model,
        tools,
        system: [],
        messages,
      })
      yield* llm.push(providerEvents)
      const result = yield* Effect.exit(
        step.attempt({
          sessionID,
          assistantMessageID,
          agent,
          model,
          prepared,
          isLocationClosed: () => false,
          retry: () => Effect.succeed({ retry: false }),
          recoverContinuation: true,
          recoverOverflow: Effect.succeed(false),
          recoverSignature: Effect.succeed(false),
        }),
      )
      assert.equal(Exit.hasInterrupts(result), name === "denied")
      assert.ok(events.some(([e]) => e.type === (name === "denied" ? "session.tool.failed" : "session.tool.success")))
      const actual = { events: json(events), exit: json(result), files: files() }
      if (native) {
        assert.deepEqual(actual, expected)
        console.log("SessionStep", name, events.length, "publications matched")
      } else {
        expected = actual
        expectedQueries = queries
      }
    }
  }
})

const run = Effect.gen(function* () {
  const env = yield* Layer.build(permissions(bus, "build"))
  const base = Context.get(env, Permission.Service)
  let service = base
  const permission = {
    ...service,
    assert: (input, opts) =>
      Effect.gen(function* () {
        queries.push("assert\n" + json(input) + "\n" + json(opts) + "\n")
        const assertion = service.assert({ ...input, id: "per_" + serial }, opts)
        const result = yield* Effect.exit(
          unattended ? assertion.pipe(Effect.provideService(Permission.Unattended, [])) : assertion,
        )
        return yield* result
      }),
    allows(input, opts) {
      queries.push("allows\n" + json(input) + "\n" + json(opts) + "\n")
      return service.allows(input, opts)
    },
  }
  const layer = AppNodeBuilder.build(LayerNode.group([Tool.node, plugins]), [
    Environment.node.replace(hostEnvironmentLayer),
    Permission.node.replace(Layer.succeed(Permission.Service, permission)),
    Config.node.replace(Config.testLayer()),
    Location.node.replace(Layer.succeed(Location.Service, location({ directory: root }))),
    Global.node.replace(Global.layerWith({ data: Global.Path.data })),
    Formatter.node.replace(Layer.mock(Formatter.Service, { file: () => Effect.succeed(false) })),
    SessionInstructions.node.replace(Layer.mock(SessionInstructions.Service, { discover: () => Effect.void })),
  ])
  yield* Effect.gen(function* () {
    const registry = yield* Tool.Service
    const snapshot = yield* registry.snapshot()
    const definitions = new Map(snapshot.definitions.map((d) => [d.name, d]))
    assert.ok(definitions.has("read") && definitions.has("edit"))

    for (const [index, [name, input, reply = "once", message]] of cases.entries()) {
      serial = index
      unattended = reply === "unattended"
      const args = {
        sessionID: "ses_reference",
        agent: "build",
        messageID: "msg_" + index,
        call: { type: "tool-call", id: "call_" + index, name, input },
      }
      const start = Effect.gen(function* () {
        asked = Deferred.makeUnsafe()
        events = []
        queries = []
        service =
          reply === "close" ? Context.get(yield* Layer.build(permissions(bus, "build")), Permission.Service) : base
        const answer = Deferred.await(asked).pipe(
          Effect.flatMap((requestID) =>
            reply === "close" ? service.close : service.reply({ requestID, reply, message }),
          ),
        )
        yield* Effect.forkScoped(answer)
      })
      const before = files()
      yield* start
      const exit = yield* Effect.exit(snapshot.execute({ ...args, definitions }))
      const expected = { queries, events: json(events), exit: json(exit), after: files() }
      restore(before)
      yield* start
      yield* verify(permission, { ...args, definitions: [...definitions] }, expected.exit, expected.queries)
      assert.equal(json(events), expected.events)
      assert.deepEqual(files(), expected.after)
      traces.push({ index, name, queries, events, exit })
    }
    assert.equal(traces.length, 36)
    assert.equal(traces.flatMap((t) => t.events).length, 52)
    assert.equal(traces.flatMap((t) => t.queries).length, 30)
    console.log("36 snapshot Exits, 30 permission calls, 52 permission publications and file bytes matched")
    assert.equal(traces[0].exit.value.output.content, initial[path])
    assert.equal(traces[1].exit.value.output, "Edited value.js (1 replacement)")
    assert.equal(traces[2].exit.value.output.content, tape("edit").toolResult.content[0].text)
    assert.equal(traces[3].exit.cause.reasons[0].defect._tag, "Permission.DeclinedError")
    assert.ok(traces.some((t) => t.exit.cause?.reasons[0].defect?._tag === "Permission.CancelledError"))
    assert.ok(traces.some((t) => t.exit.cause?.reasons[0].error?.error?._tag === "Permission.BlockedError"))
    assert.ok(traces.some((t) => t.exit.cause?.reasons[0].error?.error?._tag === "Permission.CorrectedError"))
    const clock = Object.create(Effect.runSync(Clock.Clock))
    clock.currentTimeMillis = Effect.succeed(tape("read").clock)
    yield* attempts(snapshot, permission, service).pipe(
      Effect.provideService(Clock.Clock, clock),
      Effect.provide(
        Layer.mergeAll(
          TestLLM.layer(),
          Layer.mock(Bus.Service)(bus),
          Layer.mock(Snapshot.Service)({ capture: () => Effect.succeed(undefined) }),
          Layer.mock(ToolOutput.Service)({ truncate: (result) => Effect.succeed(result) }),
        ),
      ),
      Effect.provide(SessionModelRequest.layer),
      Effect.provide(LayerNode.compile(PluginHooks.node)),
      Effect.provide(App.layer()),
      Effect.provide(LayerNode.compile(SessionModelTransport.node)),
    )
  }).pipe(Effect.provide(layer))
})
await Effect.runPromise(run.pipe(Effect.scoped, Effect.provideService(Flag.Overrides, undefined)))

assert.deepEqual(network, [])
writeFileSync(process.env.OUT, traces.map((t) => json(t)).join("\n") + "\n")
