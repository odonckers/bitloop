// Export private functions in memory only. Execute the pinned plugin's foreground result path.
import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { Exit } from "effect"
import { ShellPermissions } from "./src/shell/permissions"
import * as runtime from "./src/tool/runtime"
Bun.plugin({
  name: "foreground",
  setup(build) {
    build.onLoad({ filter: /\/tool\/plugin\/shell\.ts$/ }, ({ path }) => ({
      contents: readFileSync(path, "utf8") + "\nexport { finished, toolResult, StructuredOutput }",
      loader: "ts",
    }))
  },
})
const plugin = await import("./src/tool/plugin/shell.ts")
const root = process.env.ROOT
const target = { absolute: root, environment: { local: true } }
import { Deferred, Fiber } from "effect"
const json = JSON.stringify
const cases = [["pwd"], ["true"], ["false"], ["echo hello"], ["pwd", "reject"], ["true", "close"]]
for (const [command, reply = "once"] of cases) {
  const requests = await Effect.runPromise(ShellPermissions.requests({}, { command, program: "/bin/sh", target }))
  assert.equal(requests.length, 1)
  const asked = Deferred.makeUnsafe()
  const events = []
  const bus = {
    publish: ({ type, durability, durable }, data) => Effect.gen(function* () {
      events.push(json({ publish: [{ type, durability, durable }, data] }))
      if (type === "permission.asked") yield* Deferred.succeed(asked, data.id)
    }),
  }
  const requestID = "per_shell"
  const context = { sessionID: "ses_reference", agent: "build", messageID: "msg_1" }
  const call = { type: "tool-call", id: "call_1", name: "shell", input: { command } }
  const definitions = [["shell", { type: "tool", name: "shell" }]]
  const check = Effect.gen(function* () {
    const service = yield* Permission.Service
    const input = { ...requests[0], ...Permission.invocation({ ...context, id: call.id }), id: requestID }
    const fiber = yield* Effect.forkScoped(service.assert(input))
    assert.equal(yield* Deferred.await(asked), requestID)
    yield* (reply === "close" ? service.close : service.reply({ requestID, reply }))
    return yield* Fiber.await(fiber)
  })
  let exit = await Effect.runPromise(check.pipe(Effect.provide(permissions(bus, "build")), Effect.scoped))
  if (Exit.isSuccess(exit)) {
    const child = Bun.spawnSync(["/bin/sh", "-c", command], { cwd: root, env: {} })
    const info = { exit: child.exitCode, time: { started: 100, completed: 137 } }
    const capture = { output: child.stdout.toString(), truncated: false }
    const model = await Effect.runPromise(plugin.finished({ result: () => Effect.succeed({ info, capture }) }, info))
    exit = await Effect.runPromiseExit(runtime.settle({ output: plugin.StructuredOutput }, plugin.toolResult(model)))
    assert.ok(Exit.isSuccess(exit))
  }
  const answer = reply === "close" ? reply : json({ requestID, reply })
  const actual = Bun.spawnSync([process.env.NATIVE, root, json({ ...context, call, definitions }), requestID, answer, "shell"])
  assert.equal(actual.exitCode, 0, actual.stderr.toString())
  assert.equal(actual.stderr.toString(), reply === "once" ? "ran\n" : "")
  assert.deepEqual(actual.stdout, Buffer.from([...events, json(exit)].join("\n")))
}
console.log(cases.length, "foreground shell comparisons matched")
