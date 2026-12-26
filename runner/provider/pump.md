# Incremental provider pump

Use the pump to deliver publications before reading the next event. The host must be able to wake a blocked read.

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](../LICENSE.opencode).

The source boundary is StreamMethod in `packages/ai/src/route/client.ts`.
The pull loop follows providerStream in `packages/core/src/session/runner/step.ts`.
It delivers through the runner's port of `packages/core/src/session/runner/publish-stream-event.ts`.
The oracle uses TestLLM from `packages/ai/src/testing.ts` and executes SessionStep.

## Calling contract

```blood
let stream = runner.provider.start(header, call)?
let read = runner.provider.pump(mut stream, call)?
let result = runner.provider.complete(mut stream, read, observed, mut policy)?
```

- Supply an open `runner.Stream` with no pending publications and a [Prepared](README.md) call. Bind the model metadata key in the header when using native event metadata. The caller creates the stream with `runner.begin` or a wrapper that prepares this header.
- Provide `runner.provider.AI` and `runner.provider.Publications`. The pump opens one AI handle, forwards request, options and context, and closes the handle on return or failure. Each complete event goes to `runner.feed`. Every row from `runner.drain` goes to `Publications.publish(row: runner.Publication)` synchronously before another pull. A finish event does not terminate the read loop.
- The returned `runner.provider.Read` is terminal. Map `.Eof` to `{}`, `.Failed(raw)` to streamFailure with the original AI.Error object, and `.Interrupted(id)` to streamInterrupted true with fiberId and, before the first publication, the host's snapshotReady. Pass the exit fields to `runner.finish` with the caller's retry policy. Deliver its remaining rows once. The caller owns deferred tools and permission suspension.
- An adapter or publication failure propagates as `runner.Unsupported` or `std.json.Bad`. Stop and discard the stream on these failures. The pump has already drained the current batch and cannot replay undelivered rows. The host must provide a sink that can accept the publications or abort the attempt.

## Reproduction

Run the [provider comparison](README.md#executable-comparison). It exercises both the buffered stream and the pump.

## Evidence and limits

The test-only native entry uses the runner's definition serializer. A read barrier
on stdout lets Bun compare every publication prefix against the real bus before
sending the next event. The final comparison includes the remaining publications,
outcome or Effect cause and trailing LF. The recorded stop must match the saved trace.
There is no sorting, rewriting of IDs or filtering of publications.

The Linux test layer waits in poll on the event pipe and a separate cancellation
FIFO. In the cancellation cases the TestLLM source suspends on Effect.never.
The test confirms the child is sleeping in poll, signals the FIFO with stdin
still open and interrupts the upstream attempt fiber. The interrupting fiber ID
is measured before the attempt. No fabricated StreamEvent represents cancellation.

The eight cases cover the recorded stop, output
after finish, failure during output and after finish, and cancellation before a
snapshot, after a snapshot, after a leading delta and with a pending delta.

The AI layer must wake a blocked pull and report interruption. The pump cannot
preempt an arbitrary blocking layer. The test qualifies cancellation between
complete events only. Partial transport frames, simultaneous readiness, real
network connections, live timers, tool execution and publication recovery remain
unqualified. Only the disposable test manifest enables poll and read. The signal carries the snapshot readiness observed at interruption.
