# OpenCode runner preview

## Reproduce

Replay a denied edit from the **Heme repository root**. On Linux x86-64 use a shell, `mktemp`, `cmp`, `cat`, the Blood 0.0.22 SDK and a working native C toolchain (tested with Clang 19). Put `blood` and `clang` on PATH. Use a writable checkout and a temporary directory that allows execution. The build and trace stay in the directory created by `mktemp`.

The checkout includes the input and expected output. Once the tools are installed this runs offline, without Python, Bun, a provider key, a daemon or a second checkout.

```sh
(
  set -eu
  lab=$(mktemp -d)
  (cd runner && blood build -o "$lab/step")
  case_dir=compatibility/opencode/denied
  "$lab/step" < "$case_dir/input.json" > "$lab/actual.jsonl"
  cmp "$case_dir/trace.jsonl" "$lab/actual.jsonl"
  cat "$lab/actual.jsonl"
)
```

The build may print its output path. Success means `cmp` stays silent and the trace ends in `Interrupt`. Look for `permission.replied` with `"reply":"reject"`, then `session.tool.failed` with `"executed":false`. The synthetic user declined the edit to `value.js`. No tool runs. A matching denial exits zero.

If the build fails, check `blood --version` and `clang --version`. For a versioned compiler set `BLOOD_CC` to its path. A parse error means the runner could not read the attempt. Feed it the complete `input.json`, including the recorded decision. If `cmp` reports a difference, check that the runner and fixtures come from the same checkout. Keep the expected bytes unchanged.

## Compare recordings

Add Python 3 (standard library only) to check all cases. From the Heme root run

```sh
(
  set -eu
  lab=$(mktemp -d)
  python3 compatibility/opencode/verify.py
  cd runner
  blood check
  blood test --engine vm
  blood build -o "$lab/step"
  python3 compare.py "$lab/step" ../compatibility/opencode
)
```

