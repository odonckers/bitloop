// Inserted into the pinned tools oracle. Compare before returning native bytes to tools.
let mode, feedback, savedInput
let configured = [{ action: "*", resource: "*", effect: "ask" }]
let savedRules = []
let checked = 0
function comparePermission(op, input, options, answer, start) {
  const id = "per_" + serial
  const reply = json({ requestID: id, reply: mode, message: feedback })
  const child = Bun.spawnSync({
    cmd: [process.env.PROBE, root, id, op, mode, reply, json(configured), json(savedRules), savedInput ?? ""],
    stdin: Buffer.from(input + "\n" + options + "\n"),
    stderr: "inherit",
  })
  assert.equal(child.exitCode, 0)
  const publications = events.slice(start).map(publish => json({ publish }) + "\n").join("")
  assert.deepEqual(child.stdout, Buffer.from(publications + json(answer)))
  checked++
  return child.stdout.subarray(Buffer.byteLength(publications))
}

const extraCases = Effect.fnUntraced(function* (service) {
  const [, input, options] = traces[0].queries[0].split("\n")
  const alias = root + "/value.js"
  const rule = (resource, effect) => ({ action: "read", resource, effect })
  const run = Effect.fnUntraced(function* (op) {
    const raw = JSON.parse(input)
    const id = "per_" + serial
    events = []
    asked = Deferred.makeUnsafe()
    if (mode === "always") {
      yield* Effect.forkScoped(Deferred.await(asked).pipe(
        Effect.flatMap(requestID => service.reply({ requestID, reply: mode })),
      ))
    }
    const answer = op === "allows" ? yield* service.allows(raw, JSON.parse(options)) :
      yield* Effect.exit(service.assert({ ...raw, id }, JSON.parse(options)))
    comparePermission(op, input, options, answer, 0)
    return answer
  })
  serial = "save"
  mode = "always"
  feedback = undefined
  assert.equal((yield* run("assert"))._tag, "Success")
  assert.equal(savedInput, '{"projectID":"global","action":"read","resources":["*"]}')
  savedRules = [{ action: "read", resource: "*" }]
  mode = "once"
  assert.equal(yield* run("allows"), true)
  assert.equal((yield* run("assert"))._tag, "Success")
  configured = [rule("value.js", "allow"), rule(alias, "deny")]
  assert.equal(yield* run("allows"), false)
  assert.equal((yield* run("assert")).cause.reasons[0].error._tag, "Permission.BlockedError")
  configured.reverse()
  assert.equal(yield* run("allows"), true)
  assert.equal((yield* run("assert"))._tag, "Success")
  assert.equal(checked, 40)
  console.log(checked, "permission callbacks matched raw publications and answers")
})
