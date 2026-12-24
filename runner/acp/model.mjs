// Test-only AI.Service.stream boundary from compatibility/opencode/turn.ts.
import { AI, StreamEvent } from "@opencode/ai/effect"
import { TestLLM } from "@opencode/ai/testing"
import { Effect, Stream } from "effect"
import assert from "node:assert/strict"
import stimuli from "./events.json"

const [index, request] = process.argv.slice(2)
const program = Effect.gen(function* () {
  const llm = yield* TestLLM.Test
  const ai = yield* AI.Service
  const events = stimuli[Number(index)]
  assert.ok(events, "TestLLM queue exhausted")
  yield* llm.push(events.map(e => e.type === "finish" ? StreamEvent.finish(e) : e))
  const observed = []
  yield* ai.stream(JSON.parse(request)).pipe(Stream.runForEach(event =>
    Effect.sync(() => { observed.push(event) })))
  const requests = yield* llm.requests()
  assert.equal(requests.length, 1)
  assert.equal(JSON.stringify(requests[0]), request)
  console.log(JSON.stringify(observed))
})
await Effect.runPromise(program.pipe(Effect.provide(TestLLM.layer())))
