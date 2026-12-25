import { toLLMMessages } from "../src/session/runner/to-llm-message.js"
import { writeFileSync } from "node:fs"

const emit = () => {}
scenario("observe request settings independently", function* (s) {
  yield* s.llm.push([
    { type: "text-start", id: "probe" },
    { type: "text-delta", id: "probe", text: "ok" },
    { type: "text-end", id: "probe" },
    StreamEvent.finish({ reason: "stop" }),
  ])
  yield* s.runPrompt("Settings probe")
  const { messages, ...context } = s.requests[0]
  writeFileSync(process.env.OUT + "/context", JSON.stringify(context))
})

scenario("resume text history", function* (s) {
  let id = 0
  SessionMessage.ID.create = () => SessionMessage.ID.make("msg_history_" + ++id)
  const rows = []
  for (const text of ["Remember λ", "Repeat it", "Again?"]) {
    const history = yield* s.messages
    yield* s.llm.push([
      { type: "text-start", id: "a" },
      { type: "text-delta", id: "a", text: "A\n\"λ\"" },
      { type: "text-end", id: "a", native: { openai: { item: "synthetic" } } },
      StreamEvent.finish({ reason: "stop" }),
    ])
    yield* s.runPrompt(text)
    rows.push({ history, text, request: JSON.stringify(s.requests.at(-1)) })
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
