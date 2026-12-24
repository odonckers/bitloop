# Offline provider stream

This module ports the stream consumption boundary of OpenCode's SessionStep.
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
let stream = runner.provider.drain(call)?
let result = runner.provider.attempt(metadata, stream, mut policy)?
```

- `prepared(input: str, context: Option<u64>) -> Prepared` extracts the original request and optional options object from compact JSON such as the output of `runner.request.prepare`. The request port is optional. Direct callers can construct `Prepared { request, options, context }`. Use validated unique-key JSON. The context is a layer-owned handle. None selects the empty context.
- `AI.stream(request, options, context)` opens one stream and returns an opaque u64 handle. `AI.pull(mut handle)` yields `Read.Event(raw)`, `Read.Eof`, `Read.Failed(raw)` or `Read.Interrupted(fiberId)`. The layer must bind the context for all reads. `AI.close(handle)` releases it. The split into open, pull and close represents the Effect stream lifetime in Blood.
- `drain` closes on every exit after open. It returns `Drained` with a raw JSON array string and one `Exit`. It never interprets finish reasons. A malformed event or adapter failure propagates as `std.json.Bad` or `runner.Unsupported`, separately from AIError.
- `attempt(input: str, stream: Drained, mut policy: runner.retry.Policy) -> runner.Attempt` takes the [runner metadata](../README.md) without events, streamFailure or streamInterrupted. It adds events and, on failure, streamFailure or, on interruption, streamInterrupted and fiberId. A conflicting existing fiberId is rejected. It calls `runner.attempt_with_policy` once. The caller retains policy ownership across attempts. Permissions, tools, retry decisions and finish mapping stay in the runner.

## Executable comparison

Run from the Heme root with Blood 0.0.22, Clang 19, Bun 1.4.4, Bash, Git and Python 3 on Linux x86-64. The base is `5a0bc47a94d505488716623694fca4e3c7c7ef72`. Only fetching pins and installing locked dependencies require network access.

```bash
set -eu
root=$PWD
lab=$(mktemp -d)
ref=5b75f284d622fc70b12a3e6889317ff896b01575
git fetch origin "$ref"
git archive "$ref" compatibility/opencode | tar xf - -C "$lab"
python3 "$lab/compatibility/opencode/verify.py"
git init -q "$lab/source"
git -C "$lab/source" fetch --depth=1 https://github.com/odonckers/opencode.git 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git -C "$lab/source" checkout -q FETCH_HEAD
cmp runner/LICENSE.opencode "$lab/source/LICENSE"
mkdir "$lab/home"
export HOME="$lab/home"
(cd "$lab/source" && bun install --frozen-lockfile --ignore-scripts --filter @opencode/core)
(cd runner && blood check && blood test --engine vm && blood test --engine native)
mkdir "$lab/runner"
cp runner/*.blood runner/provider/*.blood "$lab/runner/"
cp runner/provider/main.blood.txt "$lab/runner/main.blood"
(cd "$lab/runner" && blood check && blood build runner.provider.main -o ../provider)
cd "$lab/source/packages/core"
cp "$root/runner/provider/compare.mjs" provider-compare.mjs
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$HOME" timeout 45 bun --no-install provider-compare.mjs "$lab/provider" "$lab/compatibility/opencode"
```

The test driver lives outside the production build. It uses a private pipe between the native test process and Bun. The native layer emits the forwarded request, options and context handle. A missing option or context uses JSON null on this pipe only. Bun checks bytes before passing the call into SessionStep with TestLLM. The stream tap writes each event on its own line. EOF means success. An AIError object or numeric fiber ID carries an exceptional exit. The interrupt case checks the executing Effect fiber ID against the observed stream cause. The driver compares raw event array, terminal bytes and complete runner JSONL, including final LF. The recorded stop must also match the PR #8 trace exactly. No network provider, database, shell tool or permission callback runs.

At the base pin 26 tests passed on each Blood engine. All eight comparisons matched, covering recorded stop, post-finish text, failure before output, failure after partial output, failure after finish, empty EOF, partial EOF and interrupt.

## Qualification and rollback

- The pinned attempt API buffers the complete stream before publication. For incremental delivery, connect each successful pull to runner feed and drain, then settle once on the exit. A blocked read needs cancellation support from the source and runner scope. The tested interrupt is an Effect interruption following two events.
- Only JSON-serializable request and options data and a test context marker are qualified. Effect middleware functions, real service contexts, provider transport, mixed causes, defects and unsupported runner events or AIError variants remain unqualified.
- No production provider layer or Rust dependency is introduced. Keep existing fallbacks until live transport, credentials, TLS, cancellation and full runner behavior qualify independently. Roll back by removing the caller wiring and reverting the provider commit.
