// Test registration from compatibility/opencode/turn.ts. Run after Permission.assert.
import { execFileSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import assert from "node:assert/strict"
import stimuli from "./events.json"

const [id, name, raw, before] = process.argv.slice(2)
const args = JSON.parse(raw)
const call = stimuli.flat().find(e => e.type === "tool-call" && e.id === id)
assert.equal(call.name, name)
assert.deepEqual(args, call.input)
assert.ok(["read", "edit", "bash"].includes(name))
assert.ok(["export default 1\n", "export default 2\n"].includes(before))
const repo = mkdtempSync(import.meta.dir + "/tool-")
try {
  const file = repo + "/value.js"
  writeFileSync(file, before)
  if (name === "edit") {
    writeFileSync(file, readFileSync(file, "utf8").replace(args.oldString, args.newString))
  }
  if (name === "bash") {
    assert.equal(args.command, "bun test.js")
    writeFileSync(repo + "/test.js", 'import value from "./value.js"\nif (value !== 2) throw Error("wrong value")\nconsole.log("ok")\n')
  }
  const text = name === "bash"
    ? execFileSync(process.execPath, ["test.js"], { cwd: repo, encoding: "utf8", env: {} })
    : readFileSync(file, "utf8")
  console.log(JSON.stringify({ content: [{ type: "text", text }], metadata: { truncated: false } }))
} finally {
  rmSync(repo, { recursive: true })
}
