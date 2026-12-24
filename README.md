# bitloop

botd's own agent loop as a library: it sends a conversation to a model's chat completions API with your key, streams the reply, has your program run the tools the model calls, and loops until the model answers. [botd](https://github.com/odonckers/botd) runs its bots on it, and your program can too.

The repository is now [bitloop](https://github.com/odonckers/bitloop).
The published crate names and Swift package product are unchanged.
See the [architecture guide](https://botd.sh/architecture/#bitloop) for how the daemon uses the loop.

| Crate | What it is |
| --- | --- |
| [`botd-loop`](crates/botd-loop) | The loop, model providers, and conversations kept as JSONL files |
| [`botd-loop-tools`](crates/botd-loop-tools) | Workspace tools for the loop (read, grep, find, ls, edit, write, fetch) with their guards |
| [`botd-loop-ffi`](crates/botd-loop-ffi) | The loop for Swift and other languages through UniFFI, and the Swift package `BotdLoop` (`Package.swift`) |

## Use

Implement `Host` to pick the model, run each tool call and see what the turn does, then call `run_turn` with a `Conversation` and a `Provider`. `crates/botd-loop/tests/turn.rs` runs a whole turn with no botd code.

An iPhone or Mac app links the Swift package `BotdLoop`; [crates/botd-loop-ffi/README.md](crates/botd-loop-ffi/README.md) shows how.

## Conversations

Each conversation is a plain JSONL file that a person can read and any program can carry on, roll back or fork. [docs/conversation.md](docs/conversation.md) specifies the format.

## Develop

See `AGENTS.md` for the rules and commands. Commits follow Conventional Commits.
