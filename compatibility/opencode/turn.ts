import { permissions } from "../permissions.mjs"
import { setSystemTime } from "bun:test"
import { readFileSync, writeFileSync } from "node:fs"
import { execFileSync } from "node:child_process"

const { OUT, REPO, FLOW } = process.env
const names = FLOW === "approved" ? ["read", "edit", "test", "stop"] : ["denied"]
const tapes = names.map((name) => JSON.parse(readFileSync(OUT + "/" + name + "/input.json", "utf8")))
const rows = []
const emit = (row) => rows.push(JSON.stringify(row))
const input = tapes[0].messages[0].content[0].text
const file = REPO + "/value.js"

scenario("capture the session", function* (s) {
  setSystemTime(new Date(1700000000000))
  let message = 0
  let event = 0
  SessionMessage.ID.create = () => SessionMessage.ID.make("msg_turn_" + ++message)
  Event.ID.create = () => Event.ID.make("evt_turn_" + ++event)
  const questions = yield* Queue.unbounded()
  const publish = s.bus.publish
  s.bus.publish = (definition, data, options) =>
    Effect.suspend(() => {
      const { type, durability, durable } = definition
      emit({ publish: [{ type, durability, durable }, data] })
      const result = publish(definition, data, options)
      if (type !== "permission.asked") return result
      return result.pipe(Effect.tap(() => Queue.offer(questions, data.id)))
    })

  const tools = yield* Tool.Service
  const register = (name, fields) => ({
    name,
    description: name,
    input: Schema.Struct(fields),
    output: Schema.Struct({ text: Schema.String }),
    execute: (args, context) =>
      Effect.gen(function* () {
        const tape = tapes.find((t) => t.events.some((e) => e.id === context.id))
        expect(tape.events.find((e) => e.id === context.id).input).toEqual(args)
        const decision = tape.decision
        const permission = yield* Permission.Service
        yield* permission.assert(
          {
            id: decision.id,
            sessionID,
            agent: context.agent,
            action: name,
            resources: [args.filePath ?? args.command],
            source: { type: "tool", messageID: context.messageID, id: context.id },
          },
          { aliases: {} },
        )
        if (name === "edit")
          writeFileSync(file, readFileSync(file, "utf8").replace(args.oldString, args.newString))
        const text =
          name === "bash"
            ? execFileSync(process.execPath, ["test.js"], { cwd: REPO, encoding: "utf8" })
            : readFileSync(file, "utf8")
        expect(text).toBe(tape.toolResult.content[0].text)
        return { output: { text }, content: text }
      }).pipe(Effect.provideService(Permission.Service, decisions)),
  })
  const services = yield* Layer.build(permissions(s.bus, "build"))
  const decisions = Context.get(services, Permission.Service)
  yield* Effect.forkScoped(
    Effect.forever(
      Effect.gen(function* () {
        const requestID = yield* Queue.take(questions)
        const { reply } = tapes.find((t) => t.decision?.id === requestID).decision
        yield* decisions.reply({ requestID, reply })
      }),
    ),
  )
  yield* transformTools(
    tools,
    {
      read: register("read", { filePath: Schema.String }),
      edit: register("edit", { filePath: Schema.String, oldString: Schema.String, newString: Schema.String }),
      bash: register("bash", { command: Schema.String }),
    },
    { codemode: false },
  )
  yield* s.llm.push(
    ...tapes.map((t) => t.events.map((e) => (e.type === "finish" ? StreamEvent.finish(e) : e))),
  )
  yield* s.runPrompt(input).pipe(
    Effect.exit,
    Effect.tap((exit) => Effect.sync(() => emit({ exit }))),
  )
  expect(s.requests.length).toBe(tapes.length)
  writeFileSync(OUT + "/" + FLOW + ".jsonl", rows.join("\n") + "\n")
})
