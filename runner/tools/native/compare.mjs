      restore(before)
      const requestID = "per_" + index
      const answer = ["close", "unattended"].includes(reply) ? reply : json({ requestID, reply, message })
      const actual = Bun.spawnSync([process.env.NATIVE, root, json({ ...args, definitions: [...definitions] }), requestID, answer])
      assert.equal(actual.exitCode, 0, actual.stderr.toString())
      const publications = events.map((publish) => json({ publish }) + "\n").join("")
      assert.deepEqual(actual.stdout, Buffer.from(publications + expected.exit))
      assert.deepEqual(files(), expected.after)
      if (index === cases.length - 1) console.log(cases.length, "native host comparisons matched")
