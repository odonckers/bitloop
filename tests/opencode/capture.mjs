// Run only in a disposable copy of the pinned fork. See README.md.
import { strict as assert } from "node:assert"
import { mkdtempSync, readFileSync, writeFileSync, existsSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import { execFileSync } from "node:child_process"
import { StreamEvent } from "@opencode/ai/effect"
import { createStreamEventPublisher } from "@opencode/core/session/runner/publish-stream-event"
import { Effect } from "effect"

const calls = [
  ["read", { path: "heme-input.txt" }],
  ["edit", { path: "heme-proof.txt", text: "approved\n" }],
  ["test", { path: "heme-proof.txt", equals: "approved\n" }],
]

async function capture(deny) {
  const cwd = mkdtempSync(join(tmpdir(), "heme-ref-"))
  const input = join(cwd, "heme-input.txt")
  const proof = join(cwd, "heme-proof.txt")
  try {
    execFileSync("git", ["init", "-q"], { cwd })
    writeFileSync(input, "ready\n")
    const events = []
    const step = (assistantMessageID) => createStreamEventPublisher({
      publish: (definition, data) => Effect.sync(() => {
        events.push({ type: definition.type, data })
        return { id: "evt_" + events.length, type: definition.type, data }
      }),
    }, {
      sessionID: "ses_heme", assistantMessageID, agent: "build",
      model: { id: "fixture", providerID: "synthetic" }, metadataKey: "fixture", started: 0,
    })
    const publisher = step("msg_heme")
    const emit = (event) => Effect.runPromise(publisher.publish(event))
    for (const [i, [name, args]] of calls.entries()) {
      const id = "tool-" + (i + 1)
      await emit(StreamEvent.toolInputStart({ id, name }))
      const text = JSON.stringify(args)
      for (const part of [text.slice(0, 5), text.slice(5)]) {
        await emit(StreamEvent.toolInputDelta({ id, name, text: part }))
      }
      await emit(StreamEvent.toolInputEnd({ id, name }))
      await emit(StreamEvent.toolCall({ id, name, input: args }))
      const reject = deny && name === "edit"
      // Host decisions are fixture inputs, outside the OpenCode publisher.
      events.push({ type: "host.decision", id, request: "grant-" + (i + 1), allow: !reject })
      if (reject) {
        await Effect.runPromise(publisher.failTool(id, { type: "tool.execution", message: "Denied" }))
        break
      }
      if (name === "read") assert.equal(readFileSync(input, "utf8"), "ready\n")
      if (name === "edit") writeFileSync(proof, args.text, { flag: "wx" })
      if (name === "test") assert.equal(readFileSync(proof, "utf8"), args.equals)
      const result = { type: "text", text: name + " ok" }
      await Effect.runPromise(publisher.toolExecution(id, name, { content: [result] }))
    }
    assert.equal(existsSync(proof), !deny)
    await emit(StreamEvent.finish({ reason: "tool-calls", usage: { nonCachedInputTokens: 6, outputTokens: 2 } }))
    const record = publisher.record()
    assert.equal(record.needsContinuation, true)
    events.push({ type: "provider.finish", ...record.finish })
    const final = step("msg_answer")
    const text = deny ? "Denied" : "test ok"
    for (const event of [
      StreamEvent.textStart({ id: "answer" }),
      StreamEvent.textDelta({ id: "answer", text }),
      StreamEvent.textEnd({ id: "answer" }),
      StreamEvent.finish({ reason: "stop", usage: { nonCachedInputTokens: 2, outputTokens: 1 } }),
    ]) await Effect.runPromise(final.publish(event))
    assert.equal(final.record().needsContinuation, false)
    events.push({ type: "provider.finish", ...final.record().finish })
    // Probe two more invariants on an isolated publisher, outside the golden turn.
    const trace = events.slice()
    const probe = step("msg_probe")
    const call = StreamEvent.toolCall({ id: "repeat", name: "edit", input: calls[1][1] })
    await Effect.runPromise(probe.publish(call))
    await assert.rejects(Effect.runPromise(probe.publish(call)), /Duplicate tool call/)
    const interrupted = { type: "aborted", message: "Tool execution interrupted" }
    await Effect.runPromise(probe.failUnsettledTools(interrupted))
    await Effect.runPromise(probe.failUnsettledTools(interrupted))
    assert.deepEqual(events.slice(trace.length).map((e) => e.type), [
      "session.step.started", "session.step.first-token", "session.tool.input.started",
      "session.tool.input.ended", "session.tool.called", "session.tool.failed",
    ])
    return trace
  } finally {
    rmSync(cwd, { recursive: true })
  }
}

for (const deny of [false, true]) {
  const events = await capture(deny)
  assert.deepEqual(await capture(deny), events)
  for (const event of events) console.log(JSON.stringify(event))
}
