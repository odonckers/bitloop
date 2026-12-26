# OpenCode differential tests

The default check executes 202 synthetic attempts in the pinned OpenCode
runner. Each attempt drives two fresh native Blood processes. The first
receives the measured tape. The second receives the original tape without
the two adapter observations. Compare stdout as bytes, including every
publication, terminal value and final LF.

## Run from Heme

For a single [offline denial](../README.md#reproduce), skip this setup. For the differential tests, prepare OpenCode and then [compare attempts](#compare-attempts).

### Prepare OpenCode

Use a fresh shell at the Heme root on Linux x86-64 with Git, Bash, tar, GNU coreutils, diffutils, Python 3.12, Bun 1.4.4, Blood 0.0.22 and Clang 19 on PATH.
Set `BLOOD_CC` if Clang has a versioned name. Use a disposable workspace.
Only fetching the pins and installing the locked dependencies need network
access. The reference fetch is needed only if Git lacks the object.

```sh
set -e
root=$PWD
ref=5b75f284d622fc70b12a3e6889317ff896b01575
git cat-file -e "$ref^{commit}" 2>/dev/null || git fetch --depth=1 https://github.com/odonckers/heme.git "$ref"
lab=$(mktemp -d)
fork="$lab/opencode"
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q "$fork"
git -C "$fork" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$fork" checkout -q --detach "$pin"
cmp runner/LICENSE.opencode "$fork/LICENSE"
(cd "$fork" && bun install --frozen-lockfile --ignore-scripts --filter '@opencode/core')
```

Keep `$root`, `$lab` and `$fork` in this shell. Leave the fork clean. The drivers check its commit and some refuse any untracked file. If the license comparison fails, stop and verify the checkout and notice. Use a new disposable directory to retry.

### Compare attempts

```sh
python3 -B runner/differential/check.py "$fork"
```

Expect all 202 measured tapes to match. Of the originals, 191 match and 11 must exit 1 with empty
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

### Check step and permission events

After [setup](#prepare-opencode), compare a native attempt directly with SessionStep. Then check that an interrupted permission prompt produces the same bytes as the fork. Run from the Heme root.

```sh
(cd runner && blood build -o "$lab/step")
(cd "$fork/packages/core" && RUNNER="$lab/step" bun --no-install run - < "$root/runner/oracles/step/compare.mjs")
python3 -B runner/oracles/step/held.py "$fork" "$root/compatibility/opencode"
```

The second check reports `edit`, `denied` and `interrupted` separately.

## Separate full-session regression

After [setup](#prepare-opencode), run from the Heme root.

```sh
python3 -B runner/differential/check.py "$fork" --reasoning
```

The full trace must include an ephemeral `session.reasoning.delta` before the text response. Compare bytes without normalization.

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
