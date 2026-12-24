# Heme

[Heme](https://github.com/odonckers/heme) is the new name of the bitloop repository. The [current release](https://github.com/odonckers/heme/releases/tag/v0.3.0) provides the Rust libraries [`botd-loop`](https://crates.io/crates/botd-loop) and [`botd-loop-tools`](https://crates.io/crates/botd-loop-tools). Keep using those crate names and the Swift product `BotdLoop`.

Today [botd](https://github.com/odonckers/botd) links the Rust loop. It sends a conversation to a model with your key, streams the reply and asks your program to run tools until the model answers.

The [planned Blood package and executable](https://github.com/odonckers/botd/issues/193) will be called `heme`. botd will supervise the worker and own scheduling, grants and history. [odonckers/opencode](https://github.com/odonckers/opencode) is the compatibility reference for the port. Until the worker qualifies, the Rust loop remains the fallback.

| Crate | What it is |
| --- | --- |
| [`botd-loop`](crates/botd-loop) | The loop, model providers, and conversations kept as JSONL files |
| [`botd-loop-tools`](crates/botd-loop-tools) | Workspace tools for the loop (read, grep, find, ls, edit, write, fetch) with their guards |
| [`botd-loop-ffi`](crates/botd-loop-ffi) | The loop for Swift and other languages through UniFFI, and the Swift package `BotdLoop` (`Package.swift`) |

## Use the Rust loop

Add the published crates to your Rust project. Only add the second crate if you need workspace tools.

```sh
cargo add botd-loop@0.3
cargo add botd-loop-tools@0.3
```

Implement `Host` to pick the model, run each tool call and see what the turn does, then call `run_turn` with a `Conversation` and a `Provider`. `crates/botd-loop/tests/turn.rs` runs a whole turn with no botd code.

An iPhone or Mac app links the Swift package `BotdLoop`; [crates/botd-loop-ffi/README.md](crates/botd-loop-ffi/README.md) shows how.

## Conversations

Each conversation is a plain JSONL file that a person can read and any program can carry on, roll back or fork. [docs/conversation.md](docs/conversation.md) specifies the format.

## Develop

Build and test from a clean checkout with rustup installed. No sibling repositories or Blood compiler are needed.

```sh
git clone https://github.com/odonckers/heme.git
cd heme
cargo build --workspace --locked
cargo test --workspace --locked
```

See [AGENTS.md](AGENTS.md) for the remaining checks. Commits follow Conventional Commits.
