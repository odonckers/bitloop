import { AIError, StreamEvent as E } from "@opencode/ai/effect"

const id = "t",
  tool = { id: "c", name: "read" },
  input = { filePath: "value.js" }
const finish = (reason = "stop", extra = {}) => E.finish({ reason, ...extra })
const start = E.textStart({ id }),
  delta = (text) => E.textDelta({ id, text }),
  end = E.textEnd({ id })
const toolStart = E.toolInputStart(tool),
  toolDelta = (text) => E.toolInputDelta({ ...tool, text }),
  toolEnd = E.toolInputEnd(tool)
const call = E.toolCall({ ...tool, input }),
  host = E.toolCall({ ...tool, input, providerExecuted: true })
export const cases = []
function add(name, events, options = {}) {
  const local = events.includes(call) && (!options.lastStep || options.endsTurnTool === call.name)
  const decision = local ? { id: "per_x", reply: options.reject ? "reject" : "once" } : undefined
  cases.push({ name, events, options, decision })
}

for (const reason of ["stop", "length", "content-filter", "unknown", "error", "tool-calls"]) {
  add("only-" + reason, [finish(reason)])
  add("text-" + reason, [start, delta("α"), end, finish(reason, { raw: "x" })])
}
add("none", [])
add("start", [start, finish()])
add("space", [start, delta(" \n"), end, finish()])
add("empty", [start, delta(""), end, finish()])
add("split", [start, delta("🎯"), delta("β"), delta("\\"), delta('"'), delta("\t\n"), end, finish()])
add("replace", [start, delta("a"), E.textEnd({ id, text: "b" }), finish()])
add("replace-empty", [start, delta("a"), E.textEnd({ id, text: "" }), finish()])
add("open", [start, delta("u"), finish()])
add("unclosed", [start, delta("u")])
add("repeat", [start, delta("a"), end, start, delta("b"), end, finish()])
add("blocks", [
  start,
  delta("a"),
  end,
  E.textStart({ id: "u" }),
  E.textDelta({ id: "u", text: "b" }),
  E.textEnd({ id: "u" }),
  finish(),
])
add("reason", [
  E.reasoningStart({ id }),
  E.reasoningDelta({ id, text: "why" }),
  E.reasoningEnd({ id }),
  finish(),
])
add("interleave", [
  start,
  delta("x"),
  E.reasoningStart({ id: "r" }),
  delta("y"),
  E.reasoningDelta({ id: "r", text: "?" }),
  end,
  E.reasoningEnd({ id: "r" }),
  finish(),
])
add("filter-detail", [finish("content-filter", { detail: "refused" })])
add("provider-step", [
  E.stepStart({ index: 0 }),
  start,
  delta("a"),
  end,
  E.stepFinish({ index: 0, reason: "stop" }),
  finish(),
])

add("partial-start", [toolStart, finish()])
add("partial", [toolStart, toolDelta("{"), finish("length")])
add("partial-stop", [toolStart, toolDelta("{"), finish()])
add("partial-end", [toolStart, toolDelta("{"), toolEnd, finish()])
add("partial-no-finish", [toolStart, toolDelta("{")])
add("bad-input", [E.toolInputError({ ...tool, raw: "{" }), finish("tool-calls")])
add("bad-after", [
  toolStart,
  toolDelta("{"),
  toolEnd,
  E.toolInputError({ ...tool, raw: "{" }),
  finish("tool-calls"),
])
add("stream-call", [
  toolStart,
  toolDelta('{"filePath":'),
  toolDelta('"value.js"}'),
  toolEnd,
  call,
  finish("tool-calls"),
])
add("host-missing", [host, finish()])
add("host-no-finish", [host])
for (const type of ["text", "json"])
  add("host-" + type, [
    host,
    E.toolResult({
      ...tool,
      providerExecuted: true,
      result: { type, value: type.endsWith("json") ? { x: 1 } : "v" },
    }),
    finish(),
  ])
add("deny", [call, finish()], { reject: true })
add("deny-length", [call, finish("length")], { reject: true })
add("refusal", [call, finish("tool-calls")], { lastStep: true })
add("last-exception", [call, finish("tool-calls")], { lastStep: true, endsTurnTool: "read" })
add("ends-turn", [call, finish("tool-calls")], { endsTurnTool: "read" })
add("partial-deny", [toolStart, toolDelta('{"filePath":"value.js"}'), toolEnd, call, finish("tool-calls")], {
  reject: true,
})
add("call-filter", [call, finish("content-filter")])
add("call-length", [call, finish("length")])
add("call-no-finish", [call])

