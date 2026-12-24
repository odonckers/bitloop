// Appended to the setup from the pinned core/test/session-search.test.ts.
import { writeFileSync } from "node:fs"
import { Plugin } from "../src/tool/plugin/session-search"
import { Flag } from "../src/flag"

it.effect("literal OR distinguishes the two search contracts", () =>
  Effect.gen(function* () {
    const { addSession, addMessages, buildIndex } = yield* setup
    for (const [id, text] of [["both", "ember OR cobalt"], ["one", "ember"]]) {
      yield* addSession({ id, title: id })
      yield* addMessages(id, [user(id, text)])
    }
    yield* buildIndex
    const tools = []
    yield* Plugin.effect({
      location: { project: { id: Project.ID.global } },
      tool: { transform: f => Effect.sync(() => f({ add: tool => tools.push(tool) })) },
    }).pipe(Effect.provideService(Flag.Service, { current: () => ({ sqlite_fts: { enabled: true } }) }))

    const tool = tools.find(t => t.name === "search")
    const input = { query: "ember OR cobalt" }
    const { output } = yield* tool.execute(input)
    const name = tool.options.namespace + "." + tool.name
    expect(name).toBe("opencode.session.search")
    const fixed = process.env.STAGE === "candidate"
    expect(output.results.map(r => r.sessionID)).toEqual(fixed ? ["ses_both"] : ["ses_both", "ses_one"])
    expect(tool.description.includes("AND, OR, NOT")).toBe(!fixed)
    const out = process.env.OUT
    writeFileSync(out + "/description", tool.description)
    writeFileSync(out + "/result", JSON.stringify(output))
    writeFileSync(out + "/call", JSON.stringify({ name, input }))
  }),
)
