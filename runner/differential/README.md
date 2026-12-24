# OpenCode differential tests

The default check executes 202 synthetic attempts in the pinned OpenCode
runner. Each attempt drives two fresh native Blood processes. The first
receives the measured tape. The second receives the original tape without
the two adapter observations. Compare stdout as bytes, including every
publication, terminal value and final LF.

## Run from Heme

Use Linux, Git, Python 3.12, Bun 1.4.4, Blood 0.0.22 and Clang 19 on PATH.
Set BLOOD_CC if Clang has a versioned name. Use a disposable workspace.
Only fetching the pins and installing the locked dependencies need network
access. The reference fetch is needed only if Git lacks the object.

```sh
set -eu
ref=5b75f284d622fc70b12a3e6889317ff896b01575
git cat-file -e "$ref^{commit}" 2>/dev/null || git fetch https://github.com/odonckers/heme.git "$ref"
lab=$(mktemp -d)
fork="$lab/opencode"
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q "$fork"
git -C "$fork" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$fork" checkout -q --detach "$pin"
mkdir "$lab/home"
export HOME="$lab/home" TMPDIR="$lab"
(cd "$fork" && bun install --frozen-lockfile --ignore-scripts --filter '@opencode/core')
(cd runner && blood check && blood test --engine vm)
python3 -B runner/differential/check.py "$fork"
```

At Heme `bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2`, all 202 measured
tapes match. Of the originals, 191 match and 11 must exit 1 with empty
stdout and the missing field in stderr. An unexpected acceptance fails too.

| Field | Source before settlement | Originals requiring the field |
| --- | --- | --- |
| metadataKey | Resolved API metadata key, falling back to the provider. The fixture uses openai on provider test. | Eight native cases, including an unrelated provider key |
| snapshotReady | Poll the first capture fiber immediately before interrupting the stream. A fiber that has not started is pending. | cancel-0 and snap-pending are false, snap-complete is true |

## Independence and boundaries

- check.py builds a scratch copy of tracked runner Blood sources, excluding
  test files, before starting the oracle. No capture, fixture JSON or oracle
  program is copied into the compiler project. Each native process runs in
  an empty directory with an empty environment. Only the input JSON goes to
  stdin. The comparator reads the reference trace separately.
- cases.mjs constructs StreamEvent and AIError values. Coverage includes text
  and reasoning fragments, Unicode, tool input and hosted results, malformed
  sequences, refusal, interruption, usage, step markers, finish reasons,
  context and media limits, provider failures and retry decisions.
- oracle.mjs calls SessionStep.make and attempt with TestLLM. The synthetic
  read result, reply, retry entropy and recovery inputs are fixed independently
  of publications. The read callback waits for streaming to finish and calls
  Permission.assert and reply. Snapshot readiness, the executing fiber ID and
  the model key come from runtime observations. No event or outcome supplies
  any tape field.
- The original JSON is written before attempt. The measured JSON may add only
  the two fields above. SHA-256 pins cover the concatenation of each set of
  input files in case-name order, including their LF terminators. These pins
  preserve the original corpus and IDs. Keep generator order stable because
  Effect allocates IDs across cases. There are no saved expected traces.
- The reference records callable Bus definitions by type, durability and
  durable metadata, followed by the original data. It serializes Outcome
  or Cause with JSON.stringify. No sorting, timestamp substitution, whitespace
  cleanup or ID rewriting occurs during comparison.

## Separate full-session regression

```sh
python3 -B runner/differential/check.py "$fork" --reasoning
```

This check is expected to **fail on the base commit**. It prepends
reasoning-start, reasoning-delta with text `Synthetic test.`, and reasoning-end
to a text response ending in stop. The first difference is byte 8261
(zero-based), line 8. The test driver's `outer/session_main.blood.txt`
busLine marks session.reasoning.delta durable version 1. OpenCode marks
it ephemeral. The test requires exact equality after the driver changes.

A separate prompt supplies the prepared model, system, tools, maxTokens,
http, affinity and instruction delta. Blood gets the target prompt, then
the response only after issuing a request. The target OpenCode session
starts after the Blood process exits. The comparison covers the complete
session including its exit. It does not qualify prompt generation, real
providers, live permissions, scheduling, persistent storage or concurrent
tool execution.

## Pins and maintenance

[The fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share the same commit. See the [MIT notice](../LICENSE.opencode). Under
packages/core/src, the relevant paths are session/runner/step.ts,
session/runner/publish-stream-event.ts, session/runner/retry.ts,
session/runner/llm.ts, session/model-request.ts and permission.ts.
TestLLM lives in packages/ai/src/testing.ts. The pinned
[Heme reference](https://github.com/odonckers/heme/tree/5b75f284d622fc70b12a3e6889317ff896b01575/compatibility/opencode)
supplies permissions.mjs and, for the session check, fixture.py, turn.ts
and stop/input.json. The test assembly uses the upstream
packages/core/test/session-runner.test.ts setup in temporary space.

For a pin change, review the license, source paths and adapter boundaries.
Compare old and new inputs and raw traces before updating any input digest.
Revert this directory to roll back. This adds no runtime dependency and
leaves the Rust and Swift fallbacks intact.
