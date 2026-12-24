// Record only the ACP payloads. The peer supplies the JSON-RPC envelope.
import { Effect } from "effect"
import { ACPPermission } from "./src/acp/permission"
import { ACPTranslate } from "./src/acp/translate"

const ctx = { sessionID: "ses_reference", cwd: process.env.PROJECT, childUpdates: false, compaction: false }
// SessionStep begins after inbox delivery.
let state = { ...ACPTranslate.initial, started: true }
const send = value => console.log(JSON.stringify(value))
const connection = {
  requestPermission: request => Effect.sync(() => {
    send(request)
    return { outcome: { outcome: "selected", optionId: process.env.REPLY } }
  }),
}

for (const line of (await Bun.file(process.env.TRACE).text()).trimEnd().split("\n")) {
  const row = JSON.parse(line)
  if (!row.publish) {
    send(ACPTranslate.response(state, ctx.sessionID, row.failure ? "interrupted" : "succeeded"))
    continue
  }
  const [definition, data] = row.publish
  const folded = ACPTranslate.fold(state, { type: definition.type, data }, ctx)
  state = folded.state
  for (const output of folded.outputs) {
    if (output._tag === "SessionUpdate") send({ sessionId: ctx.sessionID, update: output.update })
    if (output._tag === "PermissionAsk") {
      await Effect.runPromise(ACPPermission.ask({ ...output, ...ctx, connection, clientSessionID: ctx.sessionID }))
    }
  }
}
