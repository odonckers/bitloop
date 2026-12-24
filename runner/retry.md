# Runner retry

Blood 0.0.22, namespace `runner.retry`. This ports the session retry callback and
the timing calculations around publication. It has no transport, persistence,
provider, Rust or package dependency beyond Blood's standard library.

## Source

Both [odonckers/opencode](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [anomalyco/opencode](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
resolve commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`.
See the [OpenCode MIT notice](LICENSE.opencode) and
[Effect MIT notice](oracles/retry/LICENSE.effect).

| Source | Contract |
| --- | --- |
| `packages/core/src/session/runner/retry.ts` | policy, make, hook mutation, decide, wait |
| `packages/core/src/model-retry.ts` | certificate filter, schedules, retry-after, timeout counter |
| `packages/core/src/session/runner/llm.ts` | callback arguments and wait call site |
| `packages/ai/src/schema/errors.ts`, `packages/plugin/src/effect/session.ts` | AIError reason and SessionRetry decision |
| `packages/schema/src/session-{error,event}.ts` | error and RetryScheduled payload |
| `effect@4.1.0/src/{Schedule,Duration}.ts` from the fork lockfile | schedule metadata, jitter, nanosecond rounding |

## Calling the port

`pub fn decide(input: str) -> str` starts a fresh policy for **one** callback.
Pass compact JSON as produced by `JSON.stringify`, with unique keys. This example
uses just the fields needed for a decision.

```json
{"cause":{"reason":{"_tag":"RateLimit","retryAfterMs":3333}},"retry":true,"random":0.5}
```

The result is exactly `{"retry":true,"attempt":2,"delay":3333}` or, for a
denial, `{"retry":false}`. All times are milliseconds. The caller supplies
`retry` from the runner, including its prior classification. Only
`cause.reason` supplies the tag, network code/message and provider retry hint.
The separate session `error` passes through to events.

JavaScript functions and Effect services cannot cross JSON. The adapter adds
`random` (one double in [0,1) for each schedule yield), `now` (clock reading
required for an unreachable retry), and optionally `hook` (the post-hook
decision object for replay). Omit `hook` for identity. A missing or negative
hook delay falls back to the scheduled delay. JSON.stringify maps NaN and
infinity to null, which takes that same path. A valid override rounds up
without reapplying the provider cap.

For a turn, keep **one** Policy per upstream `make` lifetime. The state holds
two independent schedules, one attempt counter starting at 1 and a shared
timeout count. It deliberately moves instead of implicitly copying.

1. Call `let state = runner.retry.make()` once inside each `runStep` (llm.ts:316). Reuse it across attempts of that step only. On each failure call
   `let p = runner.retry.policy(mut state, input)?`. A general step spends one
   of ten slots even for a false proposal. Unreachable retries use a separate
   one-hour window inclusive of its endpoint. The fourth timeout suppresses
   proposals, including later non-timeouts.
2. Call `event(p, input)?` with the same callback including `sessionID`,
   `agent`, `model` and `error`. An empty event means skip the hook (certificate
   failure or exhausted schedule). Otherwise invoke the plugin exactly once,
   even if `p.decision` proposes false. Feed only its resulting decision JSON
   to `finish(p, hook)`. An empty hook string means unchanged.
3. Only when the enclosing step returns a Retry outcome, read the clock and call
   `wait(input, decision, scheduled)?`. Include `assistantMessageID` in input.
   Publish the returned Scheduled's `kind` and `payload` before reading the
   clock again. Sleep for `remaining(schedule, now)`, including zero. Propagate
   hook and publication failures and interruption at the caller. The caller
   retains the output and tool guards in `packages/core/src/session/runner/step.ts`.
   A positive decision alone does not authorize another provider call.

The host supplies validated upstream shapes and stable session identity.
Event fields are copied as raw JSON, so upstream key order and escaping
matter. No arbitrary JSON canonicalization or schema conversion occurs.
Use nonnegative safe integer times, deadlines and provider hints. Fallible
functions report `std.json.Bad`. An empty result from `decide` or `finish`
signals an adapter error outside the decision union. Never treat it as a
retry. Invalid entropy and unsafe hook delays/deadlines are outside the
supported domain. Use a fresh policy after aborting the turn.

## Reproduce

Run from Heme's root with Blood 0.0.22, Clang 19 and Bun 1.4.4 on PATH
(or set BLOOD_CC to the compiler). Use a writable disposable parent for WORK.
Only the fetch and locked dependency installation need network access.

```sh
set -eu
src=$PWD/runner
work=$(mktemp -d "${WORK:-$PWD/..}/retry.XXXXXXXX")
cd "$work"
mkdir home
export HOME=$work/home
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q oracle
git -C oracle fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C oracle checkout -q --detach "$pin"
test "$(git -C oracle rev-parse HEAD)" = "$pin"
(cd oracle && bun install --filter @opencode/core --frozen-lockfile --ignore-scripts)
cp "$src/oracles/retry/reference.mjs" oracle/packages/core/retry-reference.mjs
(cd oracle/packages/core && bun retry-reference.mjs "$work/input.ndjson") > expected
blood new runner --lib
cp "$src/retry.blood" "$src/retry_test.blood" runner/
cp "$src/oracles/retry/main.blood.txt" runner/lib.blood
cd runner
blood check
blood test --engine vm
blood test --engine native
blood build runner.main -o ../replay
cd ..
./replay < input.ndjson > actual
cmp expected actual
wc -lc expected
sha256sum expected actual
```

The Bun adapter executes the pinned `make`, `policy`, `decide` and `wait` using
real AIError instances, controlled Effect services and a recording bus. The
Blood driver consumes the same callbacks. The test-only `reset` starts a group
and `elapsed` advances time during publication. Output lines contain the
pre-hook event when invoked, decision, then for true decisions the event
type, payload and sleep duration. Compare stdout bytes directly. The drivers
do not sort, parse back or normalize output.

Nine Blood tests. The differential run covers 147 callbacks, 598 output lines,
49,591 bytes, SHA-256
`95fc0ebfe43c1d7230c10a60201e98a7e7ddcc9086a74d6e7282bafbb8755d7b`.
It includes both budgets, all certificate patterns, timeout suppression,
hook re-enablement and veto, delay caps, rounding and publication overrun.

## Qualification and rollback

- Qualify real plugin invocation, exceptions and cancellation in the enclosing
  runner. Only the event and resulting mutation are replayed here.
- Qualify the live clock, random stream consumption, bus failure, interruptible
  sleep and event ordering across the complete turn. This unit computes the
  publication and remaining time. It performs no I/O or scheduling.
- Qualify provider classification and the surrounding runner separately.
  Buffered and one-shot ModelRetry helpers are outside this callback.
- Keep the existing Rust fallback until independent end-to-end qualification.
  This unit changes no registration or manifest. Roll back by reverting its
  commit before integration, or detach the caller first after integration.
