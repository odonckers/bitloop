// Exercise the pinned Permission.node with recorded host inputs, as in attempt.mjs.
import assert from "node:assert/strict"
import { readFileSync, writeFileSync } from "node:fs"
import { Deferred, Effect, Fiber, Stream } from "effect"
import { LayerNode } from "@opencode/util/effect/layer-node"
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

const commands = []
const events = []
const emit = value => console.log(JSON.stringify(value))
let rules
let asked
const bus = {
  subscribe: () => Stream.empty,
  publish: ({ type, durability, durable }, data) => Effect.gen(function* () {
    const row = { publish: [{ type, durability, durable }, data] }
    events.push(JSON.stringify(row))
    emit(row)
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
  Agent.node.mock({ resolve: () => Effect.succeed({ permissions: rules }) }),
  SessionStore.node.mock({ get: () => Effect.succeed({ agent: "build" }) }),
  PermissionSaved.node.mock({ list: () => Effect.succeed([]) }),
] })

const rule = (effect, action = "*", resource = "*") => ({ action, resource, effect })
const prompt = [rule("ask")]
const run = Effect.gen(function* () {
  const service = yield* Permission.Service
  const fibers = new Map()
  function* invoke(method, input, policy = [], wait = false) {
    commands.push([method, JSON.stringify(input), JSON.stringify(policy)].join("\t"))
    rules = policy
    asked = Deferred.makeUnsafe()
    const operation = method === "close" ? service.close : service[method](input, { aliases: {} })
    if (!wait) return emit(yield* Effect.exit(operation))
    const fiber = yield* Effect.forkScoped(operation)
    assert.equal(yield* Deferred.await(asked), input.id)
    fibers.set(input.id, fiber)
  }
  function* reply(requestID, reply, message, resumed = [requestID]) {
    yield* invoke("reply", { requestID, reply, message })
    for (const id of resumed) {
      if (!fibers.has(id)) continue
      console.log(id)
      emit(yield* Fiber.await(fibers.get(id)))
      fibers.delete(id)
    }
  }

  for (const name of ["read", "edit", "test", "stop", "denied", "last"]) {
    const dir = process.env.TAPES + "/" + name
    const { sessionID, agent, assistantMessageID, decision, events: stream } =
      JSON.parse(readFileSync(dir + "/input.json", "utf8"))
    const start = events.length
    if (decision) {
      const call = stream.find(event => event.type === "tool-call")
      yield* invoke("assert", {
        id: decision.id, sessionID, agent, action: call.name,
        resources: [call.input.filePath ?? call.input.command],
        source: { type: "tool", messageID: assistantMessageID, id: call.id },
      }, prompt, true)
      yield* reply(decision.id, decision.reply)
    }
    const expected = readFileSync(dir + "/trace.jsonl", "utf8").split("\n")
      .filter(line => line.startsWith('{"publish":[{"type":"permission.'))
    assert.deepEqual(events.slice(start), expected)
  }

  const edit = {
    id: "per_a", sessionID: "ses_a", agent: "build", action: "edit", resources: ["a", "b"],
    source: { type: "tool", messageID: "msg_a", id: "call_a" },
  }
  for (const policy of [
    [rule("allow")],
    [rule("deny"), rule("allow", "edit", "a"), rule("ask", "read")],
    [rule("deny"), rule("allow", "edit")],
    [rule("allow"), rule("ask", "edit", "a"), rule("deny", "edit", "b")],
  ]) {
    for (const method of ["allows", "ask", "assert"]) yield* invoke(method, edit, policy)
  }
  yield* invoke("assert", { ...edit, resources: [] }, [rule("deny")])
  yield* invoke("allows", edit)
  yield* invoke("ask", edit, [rule("allow", "edit", "a")])
  yield* invoke("ask", edit)
  yield* invoke("assert", edit)
  yield* reply(edit.id, "always")
  yield* reply(edit.id, "once")

  const other = { ...edit, id: "per_b", source: { ...edit.source, id: "call_b" } }
  yield* invoke("assert", edit, prompt, true)
  yield* invoke("assert", other, prompt, true)
  yield* invoke("ask", { ...edit, id: "per_c" })
  yield* invoke("ask", { ...edit, id: "per_d", sessionID: "ses_d" })
  yield* invoke("ask", { ...edit, id: "per_e", source: { ...edit.source, messageID: "msg_e" } })
  yield* reply(other.id, "reject", "try \"β\"\nagain", [other.id, edit.id])
  yield* reply("per_d", "once")
  yield* reply("per_e", "reject")
  yield* invoke("assert", edit, [], true)
  yield* reply(edit.id, "reject", "")
  yield* invoke("assert", edit, [], true)
  yield* reply(edit.id, "always")
  yield* invoke("assert", edit, prompt, true)
  yield* invoke("ask", other)
  yield* invoke("close", {})
  console.log(edit.id)
  emit(yield* Fiber.await(fibers.get(edit.id)))
  fibers.delete(edit.id)
  yield* invoke("ask", edit, [rule("allow")])
  yield* invoke("assert", edit)
  yield* invoke("assert", edit, [rule("allow")])
  yield* invoke("assert", edit, [rule("deny")])
  yield* invoke("allows", edit, [rule("allow")])
  yield* reply(edit.id, "reject")
  assert.equal(fibers.size, 0)
  assert.deepEqual(yield* service.list(), [])
})
await Effect.runPromise(run.pipe(Effect.scoped, Effect.provide(permissions)))
writeFileSync(process.env.COMMANDS, commands.join("\n") + "\n")
