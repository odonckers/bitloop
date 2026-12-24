# Incremental session handoff

After nextRequest, pass the actual request to the provider. For each
batch from runner.drain, send its publications once and retain them via
`runner.outer.observe(mut session, move batch)?`. Follow the parent
runner's permission and settlement protocol. At EOF use
`runner.finish(mut stream, exit, mut session.policy)?`. Pass that result
once to `runner.outer.acceptSettled(mut session, runner.outer.Tape { input: header }, move result, interruptor)?`.
Use the original stream header and supply Tape.clock on retry. Pass None
unless the cancellation source was observed on rejection. Only deliver
the unsent tail of session.replay.events. Stop on session.exit or error.
Do not call acceptAttempt after draining. The session retains its policy
across attempts and resets it at the next logical step.

Verified with parent 1e71db8221d3149fe669aed4746e88d67bb62554 and
OpenCode 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac, runner/llm.ts
runStep and runner/step.ts attempt. From the combined runner package run
`blood check`, `blood test --engine vm` and `blood test --engine native`.
The drained-result regression checks one projection without replay.
Transport, permission authority and execution stay external. Revert
this commit after detaching incremental callers to return to tape replay.
