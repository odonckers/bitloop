# Incremental session handoff

After nextRequest, pass the actual request to the provider. For each
batch from runner.drain, send its publications once and retain them via
`runner.outer.observe(mut session, move batch)?`. Follow the [permission and settlement protocol](../README.md#incremental-consumer). At EOF use
`runner.finish(mut stream, exit, mut session.policy)?`. Pass that result
once to `runner.outer.acceptSettled(mut session, runner.outer.Tape { input: header }, move result, interruptor)?`.
Use the original stream header and supply Tape.clock on retry. Pass None
unless the cancellation source was observed on rejection. Only deliver
the unsent tail of session.replay.events. Stop on session.exit or error.
Do not call acceptAttempt after draining. The session retains its policy
across attempts and resets it at the next logical step.

The [session comparison](README.md#whole-session-comparison) checks complete turns against OpenCode. Run `blood test --engine vm` in `runner/` for the drained-result regression. It checks that the result is projected once. Transport, permission authority and execution stay external.
