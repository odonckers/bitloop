import assert from "node:assert/strict"
import { Effect, Stream } from "effect"
import { AI } from "./src/effect.ts"
import { OpenAIChat } from "./src/protocols/openai-chat.ts"

const requests = []
let response
let httpStatus = 200
const server = Bun.serve({
  hostname: "127.0.0.1", port: 0,
  async fetch(req) {
    assert.equal(req.method, "POST")
    assert.equal(new URL(req.url).pathname, "/v1/chat/completions")
    assert.equal(req.headers.has("authorization"), false)
    requests.push(await req.text())
    return new Response(response, { status: httpStatus, headers: { "content-type": "text/event-stream" } })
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
async function compare(label, frames, input = request, failure = undefined) {
  requests.length = 0
  response = ": keepalive\r\ndata: null\r\n\r\ndata: : keepalive\n\n" + frames.map(x => "data: " + JSON.stringify(x) + "\r\n\r\n").join("") + "data: [DONE]\n\n"
  if (httpStatus >= 400 && frames.length) response = JSON.stringify(frames[0])
  const events = []
  const upstream = await Effect.runPromiseExit(Effect.gen(function* () {
    const ai = yield* AI.Service
    yield* Stream.runForEach(ai.stream({ ...input, model: { ...input.model, api } }, {}),
      e => Effect.sync(() => events.push(JSON.stringify(e))))
  }).pipe(Effect.provide(AI.layerFetch)))
  const p = Bun.spawn([process.argv[2], baseURL, "classify"], {
    stdin: new Blob([JSON.stringify(input)]), stdout: "pipe", stderr: "pipe"
  })
  const [status, out, err] = await Promise.all([p.exited, p.stdout.text(), p.stderr.text()])
  assert.equal(status, 0, err)
  assert.equal(err, "")
  assert.equal(requests.length, 2)
  assert.equal(requests[1], requests[0])
  if (failure) {
    assert.equal(upstream._tag, "Failure")
    const reference = upstream.cause.reasons[0].error.reason
    const [retryable, raw] = out.split("\n")
    const received = JSON.parse(raw)
    assert.equal(JSON.parse(retryable), reference.isRetryable)
    if (frames[0]?.error || httpStatus >= 400) assert.equal(received.reason.http.status, reference.http.status)
    assert.equal(received._tag, "AI.Error")
    assert.equal(received.reason._tag, reference._tag)
    assert.equal(received.reason.problem, reference.problem)
    assert.equal(received.reason._tag, failure)
    assert.equal(received.reason.body, undefined)
    assert.equal(received.reason.http?.url, undefined)
    assert.deepEqual(received.cause, received.reason)
    assert(!out.includes("synthetic-reflection"))
    assert.notEqual(raw + "\n", JSON.stringify(upstream.cause.reasons[0].error) + "\n")
    console.log(label, "matched error category with separate redaction checks")
    return
  }
  assert.equal(upstream._tag, "Success")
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
  await compare("malformed arguments", [
    choice({ tool_calls: [{ index: 0, id: "bad", function: { name: "read", arguments: "{bad" } }] }, "tool_calls")
  ], prepared)
  await compare("pending identity", [
    choice({ tool_calls: [{ index: 1, id: "c", function: { arguments: '{"path":"a' } }] }),
    choice({ tool_calls: [{ index: 1, function: { name: "read" } }] }),
    choice({ tool_calls: [{ function: { arguments: 'b"}' } }] }, "tool_calls")
  ], prepared)
  await compare("parallel aliases", [
    choice({ tool_calls: [
      { index: 0, id: "c1", function: {name: "read", arguments: "{}"} },
      { index: 0, id: "c2", function: {name: "read", arguments: "{"} }
    ] }),
    choice({ tool_calls: [{index: 0, function: {arguments: "}"}}] }, "tool_calls")
  ], prepared)
  await compare("interrupted arguments", [
    choice({ tool_calls: [{index: 0, id: "cut", function: {name: "read", arguments: "{"}}] }, "length")
  ], prepared)
  for (const provider of ["openai", "moonshotai", "deepseek", "zai", "togetherai"]) {
    await compare(provider, [choice({ content: "ok" }, "stop")], {
      ...prepared, model: { ...model, provider }
    })
  }
  await compare("history", [choice({ content: "done" }, "stop")], {
    ...prepared, messages: [...prepared.messages,
      { role: "assistant", content: [{ type: "tool-call", id: "call_0", name: "read", input: { path: "a" } }] },
      { role: "tool", content: [{ type: "tool-result", id: "call_0", name: "read", result: {type:"text", value:"ok"} }] }
    ]
  })
  await compare("large frame", [choice({ content: "雪".repeat(18000) }), choice({}, "stop")])
  await compare("empty stream", [], request, "Provider")
  await compare("provider error", [choice({}, "error")], request, "Provider")
  await compare("network error", [choice({}, "network_error")], request, "Provider")
  await compare("in-band rate limit", [{ error: { message: "synthetic-reflection", code: 429 } }], request, "RateLimit")
  for (const [code, category, status] of [
    ["insufficient_quota", "QuotaExceeded", 429],
    ["context_length_exceeded", "ContextOverflow", 400],
    ["rate_limit_exceeded", "RateLimit", 429]
  ]) {
    for (httpStatus of [200, 201, status]) {
      await compare(code + " " + httpStatus, [{error: { code, message: "synthetic-reflection" }}], request, category)
    }
  }
  for (const [status, tag] of [[401, "Authentication"], [402, "QuotaExceeded"], [409, "Provider"], [413, "PayloadTooLarge"], [429, "RateLimit"], [503, "Provider"]]) {
    httpStatus = status
    await compare("HTTP " + status, [], request, tag)
  }
} finally {
  server.stop(true)
}
