# OpenCode runner preview

This package ports a deterministic subset of [SessionStep.make().attempt](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/step.ts) and [createStreamEventPublisher](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/publish-stream-event.ts) to Blood. The fork and [upstream](https://github.com/anomalyco/opencode/commit/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](LICENSE.opencode).

## Reproduce

From the Heme root with Blood 0.0.22, Clang 16+ and Python 3, export the pinned reference artifact from this repository. No sibling checkout is required.

```sh
set -eu
pin=5b75f284d622fc70b12a3e6889317ff896b01575
git fetch https://github.com/odonckers/heme.git "$pin"
lab=$(mktemp -d)
git archive "$pin" compatibility/opencode | tar xf - -C "$lab"
cd runner
blood check
blood test --engine vm
blood build -o "$lab/runner"
python3 compare.py "$lab/runner" "$lab/compatibility/opencode"
```

The native binary reads one complete `input.json` on stdin and writes JSONL on stdout. The tests compare raw bytes, including the final newline. They check read, edit, test, stop, denial and the last-step tool guard. To inspect one case, run `"$lab/runner" < "$lab/compatibility/opencode/read/input.json"`.

[Whole-session verification](outer/README.md#whole-session-comparison) exercises the native request loop separately. It supplies independent initial settings and recorded external effects. Expected traces are read after the child exits. See the [incremental handoff](outer/incremental.md) for an externally delivered attempt.

The step comparator also checks the exact step publication spans in the four-request approved and single-request rejected session traces. It supplies the session fixture's IDs, model, clock and truncation metadata. It does not compare outer requests, history or session exits.

For independent differential testing use a clean disposable checkout of the pinned fork with Bun 1.4.4 and locked dependencies already installed. From this directory run

```sh
R=$PWD
(cd "$OPENCODE/packages/core" && RUNNER="$lab/runner" bun --no-install run - < "$R/oracles/step/compare.mjs")
python3 -B oracles/step/held.py "$OPENCODE" "$lab/compatibility/opencode"
bash provider/verify.sh "$OPENCODE" "$lab/compatibility/opencode"
bash errors/verify.sh "$OPENCODE"
python3 -B differential/check.py "$OPENCODE"
python3 -B differential/check.py "$OPENCODE" --reasoning
bash tools/verify-integrated.sh "$OPENCODE"
(cd "$lab" && python3 -B "$R/outer/session_compare.py" "$OPENCODE")
```

The [portable differential suite](differential/README.md) runs 202 synthetic attempts twice. With both observations supplied all 202 match. Without them 191 match, eight need a metadata key and three need snapshot readiness. Those eleven must fail explicitly with empty stdout.

The oracle invokes SessionStep and SessionRunnerRetry with scripted streams and a fixed clock. It compares complete JSONL byte strings. Updates require confirming the fork and upstream revisions, reviewing source and notice changes, and recapturing and rerunning the differential cases before changing the pins.

## Incremental consumer

Call `runner.begin(header)` with the same metadata without events, decisions, tool results or provider exit fields. For each complete StreamEvent JSON string call `runner.feed(mut stream, event)`. Call `runner.drain(mut stream)` whenever publications can be delivered. The returned Vec owns those publications. Read through EOF even after finish. The host must stop reading and dispose of the stream on malformed input.

At EOF call `runner.finish(mut stream, exit, mut policy)`. Exit is compact JSON with {} for success or streamFailure containing the raw AI.Error. Interruption takes streamInterrupted true and fiberId, plus snapshotReady before the first publication. `runner.cancel(mut stream, fiber_id, mut policy)` is shorthand when snapshot readiness is already known. The terminal Attempt contains only undrained publications and the outcome or failure.

For one deferred local tool, call `runner.hold(mut stream, request_id)` at EOF and drain through permission.asked. Suspend until botd responds. Forward a trusted compact `{"requestID":"per_edit","reply":"once"}` or reject through `runner.reply(mut stream, answer)`. Only true resumes a successful assertion. The host checks authority and supplies toolResult to finish, or supplies fiberId on a false reply. Cancellation retires the assertion without authorizing a tool. These functions own no transport or execution capability. The replay-only path accepts recorded tool outcomes independently for upstream fixtures with a direct callback.

## Scope

`runner.attempt(input: str)` returns an `Attempt` with ordered `Publication` entries (`kind` and compact JSON `data`) and exactly one nonempty JSON string, `outcome` or `failure`. It fails with `std.json.Bad` or `runner.Unsupported` on invalid or unsupported input. Use validated, unique-key tapes. Input supplies session and assistant IDs, agent, model reference, clock, optional interrupt fiber ID, costs, last-step status, ordered provider events and the recorded decision and tool result where applicable. Messages are opaque. No prompt dispatch, provider calls, grants, tool execution, ACP or Wire code runs here.

- `publisher.blood` and `tools.blood` fold fragments, tool state and terminal events. The clock stays fixed and the leading delta precedes a trailing batch.
- `metadata.blood` selects the native object using `metadataKey` (resolved model API metadata key, falling back to its model provider) and merges fragment fields in insertion order. Excerpts count UTF-16 units. A cutoff inside a surrogate pair is unsupported. For interruption before the first event, supply `snapshotReady` from the snapshot fiber poll at the interrupt. A missing observation or missing key for native data fails explicitly.
- [Outer drain](outer/README.md) replays local session transitions. Its tests check the lifetime of retry state across steps.
- `step.blood` settles the provider stream before the local result, as the reference's deferred executor requires. It selects the upstream outcome or failure. [Usage](usage.md) supplies the recorded cost and token counts.
- `adapter.blood` serializes the same definition fields and data as the capture. It passes one recorded local call through [Permission](permission/README.md) under the fixture's ask rule. A declined assertion goes through [Prepared.executeTool](request/README.md). Other profiles and feedback fail closed at this boundary. The outer caller owns request preparation via `runner.request.prepare(kind, input)`. The host owns the decision. The input supplies the interrupting fiber ID.
- `failures.blood` consumes the retry callback result or delegates to the [retry policy](retry.md). Create one `runner.retry.make()` per logical step inside `runStep` (upstream `runner/llm.ts:308–316`). Reuse it only across attempts of that step. Pass it to `runner.attempt_with_policy(input, mut policy)` with a recorded `retryPolicy.random` and optional hook result and clock (`hook`, `now`). Live hooks and provider-specific error bodies outside the checked set remain unqualified.

## Lint scope

Run `blood lint` in this directory. The package entry is `runner.main`, the one-attempt JSONL executable. Lint exits 1 because 44 tested public functions are outside its production call graph. This is a real integration gap. The library exports remain available to separate hosts. No synthetic calls or lint exemptions are used.

| Boundary | Exports outside the entry | Current consumers |
| --- | ---: | --- |
| Incremental step and provider | 13 | Provider drivers, held permission comparison and standalone diagnostic |
| Outer | 15 | Session comparison, drain tests and integration callers |
| Permission, request and files | 11 | Assertion, preparation and confined file drivers |
| Retry and usage | 5 | Differential drivers and outer runner |

The API advisories cover the positional arguments of `outer.admit` and `outer.interruptedWait`, and the move semantics of `retry.Policy`. Keep the existing calling signatures for now. The mutable policy carries counters across attempts of a single logical step. Avoid implicit copies that fork those counters.

## Qualification and rollback

- [Provider](provider/README.md) qualifies deterministic TestLLM streams, with [pump](provider/pump.md) delivery before the next read. A live provider, transport, plugin effects, credentials and TLS remain external. [Error classification](errors/README.md) and [usage](usage.md) have their own differential checks.
- [Direct tools](tools/README.md) exercise actual confined files in a separate disposable test with the Blood permission and request callbacks compared against their upstream counterparts. The standalone outer session comparator consumes recorded tool outcomes. Native filesystem execution under a supervised full session, general path safety, richer permissions and arbitrary tool grants still need qualification.
- The separately staged [ACP lab](acp/README.md) runs one fixed TestLLM prompt under botd. The approved turn uses four model requests to read, edit, run the test and report the result. Each tool runs on synthetic files only after botd approves it. `Continue` keeps the prompt open. Only a successful outer session exit produces `end_turn`. General live ACP turns, HTTP MCP, durable recovery and native Codex remain unqualified.
- [Update rehearsal](update/README.md) tests the pinned search change and restores the original source. It does not update the product pin.

The standalone executable consumes one attempt. Concurrent tools, timer races, arbitrary metadata, live permission enforcement, cancellation while writing, recovery after a crash and a live outer session loop remain unqualified. Keep botd as the sole scheduler and durable decision authority. The released Rust and Swift paths remain unchanged. Roll back by omitting the experimental package.
