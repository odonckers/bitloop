// Run in the pinned fork's packages/cli. Only the RPC envelopes are local.
import { Effect } from "effect"
import { ACPPrompt } from "./src/acp/prompt"
import { ACPTranslate } from "./src/acp/translate"
import { ACPPermission } from "./src/acp/permission"

const sessionId = "ses_live"
const ctx = { sessionID: sessionId, cwd: process.env.PROJECT, childUpdates: false, compaction: false }
if (process.env.SLASH_CASES) {
  for (const text of JSON.parse(process.env.SLASH_CASES)) {
    const result = await Effect.runPromise(ACPPrompt.prepare({ commands: [], skills: [] }, [{ type: "text", text }]))
    console.log(JSON.stringify([result.text, Boolean(result.slash)]))
  }
  process.exit(0)
}
const prepared = await Effect.runPromise(ACPPrompt.prepare({ commands: [], skills: [] }, [
  { type: "text", text: "intro" }, { type: "text", text: '雪\n"quoted"' },
]))
if (prepared.text !== 'intro\n雪\n"quoted"') throw Error("prompt bytes")
const send = frame => console.log(JSON.stringify({ jsonrpc: "2.0", ...frame }))
const connection = {
  requestPermission: params => Effect.sync(() => {
    send({ id: "per_1", method: "session/request_permission", params })
    return { outcome: { outcome: "selected", optionId: "once" } }
  }),
}
let state = ACPTranslate.initial
async function event(type, data) {
  const folded = ACPTranslate.fold(state, { type, data: { sessionID: sessionId, ...data } }, ctx)
  state = folded.state
  for (const output of folded.outputs) {
    if (output._tag === "SessionUpdate") send({ method: "session/update", params: { sessionId, update: output.update } })
    if (output._tag === "PermissionAsk")
      await Effect.runPromise(ACPPermission.ask({ ...output, ...ctx, connection, clientSessionID: sessionId }))
  }
}
const tokens = { input: 0, output: 0, reasoning: 0, cache: { read: 0, write: 0 } }
const id = "call_r"
await event("session.inbox.delivered", { inboxID: "msg_u" })
await event("session.tool.input.started", { id, name: "read" })
await event("session.tool.called", { id, input: { path: "note.txt" } })
// The adapter exposes no saved grants until botd can persist them.
await event("permission.asked", { id: "per_1", action: "read", resources: ["note.txt"],
  save: process.env.OFFER_SAVE === "yes" ? ["*"] : undefined,
  source: { type: "tool", id, messageID: "msg_0" } })
const file = await Bun.file(ctx.cwd + "/note.txt").text()
if (!/^[^\n]+\n$/.test(file)) throw Error("expected one line")
await event("session.tool.success", { id, content: [{ type: "text", text: `Read file note.txt, lines 1-1\n1: ${file.slice(0, -1)}` }],
  metadata: { truncated: false } })
await event("session.step.ended", { finish: "tool-calls", tokens })
await event("session.text.delta", { assistantMessageID: "msg_1", delta: "answer" })
await event("session.step.ended", { finish: "stop", tokens })
send({ id: 3, result: ACPTranslate.response(state, sessionId, "succeeded") })
