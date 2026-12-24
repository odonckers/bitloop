// Record only the ACP payloads. The peer supplies the JSON-RPC envelope.
import { Effect } from "effect"
import { ACPPermission } from "./src/acp/permission"
import { ACPTranslate } from "./src/acp/translate"

const ctx = { sessionID: "ses_runner_test", cwd: process.env.PROJECT, childUpdates: false, compaction: false }
let state = ACPTranslate.initial
const send = value => console.log(JSON.stringify(value))
const connection = {
  requestPermission: request => Effect.sync(() => {
    send(request)
    return { outcome: { outcome: "selected", optionId: process.env.FLOW === request.toolCall.name || (process.env.FLOW === "test" && request.toolCall.name === "bash") ? "reject" : "once" } }
  }),
}

for (const line of (await Bun.file(process.env.TRACE).text()).trimEnd().split("\n")) {
  const row = JSON.parse(line)
  if (row.request) continue
  if (row.exit) {
    send(ACPTranslate.response(state, ctx.sessionID, row.exit._tag === "Failure" ? "interrupted" : "succeeded"))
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
