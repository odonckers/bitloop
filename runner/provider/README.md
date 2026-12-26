# Offline provider stream

Use the [stream comparison](#executable-comparison) to check event order and interruption with TestLLM. For HTTP framing and TLS use the separate [Chat Completions test](chat/README.md#reproduction).

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](../LICENSE.opencode).

| Source | Responsibility |
| --- | --- |
| packages/ai/src/route/client.ts, StreamMethod | AI.Service.stream takes an LLMRequest and optional StreamOptions, and yields StreamEvent or AIError. |
| packages/core/src/session/runner/step.ts, providerStream and stream exit | Provide the prepared context or an empty context. Consume in order through EOF, even after finish. Distinguish success, AIError and interrupt. |
| packages/ai/src/testing.ts, TestLLM.layer | Offline implementation used by the executable comparison. TestLLM observes requests and ignores options, so the test also checks options at AI.Service.stream entry. |

## Blood contract

Import `runner.provider` in the runner package. A caller providing the `AI` service can use

```blood
let call = runner.provider.prepared(prepared_json, .None)?
let stream = runner.provider.start(metadata, call)?
let terminal = runner.provider.pump(mut stream, call)?
let result = runner.provider.complete(mut stream, terminal, observed, mut policy)?
```

- `prepared(input: str, context: Option<u64>) -> Prepared` extracts the original request and optional options object from compact JSON such as the output of `runner.request.prepare`. The request port is optional. Direct callers can construct `Prepared { request, options, context }`. Use validated unique-key JSON. The context is a layer-owned handle. None selects the empty context.
- `AI.stream(request, options, context)` opens one stream and returns an opaque u64 handle. `AI.pull(mut handle)` yields `Read.Event(raw)`, `Read.Eof`, `Read.Failed(raw)` or `Read.Interrupted(fiberId)`. The layer must bind the context for all reads. `AI.close(handle)` releases it. The split into open, pull and close represents the Effect stream lifetime in Blood.
- `start` derives the metadata key from `request.model.api.metadataKey ?? request.model.provider`. It does not open the AI handle. [Pump](pump.md) owns the handle and delivers publications before another read. `complete` consumes a terminal Read and the snapshot poll result (`Option<bool>`). For a deferred tool use `runner.hold` after EOF instead. Keep one policy per logical `runStep`.
- For buffered comparison, `drain` closes on every exit after open. It returns `Drained` with a raw JSON array string and one `Exit`. It never interprets finish reasons. A malformed event or adapter failure propagates as `std.json.Bad` or `runner.Unsupported`, separately from AIError.
- `attempt(input: str, stream: Drained, mut policy: runner.retry.Policy) -> runner.Attempt` takes the [runner metadata](../README.md) without events, streamFailure or streamInterrupted. It adds events and, on failure, streamFailure or, on interruption, streamInterrupted and fiberId. A conflicting existing fiberId is rejected. It calls `runner.attempt_with_policy` once. The caller retains policy ownership across attempts. Permissions, tools, retry decisions and finish mapping stay in the runner.

## Executable comparison

Complete the [OpenCode setup](../differential/README.md#prepare-opencode). In the same shell, from the Heme root, run the following on a host that allows reading a child’s `/proc/PID/wchan`.

```sh
bash runner/provider/verify.sh "$fork" "$root/compatibility/opencode"
```

The test driver lives outside the production build. It uses a private pipe between the native test process and Bun. The native layer emits the forwarded request, options and context handle. A missing option or context uses JSON null on this pipe only. Bun checks bytes before passing the call into SessionStep with TestLLM. The stream tap writes each event on its own line. EOF means success. An AIError object or numeric fiber ID carries an exceptional exit. The interrupt case checks the executing Effect fiber ID against the observed stream cause. The driver compares raw event array, terminal bytes and complete runner JSONL, including final LF. The recorded stop must also match the recorded trace exactly. No network provider, database, shell tool or permission callback runs.

The native checks include eleven stream cases and eight pump cases with exact byte comparison. Both distinguish a pending start snapshot from a completed one on interruption.

## Qualification and rollback

- The buffered API remains available. Incremental delivery requires a layer that can wake blocked reads, and a host that observes snapshot completion at interruption. The test pipe and separate cancellation descriptor exercise those boundaries on Linux.
- Only JSON-serializable request and options data and a test context marker are qualified. Effect middleware functions, real service contexts, provider transport, mixed causes, defects and unsupported runner events or AIError variants remain unqualified.
- If a layer cannot wake a blocked pull, stop the test and use the buffered API for complete inputs.