const fail = (tag, fields = {}) => new AIError({ reason: new AIError[tag]({ message: "x", ...fields }) })
const policy = { random: 0.375 }
for (const tag of [
  "ContextOverflow",
  "PayloadTooLarge",
  "MediaLimit",
  "RateLimit",
  "InvalidRequest",
  "Timeout",
  "ContentFilter",
  "QuotaExceeded",
]) {
  const streamFailure = fail(tag)
  add(tag, [], { streamFailure })
  add(tag + "-policy", [], { streamFailure, retryPolicy: policy, recoverOverflow: true, recoverMedia: true })
  add(tag + "-after", [start, delta("a")], {
    streamFailure,
    retryPolicy: policy,
    recoverOverflow: true,
    recoverMedia: true,
  })
}
for (const problem of ["unknown", "internal", "incomplete-stream"]) {
  const streamFailure = fail("Provider", { problem })
  add(problem, [], { streamFailure, retryPolicy: policy })
  add(problem + "-after", [start, delta("a"), end], { streamFailure, retryPolicy: policy })
  add(problem + "-no", [], { streamFailure })
}
add("rate-delay", [], { streamFailure: fail("RateLimit", { retryAfterMs: 2345 }), retryPolicy: policy })
add("rate-veto", [], { streamFailure: fail("RateLimit"), retryPolicy: { ...policy, hook: { retry: false } } })
add("ctx-partial", [toolStart, toolDelta("{")], {
  streamFailure: fail("ContextOverflow"),
  recoverOverflow: true,
})
add("partial-retry", [toolStart, toolDelta("{")], { streamFailure: fail("RateLimit"), retryPolicy: policy })
add("unknown-retry", [finish("unknown")], { retryPolicy: policy })
add("filter-retry", [finish("content-filter")], { retryPolicy: policy })
add("continuation", [], {
  streamFailure: fail("Network", { operation: "read", transport: "http", recovery: "retry-full" }),
  recoverContinuation: true,
})

add("step0", [E.stepStart({ index: 0 })])
add("finish0", [E.stepFinish({ index: 0, reason: "stop" })])
for (const [i, t] of [
  "\u00a0",
  "\ufeff",
  "\u2003",
  "\u0085",
  "\u200b",
  "\u2028",
  "\u000b",
  "\u0000",
  "a\u0001z",
  "\r\n",
].entries())
  add("whitespace-" + i, [start, delta(t), end, finish()])
for (const [i, t] of ["é".repeat(1025), "a".repeat(2049), "🫡".repeat(1025), "Ω", "", "{\ntrunc"].entries()) {
  add("badarg-" + i, [E.toolInputError({ ...tool, raw: t }), finish()])
  add("partialarg-" + i, [toolStart, toolDelta(t), finish()])
}
for (const [i, value] of ["no", { a: "b" }, [1, 2], null, false, 0].entries()) {
  for (const type of ["error", "text", "json"])
    add("hosted-" + type + i, [host, E.toolResult({ ...tool, result: { type, value } }), finish()])
  add("scalar-" + i, [E.toolCall({ ...tool, input: value, providerExecuted: true }), finish()])
}

const meta = { openai: { signature: "s", index: 1 } }
add("native-start", [E.textStart({ id, native: meta }), delta("x"), end, finish()])
add("native-delta", [start, E.textDelta({ id, text: "x", native: meta }), end, finish()])
add("native-end", [start, delta("x"), E.textEnd({ id, native: meta }), finish()])
add("native-finish", [finish("stop", { native: meta })])
add("native-host", [E.toolCall({ ...tool, input, native: meta, providerExecuted: true }), finish()])
add("native-reason", [E.reasoningStart({ id, native: meta }), E.reasoningEnd({ id }), finish()])
add("native-unrelated", [finish("stop", { native: { local: { key: 1 } } })])
add("repeatinput", [toolStart, toolStart, toolDelta("{"), toolEnd, finish()])
add("doublefinish", [finish(), finish()])
add("doublefinish-text", [start, delta("a"), end, finish(), finish()])
add("duplicatedcall", [host, host, finish()])
add("empty-delta", [delta("a"), finish()])
add("no-start", [end, finish()])
add("badtoolorder", [toolDelta("x"), finish()])
add("badtoolend", [toolEnd, finish()])
add("start-without-end", [start, delta("a"), E.textStart({ id: "y" }), finish()])
add("after-filter", [finish("content-filter"), start, delta("a"), end, finish()])
add("after-finish", [finish(), start, delta("a"), end])
add("filter-deny", [call, finish("content-filter")], { reject: true })
add("filter-unsettled", [host, finish("content-filter")])
add("filter-partial", [toolStart, finish("content-filter")])
add("filter-empty-detail", [finish("content-filter", { detail: " " })])
add("filter-hook", [finish("content-filter")], {
  retryPolicy: { ...policy, hook: { retry: true, delay: 7 } },
})

