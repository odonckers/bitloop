import { toLLMMessages } from "../src/session/runner/to-llm-message.js"
import { writeFileSync } from "node:fs"

let trace = []
const emit = (row) => trace.push(JSON.stringify(row))

function observe(bus, onPublish) {
  const publish = bus.publish
  bus.publish = (definition, data, options) =>
    Effect.suspend(() => {
      const { type, durability, durable } = definition
      onPublish({ type, durability, durable }, data)
      return publish(definition, data, options)
    })
}

scenario("observe request settings independently", function* (s) {
  let delta
  observe(s.bus, ({ type }, data) => {
    if (type === "session.instructions.updated") delta = data.delta
  })
  yield* s.llm.push([
    { type: "text-start", id: "probe" },
    { type: "text-delta", id: "probe", text: "ok" },
    { type: "text-end", id: "probe" },
    StreamEvent.finish({ reason: "stop" }),
  ])
  yield* s.runPrompt("Settings probe")
  const { messages, ...context } = s.requests[0]
  writeFileSync(process.env.OUT + "/context", JSON.stringify({ context, delta }))
})

scenario("resume text history", function* (s) {
  let id = 0
  SessionMessage.ID.create = () => SessionMessage.ID.make("msg_history_" + ++id)
  observe(s.bus, (definition, data) => emit({ publish: [definition, data] }))
  const rows = []
  for (const text of ["Remember λ", "Repeat it", "Again?"]) {
    const history = yield* s.messages
    trace = []
    const events = [
      { type: "text-start", id: "a" },
      { type: "text-delta", id: "a", text: "A\n\"λ\"" },
      { type: "text-end", id: "a", native: { openai: { item: "synthetic" } } },
      StreamEvent.finish({ reason: "stop" }),
    ]
    yield* s.llm.push(events)
    const exit = yield* Effect.exit(s.runPrompt(text))
    emit({ exit })
    rows.push({ history, text, events, trace: trace.join("\n") + "\n" })
  }
  expect(s.requests.length).toBe(3)
  const history = rows.at(-1).history.map((row) =>
    row.type === "assistant" ? { ...row, credentialID: "cred_a" } : row,
  )
  const variants = []
  for (const [id, providerID, credentialID] of [
    ["other", "fake", "cred_a"],
    ["fake-model", "other", "cred_a"],
    ["fake-model", "fake", "cred_b"],
    ["fake-model", "fake", "cred_a"],
    ["fake-model", "fake", undefined],
  ]) {
    const messages = toLLMMessages([...history].reverse(), { id, providerID }, "openai", undefined, credentialID)
    variants.push({ id, providerID, credentialID, messages })
  }
  writeFileSync(process.env.OUT + "/rows", JSON.stringify({ rows, history, variants }))
})
