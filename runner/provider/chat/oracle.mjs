import assert from "node:assert/strict"
import { Effect, Stream } from "effect"
import { AI } from "./src/effect.ts"
import { OpenAIChat } from "./src/protocols/openai-chat.ts"

const requests = []
let response
const server = Bun.serve({
  hostname: "127.0.0.1", port: 0,
  async fetch(req) {
    assert.equal(req.method, "POST")
    assert.equal(new URL(req.url).pathname, "/v1/chat/completions")
    assert.equal(req.headers.has("authorization"), false)
    requests.push(await req.text())
    return new Response(response, { headers: { "content-type": "text/event-stream" } })
  }
})
const baseURL = "http://127.0.0.1:" + server.port + "/v1"
const model = {
  kind: "language", id: "local", provider: "local", auth: { type: "none" },
  api: { name: "chat-completions", kind: "language", metadataKey: "openai", nativeKeys: [], baseURL }
}
const api = OpenAIChat.api.with({ baseURL, metadataKey: "openai" })
const request = {
  model, system: [], tools: [], maxTokens: 512,
  messages: [{ role: "user", id: "msg_u", content: [{ type: "text", text: '雪\n"quoted"' }] }]
}
const choice = (delta, finish_reason = null) => ({ choices: [{ delta, finish_reason }] })
async function compare(label, frames, input = request) {
  requests.length = 0
  response = ": keepalive\r\n" + frames.map(x => "data: " + JSON.stringify(x) + "\r\n\r\n").join("") + "data: [DONE]\n\n"
  const events = []
  await Effect.runPromise(Effect.gen(function* () {
    const ai = yield* AI.Service
    yield* Stream.runForEach(ai.stream({ ...input, model: { ...model, api } }, {}),
      e => Effect.sync(() => events.push(JSON.stringify(e))))
  }).pipe(Effect.provide(AI.layerFetch)))
  const p = Bun.spawn([process.argv[2], baseURL], {
    stdin: new Blob([JSON.stringify(input)]), stdout: "pipe", stderr: "pipe"
  })
  const [status, out, err] = await Promise.all([p.exited, p.stdout.text(), p.stderr.text()])
  assert.equal(status, 0, err)
  assert.equal(err, "")
  assert.equal(requests.length, 2)
  assert.equal(requests[1], requests[0])
  assert.equal(out, events.join("\n") + "\n")
  console.log(label, "matched", events.length, "events and POST bytes")
}
try {
  await compare("text", [choice({ content: "answer" }), choice({}, "stop")])
  for (const reason of ["length", "content_filter", "sensitive", "end", "model_context_window_exceeded", "other"]) {
    await compare(reason, [choice({ content: "雪" }, reason)])
  }
  await compare("refusal", [choice({ refusal: "no" }, "stop")])
  await compare("usage", [
    choice({ reasoning_content: "why" }), choice({ content: "雪" }, "stop"),
    { choices: [], usage: { prompt_tokens: 10, completion_tokens: 4, total_tokens: 14,
      prompt_tokens_details: { cached_tokens: 2 }, completion_tokens_details: { reasoning_tokens: 1 } } }
  ])
  const tools = [{ type: "tool", name: "read", description: "read file", inputSchema: { type: "object" } }]
  const prepared = { ...request, system: [{type:"text", text:"a"}, {type:"text", text:"b"}], tools }
  await compare("tool", [
    choice({ content: "checking", tool_calls: [
      { index: 0, id: "call_0", type: "function", function: { name: "read", arguments: '{"path":' } }
    ] }),
    choice({ tool_calls: [{ index: 0, function: { arguments: '"a"}' } }] }, "stop")
  ], prepared)
  await compare("history", [choice({ content: "done" }, "stop")], {
    ...prepared, messages: [...prepared.messages,
      { role: "assistant", content: [{ type: "tool-call", id: "call_0", name: "read", input: { path: "a" } }] },
      { role: "tool", content: [{ type: "tool-result", id: "call_0", name: "read", result: {type:"text", value:"ok"} }] }
    ]
  })
} finally {
  server.stop(true)
}