add("incomplete-code", [], { streamFailure: fail("Provider", { problem: "incomplete-stream", code: "bad" }) })
add("limit-code", [], { streamFailure: fail("RateLimit", { code: "limited" }) })
add("context-code", [], { streamFailure: fail("ContextOverflow", { code: "long" }) })
add("provider-body", [], { streamFailure: fail("Provider", { problem: "internal", body: "x" }) })
add("provider-network", [], {
  streamFailure: fail("Network", { operation: "read", transport: "http" }),
  retryPolicy: policy,
})
add("context-recover", [], { streamFailure: fail("ContextOverflow"), recoverOverflow: true })
add("rate-only", [], { streamFailure: fail("RateLimit"), retryPolicy: policy })
add("timeout-only", [], { streamFailure: fail("Timeout"), retryPolicy: policy })
add("call-error", [call], { streamFailure: fail("RateLimit"), retryPolicy: policy })
add("call-denied-error", [call], { streamFailure: fail("RateLimit"), retryPolicy: policy, reject: true })
add("host-error", [host], { streamFailure: fail("RateLimit") })
add("unsettled-error", [toolStart], { streamFailure: fail("RateLimit") })
add("error-after-finish", [finish()], { streamFailure: fail("RateLimit"), retryPolicy: policy })

for (const [i, ev] of [
  [],
  [start],
  [start, delta("a")],
  [toolStart],
  [toolStart, toolDelta("{")],
  [host],
  [call],
  [finish()],
  [start, delta("a"), end, finish()],
].entries())
  add("cancel-" + i, ev, { streamInterrupted: true })

add("min-host", [
  E.toolCall({ ...tool, input: {}, providerExecuted: true }),
  E.toolResult({ ...tool, result: { type: "json", value: "" } }),
])
add("min-ws", [start, delta("\u00a0"), finish()])
add("min-end", [start, E.textEnd({ id, text: "\u00a0" }), finish()])
add("min-native", [finish("stop", { native: { openai: { x: 1 } } })])
add("min-bad", [E.toolInputError({ ...tool, raw: "Ω" })])
add("min-partial", [toolStart, toolDelta("Ω")])
add("step-stop", [E.stepStart({ index: 0 }), finish()])
add("stepfinish-stop", [E.stepFinish({ index: 0, reason: "stop" }), finish()])
add("snap-pending", [], { streamInterrupted: true })
add("snap-complete", [], { streamInterrupted: true })
add("partial-limit", [toolStart, toolDelta("a".repeat(2048)), finish()])
add("malformed-limit", [E.toolInputError({ ...tool, raw: "a".repeat(2048) }), finish()])
add("min-retry-hook", [], {
  streamFailure: fail("Timeout"),
  retryPolicy: { ...policy, hook: { retry: false } },
})
add("min-ctx-media", [], { streamFailure: fail("PayloadTooLarge"), recoverOverflow: true })
add("min-rate-ctx", [start, delta("a")], { streamFailure: fail("ContextOverflow"), recoverOverflow: true })
add("min-ctx-hook", [], {
  streamFailure: fail("ContextOverflow"),
  retryPolicy: { ...policy, hook: { retry: true, delay: 2 } },
})
add("min-retry-output", [start], { streamFailure: fail("RateLimit"), retryPolicy: policy })
add("min-refuse", [call], { reject: true })
add("min-last", [call], { lastStep: true })
add("min-host-fail", [host, E.toolResult({ ...tool, result: { type: "error", value: "refused" } }), finish()])
add("min-step-usage", [
  E.stepFinish({ index: 0, reason: "stop", usage: { inputTokens: 12, outputTokens: 2 } }),
  finish(),
])
