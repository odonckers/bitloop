# botd-loop

botd's own agent loop as a library: it sends a conversation to a model's chat completions API with your key, streams the reply, has your program run the tools the model calls, and loops until the model answers. [botd](https://github.com/odonckers/botd) runs its bots on it, and your program can too. It was called Bitloop while it lived in botd.

| Crate | What it is |
| --- | --- |
| [`botd-loop`](crates/botd-loop) | The loop, model providers, and conversations kept as JSONL files |
| [`botd-loop-tools`](crates/botd-loop-tools) | Workspace tools for the loop (read, grep, find, ls, edit, write, fetch) with their guards |

## Use

Implement `Host` to pick the model, run each tool call and see what the turn does, then call `run_turn` with a `Conversation` and a `Provider`. `crates/botd-loop/tests/turn.rs` runs a whole turn with no botd code.

## Conversations

Each conversation is a plain JSONL file that a person can read and any program can carry on, roll back or fork. [docs/conversation.md](docs/conversation.md) specifies the format.

## Develop

See `AGENTS.md` for the rules and commands. Commits follow Conventional Commits.
