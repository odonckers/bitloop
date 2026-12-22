# botd-loop

botd's own agent loop as a library: it sends a conversation to a model's chat completions API with your key, streams the reply, has your program run the tools the model calls, and loops until the model answers. [botd](https://github.com/odonckers/botd) runs its bots on it, and your program can too. It was called Bitloop while it lived in botd.

| Crate | What it is |
| --- | --- |
| [`botd-loop`](crates/botd-loop) | The loop, model providers, and conversations kept as JSONL files |
| [`botd-loop-tools`](crates/botd-loop-tools) | Workspace tools for the loop (read, grep, find, ls, edit, write, fetch) with their guards |
| [`botd-loop-ffi`](crates/botd-loop-ffi) | The loop for Swift and other languages through UniFFI, and the Swift package `BotdLoop` (`Package.swift`) |

## Use

Implement `Host` to pick the model, run each tool call and see what the turn does, then call `run_turn` with a `Conversation` and a `Provider`. `crates/botd-loop/tests/turn.rs` runs a whole turn with no botd code.

An iPhone or Mac app links the Swift package `BotdLoop`; [crates/botd-loop-ffi/README.md](crates/botd-loop-ffi/README.md) shows how.

## Standalone streaming chat

Build the example and send two prompts from separate processes. The demo uses a temporary HTTP server on loopback, ignores API keys and makes no model calls. It streams two text fragments per reply. The second reply should report two user messages in context.

```sh
cargo build --locked --workspace --example chat
umask 077
chat_dir=$(mktemp -d)
printf 'First prompt' | target/debug/examples/chat --demo "$chat_dir/demo.jsonl"
printf 'Follow up' | target/debug/examples/chat --demo "$chat_dir/demo.jsonl"
```

Running the example without arguments prints help. **Live requests can cost money.** Only use `--live` after choosing a trusted HTTPS endpoint and authorizing the cost. Set `BOTD_LOOP_API_KEY` in the environment for that endpoint. Choose a model your account can access. These examples assume the private directory created above.

```sh
printf 'What is a socket?' | target/debug/examples/chat --live mistral https://api.mistral.ai/v1 mistral-small-latest "$chat_dir/mistral.jsonl"
printf 'What is a socket?' | target/debug/examples/chat --live openai "$OPENAI_BASE_URL" "$OPENAI_MODEL" "$chat_dir/other.jsonl"
```

The OpenAI-compatible base URL should include the API version path. The client appends `/chat/completions` and disables redirects and system proxies. It reads one prompt through EOF, streams reply text to stdout and runs no tools. The provider library can retry busy or timed-out requests twice.

Repeat with the same file to resume. Each request sends the active history to the selected endpoint. Use a separate file for each provider unless you intend to share that history. Keep plaintext files private and run one writer per file. A failed turn can leave its prompt on disk. Inspect the file before retrying.

## Standalone coding evaluation

On Debian Linux, [run a reviewed coding turn](docs/code.md) with a local model socket. The example reads a two-file snapshot, asks before each edit or test, runs Python unit tests in Bubblewrap and saves a tested candidate separately for review. It does not write to the original project.

## Conversations

Each conversation is a plain JSONL file that a person can read and any program can carry on, roll back or fork. [docs/conversation.md](docs/conversation.md) specifies the format.

## Develop

See `AGENTS.md` for the rules and commands. Commits follow Conventional Commits.
