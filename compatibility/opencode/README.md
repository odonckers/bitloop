# OpenCode session reference

Check the saved attempts and turns without building Heme. From the repository root run

```sh
python3 compatibility/opencode/verify.py
```

Success is silent. To compare actual runner output, [replay a denial](../../runner/README.md#reproduce).

Both [odonckers/opencode](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [anomalyco/opencode](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
point to `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. The commit and tree
are identical. [LICENSE.opencode](LICENSE.opencode) reproduces the MIT notice
for the upstream fixture, public prompt material and code adapted here.

## Consume offline

Use Python 3 with its standard library. No server or database is needed for consumers.
Use the bytes in Git as the expected output. Preserve object order, escaped
newlines, IDs, stream boundaries, numbers and the final LF. No fields have
been normalized after capture.

| Directory | Tool or finish | Decision | Step result |
| --- | --- | --- | --- |
| read | read value.js | once | Completed, continue |
| edit | replace 1 with 2 | once | Completed, continue |
| test | bun test.js | once | Completed, continue |
| stop | stop | none | Completed, stop |
| denied | replace 2 with 3 | reject | Interrupt |
| last | read on final step | none | tool.execution error, Completed, stop |

Each `input.json` contains session and assistant IDs, agent, clock in ms,
executing Effect fiber ID, model reference and pricing, lastStep, user messages
and ordered StreamEvent objects. Optional decision holds the supplied permission
ID and reply. Optional toolResult holds the observed local execution result.
Feed events in order. Suspend local execution until session.step.streamed in
these isolated cases. Permission handling belongs inside the injected tool
callback. Its two publications occur on the same bus as the step.

Each `trace.jsonl` line is UTF-8 JSON emitted with JSON.stringify.
`{"publish":[definition,data]}` records the arguments when the publish effect
executes. The first argument is a callable Effect schema. Its identifying
fields are type, durability and, for durable definitions, durable with aggregate
and version. The schema functions have no JSON representation. The second
argument is the original data. No durable envelope, version suffix or transport
encoding is added. The final line holds either outcome (the returned tagged
value) or failure (the Effect Cause). The denial's interrupt fiber is measured
before the attempt with Effect.fiberId. The stopReason callback also checks user.

[approved.jsonl](approved.jsonl) runs read, edit, test and stop as **one**
Session.prompt and Session.resume. [rejected.jsonl](rejected.jsonl) starts
with value 2 and denies the edit. These use the same provider tapes in the
listed order. Each request line contains the runner's actual LLMRequest at
TestLLM, including system instructions, tools and accumulated messages.
Publish lines use the same schema as above. The final exit is the Exit of the
fixture's runPrompt, which returns the admitted user item on success. Rejection
includes both interrupt reasons. These are different fibers from the isolated
attempt. Compare at the matching boundary. The full runner also adds tool
metadata, uses its fixture model and records inbox and usage events.

## Reproduce

Run from `compatibility/opencode` with Bash, Git, diffutils, Python 3 and Bun 1.4.4 on PATH
(Linux x86-64 tested). Only fetching source and installing locked dependencies
need network access. The upstream recorded test uses its bundled cassette.
No recorded provider output is copied into these artifacts.

```sh
set -eu
work=$(mktemp -d "${TMPDIR:-/tmp}/reference.XXXXXXXX")
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q "$work/source"
git -C "$work/source" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$work/source" checkout -q --detach FETCH_HEAD
test "$(git -C "$work/source" rev-parse HEAD)" = "$pin"
(cd "$work/source" && bun install --frozen-lockfile --ignore-scripts --filter '@opencode/core')
mkdir "$work/home"
(cd "$work/source/packages/core" && env -i HOME="$work/home" TMPDIR="$work/home" PATH="$PATH" bun test ./test/session-runner-recorded.test.ts ./test/session-step.test.ts)
bash capture.sh "$work/source" "$work/first"
python3 verify.py "$work/first"
bash capture.sh "$work/source" "$work/second"
diff -r "$work/first" "$work/second"
for item in read edit test stop denied last approved.jsonl rejected.jsonl; do
  diff -r "$item" "$work/first/$item"
done
```

Use a fresh output path. Remove the disposable work directory after review.
A slow machine may print an Effect TestClock warning. A timeout or a byte
difference fails verification.

## Source map and qualification

Paths below are relative to packages/core at the pin.

- test/session-step.test.ts supplies the injection pattern for attempt.mjs.
  src/session/runner/step.ts runs SessionStep.make and attempt, including
  tool fibers, interruption, continuation and finish mapping.
  src/session/runner/publish-stream-event.ts emits the events.
  src/session/usage.ts computes usage. The input clock is fixed at
  1700000000000. Each attempt has a fresh Bun process. Snapshots return
  undefined, truncation is identity, retry and recovery callbacks decline.
  The isolated adapter maps a Permission.DeclinedError defect into the typed
  error channel as src/session/model-request.ts does for this case.
- fixture.py assembles the setup through scenario from test/session-runner.test.ts
  in disposable space. It replaces only the test request transform, which
  otherwise strips Code Mode text and the execute tool. It appends turn.ts.
  The pinned checkout stays clean. src/session/runner/llm.ts runs drain with
  the fixture coordinator, in-memory SQLite and real Bus. src/session/system-prompt.ts
  renders src/session/runner/prompt/system.txt. The fixture supplies Initial
  context. The test clock starts at zero. Bun wall time is fixed and message
  and event ID factories use process-local counters. Effect allocates its own
  fiber IDs. Runtime or fixture changes can change them.
- permissions.mjs builds src/permission.ts with an ask rule, empty saved
  policy and synthetic location. Both captures run assert and reply. Replies
  come from the tape. The tool adapters only read or edit the disposable
  value.js and execute a fixed Bun check. No command from a model is evaluated.
  The session uses the upstream tool registry and model-request path.
  packages/ai/src/testing.ts supplies TestLLM. Its stream and usage are synthetic.

Still unqualified are production tools and policy sources, live providers,
transport bytes, retry, cancellation beyond rejection, context limits,
compaction, concurrent ordering, persistence across restarts and Blood parity.
This test reference adds no runtime bridge. No ACP, Wire, scheduling or durable authority is implemented.

For updates, verify the new fork commit against upstream, review source and
license changes, update the pin and fixture boundaries, then regenerate twice.
Review every changed byte before replacing fixtures. Keep prior consumers
pinned until qualified. Roll back by reverting the reference commits or using
the prior artifact commit.
