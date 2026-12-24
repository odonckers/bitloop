# One OpenCode TestLLM attempt over ACP

Run only in an isolated lab. This adapter serves one ACP v1 session over JSON-RPC lines on stdio. The botd profile is `heme/default` in `approval_required` mode. Use the exact prompt below, taken from the read tape.

```text
Read value.js, change 1 to 2 and run bun test.js.
```

Only the first read attempt runs. The runner's Completed outcome still says
`needsContinuation: true`. The adapter returns end_turn at this lab boundary.
It never edits a file, invokes a shell or calls a provider. Keep the existing
Rust fallback for real turns.

## Build and run

Use Linux, Python 3.11+, Git, Bash, Bun 1.4.4, Blood 0.0.22, Clang 19
and PostgreSQL 17 on PATH. Set OPENCODE to a clean disposable clone of
odonckers/opencode at `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`
with `bun install --frozen-lockfile --ignore-scripts` run at its root.
Set BOTD to the absolute executable from odonckers/botd
`7be73dd39c2b3cba691a2328e7442b2a773f0b05` built with
`CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked --bin botd`.
From Heme, choose a short unused absolute path outside the checkout for LAB.

```bash
set -eu
git fetch origin bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2
git fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575
python3 runner/acp/stage.py "$LAB"
python3 runner/acp/oracle.py "$OPENCODE" "$LAB/compatibility/opencode" "$LAB"
(cd "$LAB" && blood check && blood test --engine vm && blood build runner.acp.main -o heme-acp)
python3 runner/acp/direct.py "$LAB"
python3 runner/acp/botd.py "$BOTD" "$LAB"
```

The consumable artifact is `$LAB/heme-acp`, with no arguments. In a fresh
disposable XDG home configure the following and substitute its absolute path.

```toml
[threads]
permission_mode = "approval_required"
[profiles.heme]
harness = "acp"
binary = "/absolute/path/to/heme-acp"
```

Start `botd serve`, then from an empty disposable Git repository in the same
environment run

```bash
THREAD_ID=$(botd new --project "$PWD" --model heme/default 'Read value.js, change 1 to 2 and run bun test.js.')
pulse attach --thread "$THREAD_ID"
```

The standalone thread UUID comes from botd. The synthetic OpenCode session
ID is local to the single worker. Wire options are `once` and `reject`.
The automated test attaches directly to that UUID over Unix Wire and checks
answers, cancellation, worker loss and conflicting late answers. It uses a
fresh managed database on a Unix socket and removes its disposable home.
Stop the lab daemon and discard the lab profile and workspace to roll back.

## Boundaries and evidence

The fork and anomalyco/opencode share the commit above. See the
[MIT notice](../LICENSE.opencode). Heme PR #8 supplies
`compatibility/opencode/attempt.mjs` and the read tape. The oracle records
the original AI request and reruns the same SessionStep twice, changing only
the injected reply and corresponding stop assertion for rejection.
The build excludes the captured decision value and tool result.

- `attempt.blood` drains the pinned runner.provider AI interface with recorded TestLLM events. The runner owns begin, feed, drain, hold, reply, finish and cancel. Only matching successful approval reaches the synthetic MemFs read. No project files are accessible to that callback.
- `session.blood` accepts the exact user block alone or after the exact pinned plain-session botd skill. The latter is transport context outside the TestLLM request. Other prefixes are unsupported. Only botd issues decisions and owns durable state.
- `translate.blood` follows `packages/cli/src/acp/translate.ts`, `permission.ts` and `tool.ts`. The separate Bun oracle starts after inbox delivery and supplies the terminal observation at the attempt boundary. Direct tests compare raw update, permission and result payloads plus the full runner JSONL on stderr. botd prioritizes the empty rawOutput object over the ACP display text for a successful read.
- Still unqualified are additional attempts, arbitrary prompts, other skills, real tools, live inference, continuation, concurrent calls, resume, durable recovery, cancellation outside approval and general ACP clients. The direct cancellation checks verify interruption and absence of success. They do not establish Bun cancellation parity. Pulse rendering and Rex input need separate qualification.

## Qualification record

The clean build passed 75 VM tests across the staged workspace. Native
approval and rejection matched 2,979 and 3,046 runner bytes respectively.
The corresponding Bun ACP payload files were 1,454 and 1,586 bytes including
line endings. The tests also cover fragmented input, coalesced requests,
unknown options, duplicate reply keys, mismatched IDs, an unrelated prefix
and cancelled permission or session. Keep stderr separate from ACP stdout.
Malformed decision frames terminate the worker without invoking the read.

| Wire action during approval | Durable resolution | Turn outcome |
| --- | --- | --- |
| once | answered | completed |
| reject | answered | interrupted |
| interrupt | expired | interrupted |
| worker killed by pidfd | expired | failed |

Each case received turn_settled. A new command attempting a conflicting or
expired answer was rejected. Repeating an identical answer can succeed with
zero new events. botd keeps that idempotence decision.

**Rust rollback.** The final stage of botd.py stops the ACP daemon, replaces
the temporary profile with a passive harness = "botd" profile, then starts
the pinned daemon on the same store. Wire describe_server showed the Rust
botd-loop fallback registered and Heme absent. No provider turn was attempted.
For an actual rollback restore the operator's prior botd profile and restart.
Do not use the test's inactive provider address for inference.

**Native Codex.** The pinned server skips this profile. The registration
check confirmed its absence. No native Codex inference or parity result exists.

**Later upstream change.** Run the separate pinned rehearsal after staging.

```bash
time bash "$LAB/runner/update/rehearse.sh"
```

The script pins its own baseline runner at 5a0bc47 and checks out
anomalyco/opencode `bc98fa3fa68e8170820212a71ef5143066416459`
in a disposable tree. It changes session/search.ts, tool/plugin/session-search.ts
and test/session-search.test.ts under packages/core (62 additions, 40 deletions).
Literal OR matching changed the search trace from 3,194 to 2,943 bytes.
Blood matched both, the reference attempts and turns stayed unchanged,
35 upstream tests passed and rollback restored the original bytes. The run
took 119.6 seconds including setup, with 13 seconds for baseline and 18 each
for candidate and rollback. This exercises a changed search result through
the recorded tool boundary. Search implementation and candidate ACP behavior
remain unqualified.

**Estimate before expansion.** Budget one further integration cycle for a
second attempt with real continuation, and a separate cycle for interruption
and recovery during that continuation. Each needs its own Bun captures,
native comparison and Wire loss test. Re-estimate live provider and filesystem
work after those checks. The measured two-minute rehearsal covers only an
offline dependency update.