Expect six complete matches and five publication matches ending with `rejected/denied`. The [fixture table](../compatibility/opencode/README.md#consume-offline) explains each outcome. The comparator checks raw JSONL including the final newline. For the two turns it supplies fixture IDs, model, clock and truncation metadata and checks only the step publications.

- [Compare whole sessions](outer/README.md#whole-session-comparison) to include outer requests, history and exits.
- [Run synthetic attempts against OpenCode](differential/README.md#run-from-heme) to test inputs beyond the recordings.
- [Regenerate recordings](../compatibility/opencode/README.md#reproduce) to review a reference change.

## Source

This package ports a deterministic subset of [SessionStep.make().attempt](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/step.ts) and [createStreamEventPublisher](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/publish-stream-event.ts) to Blood. The fork and [upstream](https://github.com/anomalyco/opencode/commit/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](LICENSE.opencode).

For [direct comparisons](differential/README.md#check-step-and-permission-events), the test drivers run OpenCode itself with synthetic streams. Before changing the pin, review the source and notice, regenerate the recordings twice and rerun the differential tests.

## Incremental consumer

Call `runner.begin(header)` with the same metadata without events, decisions, tool results or provider exit fields. For each complete StreamEvent JSON string call `runner.feed(mut stream, event)`. Call `runner.drain(mut stream)` whenever publications can be delivered. The returned Vec owns those publications. Read through EOF even after finish. The host must stop reading and dispose of the stream on malformed input.

At EOF call `runner.finish(mut stream, exit, mut policy)`. Exit is compact JSON with {} for success or streamFailure containing the raw AI.Error. Interruption takes streamInterrupted true and fiberId, plus snapshotReady before the first publication. `runner.cancel(mut stream, fiber_id, mut policy)` is shorthand when snapshot readiness is already known. The terminal Attempt contains only undrained publications and the outcome or failure.

For one deferred local tool, call `runner.hold(mut stream, request_id)` at EOF and drain through permission.asked. Suspend until botd responds. Forward a trusted compact `{"requestID":"per_edit","reply":"once"}` or reject through `runner.reply(mut stream, answer)`. Only true resumes a successful assertion. The host checks authority and supplies toolResult to finish, or supplies fiberId on a false reply. Cancellation retires the assertion without authorizing a tool. These functions own no transport or execution capability. The replay-only path accepts recorded tool outcomes independently for upstream fixtures with a direct callback.

## Scope

`runner.main` reads one UTF-8 JSON input (up to 4 MiB) from stdin and writes publications and a terminal result as JSONL to stdout.

`runner.attempt(input: str)` returns an `Attempt` with ordered `Publication` entries (`kind` and compact JSON `data`) and exactly one nonempty JSON string, `outcome` or `failure`. It fails with `std.json.Bad` or `runner.Unsupported` on invalid or unsupported input. Use validated, unique-key tapes. Input supplies session and assistant IDs, agent, model reference, clock, optional interrupt fiber ID, costs, last-step status, ordered provider events and the recorded decision and tool result where applicable. Messages are opaque. No prompt dispatch, provider calls, grants, tool execution, ACP or Wire code runs here.

- `publisher.blood` and `tools.blood` fold fragments, tool state and terminal events. The clock stays fixed and the leading delta precedes a trailing batch.
- `metadata.blood` selects the native object using `metadataKey` (resolved model API metadata key, falling back to its model provider) and merges fragment fields in insertion order. Excerpts count UTF-16 units. A cutoff inside a surrogate pair is unsupported. For interruption before the first event, supply `snapshotReady` from the snapshot fiber poll at the interrupt. A missing observation or missing key for native data fails explicitly.
- [Outer drain](outer/README.md) replays local session transitions. Its tests check the lifetime of retry state across steps.
- `step.blood` settles the provider stream before the local result, as the reference's deferred executor requires. It selects the upstream outcome or failure. [Usage](usage.md) supplies the recorded cost and token counts.
- `adapter.blood` serializes the same definition fields and data as the capture. It passes one recorded local call through [Permission](permission/README.md) under the fixture's ask rule. A declined assertion goes through [Prepared.executeTool](request/README.md). Other profiles and feedback fail closed at this boundary. The outer caller owns request preparation via `runner.request.prepare(kind, input)`. The host owns the decision. The input supplies the interrupting fiber ID.
- `failures.blood` consumes the retry callback result or delegates to the [retry policy](retry.md). Create one `runner.retry.make()` per logical step inside `runStep` (upstream `runner/llm.ts:308–316`). Reuse it only across attempts of that step. Pass it to `runner.attempt_with_policy(input, mut policy)` with a recorded `retryPolicy.random` and optional hook result and clock (`hook`, `now`). Live hooks and provider-specific error bodies outside the checked set remain unqualified.

## Lint scope

Run `blood lint` in `runner/`. Expect a nonzero status. The one-attempt entry point leaves public functions outside its call graph, including functions exercised by separate test drivers. Review `unwired_export` and API diagnostics independently of byte comparisons. Keep one mutable retry policy per logical step to avoid copying its counters.

## Qualification and rollback

- [Provider](provider/README.md) qualifies deterministic TestLLM streams, with [pump](provider/pump.md) delivery before the next read. The separate [Chat Completions adapter](provider/chat/README.md) tests loopback HTTP and TLS. Live provider behavior remains unverified. [Error classification](errors/README.md) and [usage](usage.md) have their own differential checks.
- [Direct tools](tools/README.md) and [native callbacks](tools/native/README.md) exercise actual confined files in a separate disposable test with the Blood permission and request callbacks compared against their upstream counterparts. The standalone outer session comparator consumes recorded tool outcomes. Native filesystem execution under a supervised full session, general path safety, richer permissions and arbitrary tool grants still need qualification.
- The separately staged [ACP lab](acp/README.md) runs one fixed TestLLM prompt under botd. The approved turn uses four model requests to read, edit, run the test and report the result. Each tool runs on synthetic files only after botd approves it. `Continue` keeps the prompt open. Only a successful outer session exit produces `end_turn`. General live ACP turns, HTTP MCP, durable recovery and native Codex remain unqualified.
- [Update rehearsal](update/README.md) tests the pinned search change and restores the original source. It does not update the product pin.

The standalone executable consumes one attempt. Concurrent tools, timer races, arbitrary metadata, live permission enforcement, cancellation while writing, recovery after a crash and a live outer session loop remain unqualified. Keep botd as the sole scheduler and durable decision authority. To stop replaying, discard the temporary build and trace. The replay changes no Bot D configuration.
