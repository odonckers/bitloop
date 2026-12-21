# botd-loop

Embed a tool-calling agent in a Rust or Swift application. The loop streams a model's reply, passes tool calls to your program and sends the results back to the provider until the turn ends.

The library runs without a botd daemon. [botd's native harness](https://botd.sh/harnesses#the-botd-harness) is one host. It links the Rust crates directly, so there is no daemon wire version to match. The loop was called Bitloop when it lived in [botd](https://github.com/odonckers/botd).

## Try a turn

From this checkout with Rust 1.99.1, run the [turn example](./crates/botd-loop/tests/turn.rs) as a test. A local stub asks for the time, the host runs the clock tool and the model answers. No API key is needed.

```sh
cargo test --locked -p botd-loop --test turn
```

## Use

| Crate | What it is |
| --- | --- |
| [`botd-loop`](crates/botd-loop) | The loop, model providers, and conversations kept as JSONL files |
| [`botd-loop-tools`](crates/botd-loop-tools) | Workspace tools for the loop (read, grep, find, ls, edit, write, fetch) with their guards |
| [`botd-loop-ffi`](crates/botd-loop-ffi) | The loop for Swift and other languages through UniFFI, and the Swift package `BotdLoop` (`Package.swift`) |

Implement `Host` to pick the model, run each tool call and see what the turn does, then call `run_turn` with a `Conversation` and a `Provider`.

For iPhone and Mac apps, [build the XCFramework and link `BotdLoop`](crates/botd-loop-ffi/README.md).

## Conversations

Each conversation is a plain JSONL file that a person can read and any program can carry on, roll back or fork. [docs/conversation.md](docs/conversation.md) specifies the format.

<a id="develop"></a>

## Contributing

See [AGENTS.md](./AGENTS.md) for the development workflow and checks. Commits follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/).

## License

[MIT](./LICENSE).
