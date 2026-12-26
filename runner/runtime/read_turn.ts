// Appended to the pinned SessionRunner fixture by compatibility/opencode/fixture.py.
import { fromRequest } from "../../ai/src/protocols/openai-chat"
import { writeFileSync } from "node:fs"

const requests = []
const emit = ({ request }) => requests.push(request)

scenario("follow up after a completed read", function* (s) {
  let reads = 0
  yield* transformTools(yield* Tool.Service, {
    read: {
      name: "read",
      description: "Read a file",
      input: Schema.Struct({ path: Schema.String }),
      output: Schema.Struct({ text: Schema.String }),
      execute: ({ path }) => Effect.sync(() => {
        expect(path).toBe("note.txt")
        reads++
        return { output: { text: "one\n" }, content: "Read file note.txt, lines 1-1\n1: one" }
      }),
    },
  }, { codemode: false })
  yield* s.llm.push(TestLLM.toolCall("call_1", "read", { path: "note.txt" }), TestLLM.text("café 雪", "text-answer"))
  yield* s.runPrompt("Read note.txt")
  yield* s.llm.push(TestLLM.text("café 雪", "text-answer"))
  yield* s.runPrompt("Repeat it")
  expect(reads).toBe(1)
  expect(requests.length).toBe(3)
  const rows = []
  for (const request of requests) {
    const body = yield* fromRequest({ ...request, system: [] })
    rows.push(body.messages)
  }
  writeFileSync(process.env.OUT + "/rows", JSON.stringify(rows))
})
