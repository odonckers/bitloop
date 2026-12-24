# Heme

Heme is an experimental Blood port of [OpenCode’s agent loop](https://github.com/odonckers/opencode). It aims to preserve how OpenCode handles model requests, tool calls and retries. [botd](https://github.com/odonckers/botd) will supervise [the Heme worker](https://github.com/odonckers/botd/issues/193) and own scheduling, grants, decisions and durable history.

**botd still uses the released Rust loop.** This repository was formerly called `bitloop`.

## Use the Rust loop

With Rust 1.99 or later, add [`botd-loop`](crates/botd-loop/src/lib.rs) to your Rust project. Add [`botd-loop-tools`](crates/botd-loop-tools/src/lib.rs) only if you need workspace tools such as file reads and edits.

```sh
cargo add botd-loop@0.3
cargo add botd-loop-tools@0.3
```

Implement `Host` to choose the model, handle tool calls and receive events. The [turn example](crates/botd-loop/tests/turn.rs) calls `run_turn` with a local test server.

For iOS or macOS, use the [`botd-loop-ffi` build guide](crates/botd-loop-ffi/README.md#build). Build `BotdLoopFFI` locally on macOS and link `BotdLoop` in Xcode. [Release v0.3.0](https://github.com/odonckers/heme/releases/tag/v0.3.0) has no prebuilt XCFramework.

## Conversations

The Rust loop stores each conversation in a JSONL file. See the [file format](docs/conversation.md) to resume, roll back or fork a conversation.

## Replay the Blood experiment

[PR #8](https://github.com/odonckers/heme/pull/8) captures six attempts and two turns from the [pinned OpenCode runner](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner). [PR #9](https://github.com/odonckers/heme/pull/9) replays the recordings in Blood and compares all six attempts and selected events from both turns byte for byte. Live provider access, permission enforcement and supervision still need separate verification.

From a Heme clone on Linux, run the comparison with Blood 0.0.22, Clang 16+, Python 3 and tar. The files go into a temporary directory. No provider key is needed.

```sh
(
set -eu
reference=5b75f284d622fc70b12a3e6889317ff896b01575
runner=e5ebda6b7ab0c26f41858982d0514e4e99525de1
git fetch https://github.com/odonckers/heme.git "$reference" "$runner"
lab=$(mktemp -d)
git archive "$reference" compatibility/opencode | tar xf - -C "$lab"
git archive "$runner" runner | tar xf - -C "$lab"
cd "$lab/runner"
python3 ../compatibility/opencode/verify.py
blood check
blood test --engine vm
blood build -o ../replay
python3 compare.py ../replay ../compatibility/opencode
)
```

See the [capture guide](https://github.com/odonckers/heme/blob/5b75f284d622fc70b12a3e6889317ff896b01575/compatibility/opencode/README.md) to regenerate the recordings. The [port guide](https://github.com/odonckers/heme/blob/e5ebda6b7ab0c26f41858982d0514e4e99525de1/runner/README.md) lists the supported cases. The port retains [OpenCode's MIT notice](https://github.com/odonckers/heme/blob/e5ebda6b7ab0c26f41858982d0514e4e99525de1/runner/LICENSE.opencode).

## Develop

With rustup installed, run the Rust checks from the repository root. See [AGENTS.md](AGENTS.md) for the remaining checks.

```sh
cargo build --workspace --locked
cargo test --workspace --locked
```
