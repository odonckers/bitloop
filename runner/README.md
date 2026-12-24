# OpenCode step replay

This package ports a deterministic subset of [SessionStep.make().attempt](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/step.ts) and [createStreamEventPublisher](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner/publish-stream-event.ts) to Blood. The fork and [upstream](https://github.com/anomalyco/opencode/commit/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See the [MIT notice](LICENSE.opencode).

## Reproduce

From the Heme root with Blood 0.0.22, Clang 16+ and Python 3, export the pinned reference artifact from this repository. No sibling checkout is required.

```sh
set -eu
pin=d362cc39e9054618e461de89175671d80e6c054f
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

## Scope

`runner.attempt(input: str)` returns an `Attempt` with ordered `Publication` entries (`kind` and compact JSON `data`) and exactly one nonempty JSON string, `outcome` or `failure`. It fails with `std.json.Bad` or `runner.Unsupported` on invalid or unsupported input. Use validated, unique-key tapes. Input supplies session and assistant IDs, agent, model reference, clock, optional interrupt fiber ID, costs, last-step status, ordered provider events and the recorded decision and tool result where applicable. Messages are opaque. No prompt dispatch, provider calls, grants, tool execution, ACP or Wire code runs here.

- `publisher.blood` and `tools.blood` fold fragments, tool state and terminal events. The clock stays fixed and the leading delta precedes a trailing batch.
- `step.blood` settles the provider stream before the local result, as the reference's deferred executor requires. It selects the upstream outcome or failure. [Usage](usage.md) supplies the recorded cost and token counts.
- `adapter.blood` serializes the same definition fields and data as the capture. It replays the observed permission interaction for a single local call. The host owns the decision. The input supplies the interrupting fiber ID.
- `failures.blood` consumes the retry callback result. Full provider error classification and live policy hooks remain unqualified.

This verifies recorded attempts only. Concurrent tools, timer races, arbitrary metadata, live permission enforcement, cancellation while writing, recovery after a crash and the outer session loop remain unqualified. Keep botd as the sole scheduler and durable decision authority. The released Rust and Swift paths remain unchanged. Roll back by omitting the experimental package.
