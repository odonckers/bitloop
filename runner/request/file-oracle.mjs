// Runs after the pinned tools oracle in the same disposable Bun process.
// Reuse its fixture, host services and SessionStep comparisons unchanged.
import { PermissionPolicy } from "./src/permission/policy"
import { toSessionError } from "./src/session/to-session-error"

const counts = new Map()
function compare(operation, expected, ...args) {
  const child = Bun.spawnSync([process.env.REQUEST, operation, ...args], { stderr: "inherit" })
  assert.equal(child.exitCode, 0, operation)
  assert.deepEqual(child.stdout, Buffer.from(json(expected)), operation)
  counts.set(operation, (counts.get(operation) ?? 0) + 1)
  return JSON.parse(child.stdout.toString("utf8"))
}

const checkRequests = Effect.gen(function* () {
  const registry = yield* Tool.Service
  const direct = PermissionPolicy.fromRules([{ action: "execute", resource: "*", effect: "deny" }])
  const snapshot = yield* registry.snapshot(direct)
  assert.deepEqual(
    snapshot.definitions.map((d) => d.name),
    ["edit", "read"],
  )
  const definitions = snapshot.definitions.map((d) => compare("fileDefinition", d, d.name))
  const requests = yield* SessionModelRequest.Service
  const service = yield* Permission.Service

  // The pinned step test runs each case with the real snapshot and again
  // with Blood. Observe both sides of the prepared callback on each run.
  const primary = Effect.fnUntraced(function* (input) {
    let preparedJSON, before
    const tools = {
      ...input.tools,
      execute: Effect.fnUntraced(function* (invocation) {
        const { progress, cancel, definitions: hooked, ...args } = invocation
        const forwarded = compare(
          "toolRequest",
          { ...args, definitions: [...hooked] },
          json(args),
          json(preparedJSON.request.tools),
        )
        const result = yield* Effect.exit(
          input.tools.execute({
            ...forwarded,
            definitions: new Map(forwarded.definitions),
            progress,
            cancel,
          }),
        )
        before = json(result)
        return yield* result
      }),
    }
    const prepared = yield* requests.primary({ ...input, tools })
    const { event, request, options } = prepared
    preparedJSON = compare("prepare", { event, request, options }, json({ ...input, tools: { definitions } }))
    return {
      ...prepared,
      executeTool: Effect.fnUntraced(function* (call) {
        const result = yield* Effect.exit(prepared.executeTool(call))
        const filtered = compare("executeTool", result, before)
        if (Exit.isSuccess(result)) return filtered.value
        // Retain the actual Effect failure so the runner sees the original class.
        return yield* result
      }),
    }
  })
  const clock = Object.create(Effect.runSync(Clock.Clock))
  clock.currentTimeMillis = Effect.succeed(tape("read").clock)
  yield* attempts(snapshot, service, service).pipe(
    Effect.provideService(Clock.Clock, clock),
    Effect.provideService(SessionModelRequest.Service, { ...requests, primary }),
  )

  // Retain real typed Effects from the direct registry runs. Reconstructing
  // exceptions from their JSON tags would bypass the fork's instanceof test.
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
  const { sessionID, agent } = tape("read")
  const session = { id: sessionID, projectID: "global" }
  const error = new Tool.Error({ message: "edit failed", metadata: traces[1].exit.value.metadata })
  const failed = yield* requests.primary({
    session,
    agent,
    model,
    messages: [],
    system: [],
    tools: { definitions: snapshot.definitions, execute: () => Effect.fail(error) },
  })
  const failedCall = {
    sessionID,
    agent,
    messageID: "msg_edit",
    call: { type: "tool-call", id: "call_edit", name: "edit", input: cases[1][1] },
  }
  compare("executeTool", yield* Effect.exit(failed.executeTool(failedCall)), json(Exit.fail(error)))
  for (const { index, name, exit } of traces) {
    const input = cases[index][1]
    const id = "call_" + index
    const messageID = "msg_" + index
    const prepared = yield* requests.primary({
      session,
      agent,
      model,
      messages: [],
      system: [],
      tools: { definitions: snapshot.definitions, execute: () => exit },
    })
    const args = { sessionID, agent, messageID, call: { type: "tool-call", id, name, input } }
    const filtered = yield* Effect.exit(prepared.executeTool(args))
    compare("executeTool", filtered, json(exit))
    if (Exit.isFailure(filtered) && filtered.cause.reasons[0].error?._tag !== "Tool.Error") continue
    const state = Exit.isSuccess(filtered)
      ? { status: "completed", input, content: filtered.value.content, metadata: filtered.value.metadata }
      : { status: "error", input, error: toSessionError(filtered.cause.reasons[0].error) }
    const { messages } = SessionModelRequest.replay({
      model,
      messages: [
        {
          id: messageID,
          type: "assistant",
          model: model.ref,
          finish: "tool-calls",
          content: [{ type: "tool", name, id, executed: false, state }],
        },
      ],
    })
    assert.equal(messages[1].content[0].providerExecuted, false)
    const data = { session, agent, model, messages, tools: snapshot, system: [] }
    const { event, request, options } = yield* requests.primary(data)
    compare("prepare", { event, request, options }, json({ ...data, tools: { definitions } }))
  }
})

const runFiles = Effect.gen(function* () {
  const permission = Context.get(yield* Layer.build(permissions(bus, "build")), Permission.Service)
  const live = {
    ...permission,
    assert: (input, opts) => {
      queries.push("assert\n" + json(input) + "\n" + json(opts) + "\n")
      return permission.assert({ ...input, id: "per_" + serial }, opts)
    },
  }
  const filesLayer = AppNodeBuilder.build(LayerNode.group([Tool.node, plugins]), [
    Environment.node.replace(hostEnvironmentLayer),
    Permission.node.replace(Layer.succeed(Permission.Service, live)),
    Config.node.replace(Config.testLayer()),
    Location.node.replace(Layer.succeed(Location.Service, location({ directory: root }))),
    Global.node.replace(Global.layerWith({ data: Global.Path.data })),
    Formatter.node.replace(Layer.mock(Formatter.Service, { file: () => Effect.succeed(false) })),
    SessionInstructions.node.replace(Layer.mock(SessionInstructions.Service, { discover: () => Effect.void })),
  ])
  yield* checkRequests.pipe(
    Effect.provide(SessionModelRequest.layer),
    Effect.provide(LayerNode.compile(PluginHooks.node)),
    Effect.provide(App.layer()),
    Effect.provide(LayerNode.compile(SessionModelTransport.node)),
    Effect.provide(
      Layer.mergeAll(
        filesLayer,
        TestLLM.layer(),
        Layer.mock(Bus.Service)(bus),
        Layer.mock(Snapshot.Service)({ capture: () => Effect.succeed(undefined) }),
        Layer.mock(ToolOutput.Service)({ truncate: (result) => Effect.succeed(result) }),
      ),
    ),
    Effect.provideService(Permission.Service, live),
  )
})
await Effect.runPromise(runFiles.pipe(Effect.scoped, Effect.provideService(Flag.Overrides, undefined)))
assert.deepEqual(network, [])
assert.deepEqual(Object.fromEntries(counts), { fileDefinition: 2, prepare: 39, toolRequest: 6, executeTool: 43 })
console.log("Native request comparisons", Object.fromEntries(counts))
