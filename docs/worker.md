# Heme synthetic worker

This experimental Blood package exercises a single live turn at a time. botd owns the process, working directory, scheduling, decisions and durable history. Use a fresh disposable project and a plain session. The worker has no network provider, MCP, resume, task tools or credentials. Keep real users and data on the released path.

## Build and verify

Use Blood 0.0.22 and Clang 16 or newer. The [Linux CI job](../.github/workflows/ci.yml) pins the compiler archive by SHA-256 and retains both Rust and Swift jobs. From the repository root run

```sh
out=$(mktemp -d)
(
  cd blood
  blood check
  blood lint
  blood test --engine vm
  blood build -o "$out/heme"
  blood build heme.model.main -o "$out/heme-provider"
)
timeout 30 python3 tests/acp.py "$out/heme"
timeout 15 python3 tests/provider.py "$out/heme-provider"
```

With a compatible botd on PATH, run the [isolated smoke test](../tests/botd.sh) on Linux. It starts and stops its own daemon with disposable XDG paths and three fresh Git repositories. It checks a denial, an approval, the exact bytes and one settled turn per session. In the last project it uses a Linux process descriptor to interrupt the worker during approval and checks that botd expires the request and refuses a late grant.

```sh
env -i PATH="$PATH" bash tests/botd.sh "$out/heme"
```

For manual integration, put these settings in a disposable daemon's config before starting it. Substitute the absolute path printed by `echo "$out/heme"`.

```toml
[threads]
permission_mode = "approval_required"

[profiles.heme]
harness = "acp"
binary = "/absolute/path/to/heme"
```

```sh
project=$(mktemp -d)
git init -q "$project"
botd new --project "$project" --model heme/default "heme edit"
botd decide
# Use the request ID for this project only. Choose one answer.
botd decide "$request" allow_once
# In a second fresh project, use reject_once for its own request.
```

## Worker contract

The boundary follows the [botd ACP adapter](https://github.com/odonckers/botd/tree/1065fdfe7819180f5057f168448a0711cd7507e4/crates/botd-harness-acp/src). Send one UTF-8 JSON-RPC 2.0 object per line, up to 1 MiB. Use unsigned integer or string request IDs. Launch one worker per session in the project directory. Discovery can use a separate process.

1. `initialize` negotiates protocol version 1. `session/new` accepts an empty `mcpServers` array and returns session ID `heme`, local to this process. The launch directory fixes the tool root. No request can redirect it.
2. `session/prompt` selects the last text block. A second prompt while busy fails. Each tool emits a pending `session/update` followed by `session/request_permission`. The worker correlates `tool-N` with JSON-RPC ID `grant-N` and never persists a grant.
3. Only a matching response with `{"outcome":{"outcome":"selected","optionId":"allow_once"}}` as its result permits execution. `reject_once` produces failed feedback and ends the sequence. Stale answers have no effect. On Wire v1 answer the daemon's request ID with `answer_request` in `thread_command`. Only botd commits that decision.
4. An update closes each tool. The final text precedes the prompt result with `end_turn` and synthetic aggregate usage (8 input and 3 output tokens). `session/cancel` while waiting settles with `cancelled`. A cancellation cannot undo an already completed local operation. EOF exits.

| Exact prompt | Behavior after explicit approval |
| --- | --- |
| `heme edit` | Exclusively create `heme-proof.txt` containing `approved\n`. Existing paths, including symlinks, fail. |
| `heme sequence` | Check `heme-input.txt` for `ready\n`, create the proof, then check its bytes. Each step asks separately. |
| `heme hold` | Stream `heme approved` and wait for a running-turn interrupt. |
| Other nonempty text | Return its UTF-8 byte count. |

Both stdio entry points reject duplicate decoded JSON keys at any level, including escaped aliases in nested objects and arrays. Nesting beyond 32 levels is invalid. A malformed or ambiguous frame during a turn closes the pending tool and cancels the prompt before a later answer can take effect. An idle worker reports an invalid request. A valid cancellation for a different session is ignored. A new prompt requires a fresh decision.

## Synthetic provider contract

The ACP executable calls the pure `plan` and `after` functions in process. The separate `heme-provider` entry exposes the same functions for local testing over newline-delimited JSON. Its only service is stdio. Each frame stands alone. It cannot execute a tool, start a process, issue a grant, or retain a conversation. The worker does not spawn this helper.

| Input | Output |
| --- | --- |
| `{"type":"start","text":"heme edit"}` | `{"type":"tool","name":"edit","input":{"path":"heme-proof.txt","text":"approved\n"}}` |
| `{"type":"feedback","name":"edit","ok":true,"sequence":true}` | A test proposal. Omit `sequence` for a single call. |
| Failed feedback or a completed sequence | `{"type":"stop","reason":"end_turn"}` |
| `{"type":"cancel"}` | `{"type":"stop","reason":"cancelled"}` |
| Unknown operation or invalid JSON | `{"type":"error","reason":"invalid_request"}` |

## Qualification and rollback

| Temporary bridge | Evidence still needed before replacement |
| --- | --- |
| Rust `botd-loop` and `botd-loop-tools` | Extend [publisher comparison](../tests/opencode/README.md) to full turn order, retries, context limits, partial provider streams and duplicate provider IDs. Qualify real host guards and replay. |
| Rust botd ACP host | Reconcile durable botd history after a committed edit across daemon restarts. Exclusive create prevents overwriting on restart. A crash during write can leave an incomplete file. Exactly-once recovery remains unproven. |
| Trusted provider code | Independently qualify Blood credential isolation, TLS, authenticated OpenCode and Claude Agent SDK adapters, stream errors and in-flight cancellation. Assess native Codex separately. No SDK is linked here. |
| Rust FFI and Swift bindings | Preserve `BotdLoop` and `BotdLoopFFI` and independently verify SDK compatibility before changing their backing implementation. |
| OpenCode reference tooling | Rehearse one later upstream fix and record trace changes, elapsed time and remaining risks. Bun is used only to regenerate fixtures. |

For rollback, stop the experimental session, remove its disposable profile and select the previous botd profile using the released Rust loop. No data migration or release change is required. Check the fallback with `cargo test --locked -p botd-loop --test turn`.
