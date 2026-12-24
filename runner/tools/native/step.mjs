          const requestID = "per_" + name
          const answer = json({ requestID, reply: decision.reply })
          const call = json({ ...args, definitions: [...definitions] })
          const child = Bun.spawnSync([process.env.NATIVE, root, call, requestID, answer])
          assert.equal(child.exitCode, 0, child.stderr.toString())
          const lines = child.stdout.toString().split("\n")
          const bytes = lines.pop()
          assert.equal(bytes, expectedExit)
          const publications = JSON.parse(expected.events).filter(([e]) => e.type.startsWith("permission."))
          assert.deepEqual(child.stdout, Buffer.from([...publications.map(publish => json({ publish })), expectedExit].join("\n")))
          for (const line of lines) {
            const [definition, data] = JSON.parse(line).publish
            yield* bus.publish(definition, data)
          }
