# One complete OpenCode TestLLM session over ACP

This Linux lab runs the four-request PR #8 turn under botd. The Blood worker
serves one ACP v1 session and one prompt per process. Use a disposable host.
The only supported prompt is the original user message from the read tape.

```text
Read value.js, change 1 to 2 and run bun test.js.
```

## Build

Use Python 3.11+, Git, Bash, Bun 1.4.4, Blood 0.0.22, Clang 19 and PostgreSQL 17
on PATH. Set OPENCODE to a disposable clean odonckers/opencode clone at
`1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac` with
`bun install --frozen-lockfile --ignore-scripts` run at its root. Install the
full workspace because the comparisons execute both CLI and core code.
Set BOTD to the absolute path to the odonckers/botd executable at
`7be73dd39c2b3cba691a2328e7442b2a773f0b05`, built with
`CARGO_PROFILE_DEV_DEBUG=0 cargo build --locked --bin botd`.

From Heme, choose a short unused absolute LAB path outside the checkout.
Keep LAB, the pinned OpenCode dependencies and the Bun installation in
place for the lifetime of the worker. Treat them as trusted code. No live
provider, credentials or network listener is needed.

```bash
set -eu
git fetch origin df0d08de5ab56141bf4311ef41b9904bd2d1bf16
git fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575
python3 runner/acp/stage.py "$LAB"
python3 -B runner/acp/oracle.py "$OPENCODE" "$LAB"
(cd "$LAB" && blood check && blood test --engine vm && blood build runner.acp.main -o heme-acp)
python3 runner/acp/direct.py "$LAB"
python3 runner/acp/botd.py "$BOTD" "$LAB"
TMPDIR="$LAB" bash "$LAB/runner/tools/verify-integrated.sh" "$OPENCODE" "$PWD"
```

## Attach from Pulse

In a fresh disposable XDG home set `botd/config.toml` as follows, substituting
the absolute executable path. Do not move the executable to another host.

```toml
[threads]
permission_mode = "approval_required"
[profiles.heme]
harness = "acp"
binary = "/absolute/lab/path/heme-acp"
```

Start `botd serve`. In the same environment and an empty disposable Git
repository run the following, using the full standalone thread UUID.

```bash
THREAD_ID=$(botd new --project "$PWD" --model heme/default 'Read value.js, change 1 to 2 and run bun test.js.')
pulse attach --thread "$THREAD_ID"
```

Approve read, edit and the fixed test with `once`, or choose `reject` at any
request. Use a fresh session for each trial. The Trace session ID
`ses_runner_test` belongs to the fixture. Only botd's UUID identifies the
thread on Wire. The adapter never writes to the attached project. ACP
locations use its cwd for display as upstream does. The underlying read,
edit and test target private synthetic copies of value.js.

## Contracts and sources

The fork and anomalyco/opencode share the commit above. See the
[MIT notice](../LICENSE.opencode). Stage exports #9 at `df0d08d` excluding
its old adapter, and #8 at `5b75f28` for the oracle.

- `session.blood` admits one exact user text block, optionally preceded by
  the digest-checked botd plain-session skill. That block is host context
  outside the original TestLLM prompt. Other prefixes and prompts fail.
- `attempt.blood` follows the incremental outer session handoff. The
  adapter delivers the request assembled by `runner.outer.nextRequest` to
  the real TestLLM layer in `model.mjs`. It consumes raw StreamEvents with
  `runner.provider.start`, `runner.feed` and `runner.drain`. The outer port
  retains drained rows via `observe` and consumes each result exactly once
  via `acceptSettled`. Only its terminal Exit produces the ACP response.
  Continue leaves the prompt open. Trace framing follows the pinned
  `runner/outer/session_main.blood.txt`. Keep stderr separate from ACP stdout.
- `model.mjs` uses `packages/ai/src/testing.ts` and AI.Service.stream.
  TestLLM receives the scripted model stimuli from the original turn, in
  order, via a fresh Bun process for each request. The request history,
  decisions, tool results and session exit are never read from expected
  traces. The worker has no general provider mode. Synthetic requests pass
  in process arguments, so never use this bridge for private inputs.
- `runner.hold` publishes the actual permission assertion before the worker
  waits. A matching selected option goes through `runner.reply`. Only a
  successful assertion invokes `effect.mjs`, the test registration from
  `compatibility/opencode/turn.ts`. It checks the exact model arguments and
  runs only the fixed Bun test from `capture.sh`, without a shell or user
  program. The worker carries synthetic file bytes between callbacks.
  `session/cancel` and a cancelled outcome call `runner.cancel`. Stale or
  ambiguous ACP answers fail closed. Botd owns all durable authority.
- `translate.blood` follows `packages/cli/src/acp/translate.ts`,
  `permission.ts` and `tool.ts`. The distinct Bun projection in `oracle.mjs`
  runs those upstream functions. Wire maps tool, edit and command outcomes
  differently. The separate direct test checks ACP display bytes.
- `oracle.py` runs real Session.prompt/resume with a fixed clock, fresh
  Git directories and the upstream fixture. It verifies the whole approved
  session against #8. Shortened model queues with rejection at each call
  generate additional expected sessions. The outer port's independent
  probe supplies six non-history request settings, instruction delta and
  Effect fiber IDs. No probe messages or terminal outcomes feed Blood.

## Verification and remaining bridges

The approved run matches 41,567 raw bytes including all four requests,
publications and the final Exit. Rejecting read, edit or test matches
10,878, 21,180 or 31,842 bytes respectively. The direct check additionally
compares each ACP payload and exercises interruption during the second
approval. Cancellation checks the observed failure and absence of a later
effect. Exact upstream cancellation fiber parity is unqualified.

The Wire test subscribes to each exact thread, checks all resolutions,
usage on success, conflicting prior answers during continuation, rejection
at each approval, cancellation, worker loss and expired late answers.
It restarts the same disposable store with the Rust botd-loop profile and
checks registration only. The pinned server skips native Codex. No fallback
inference is attempted.

The final build command separately exercises the combined native tool
registry, including the request and permission ports. PR #8 uses a custom
test registry with filePath, plain text, bash and no save. The native
read/edit plugins use path, numbered text, save and preview metadata.
They cannot be substituted without changing the model request and trace.
Live suspension through those native plugins, a persistent TestLLM stream,
unrestricted user input, additional turns, interrupt during provider or
tool execution, retries, crash recovery, live providers, Pulse rendering
and Rex input remain unqualified.

Stop the disposable daemon, restore the prior botd profile and restart to
roll back. The original single-attempt experiment remains reproducible
from Heme `467ea6f6ae58960f142954ec03e92947d70121ba` using its own
`runner/acp/README.md`. Its end_turn at Continue is unsuitable for sessions.
Reverting the session change returns to that test-only adapter.
