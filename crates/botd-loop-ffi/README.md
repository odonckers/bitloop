# botd-loop for Swift and other languages

Test a chat against a local server before connecting your app. From the Heme root with the [Rust toolchain](../../rust-toolchain.toml), run

```sh
cargo test --locked -p botd-loop-ffi
```

The tests exercise tool handling and cancellation without a provider account. To run the Swift tests, [build on macOS](#build).

`botd-loop-ffi` exposes [`botd-loop`](../botd-loop) through [UniFFI](https://github.com/mozilla/uniffi-rs). An app links the `BotdLoop` Swift package and talks directly to its configured provider. The app selects the conversation file and supplies any tools. The bindings include no workspace commands or Bot D daemon.

## Swift

Start with [ChatTests.swift](swift/Tests/BotdLoopTests/ChatTests.swift) for a complete local example. It opens a second agent on the same file and checks that the next request includes the first reply. The tool test shows how to implement `ToolHandler`.

- `Provider(api:baseUrl:key:)` names a provider: `.mistral` or `.openai`, its address, and its key. `Provider.mistral(key:)` and `Provider.openai(baseURL:key:)` are shorthands. Keep the key in the Keychain and pass it in. botd-loop never stores it or prints it. `models()` lists the provider's models.
- `Agent` holds one chat. Its conversation is a JSONL file at the path you choose: botd-loop starts it when the file is missing, and carries it on when it exists. The format is the [conversation file](../../docs/conversation.md).
- `agent.send(_:)` runs one turn and streams its `Event`s: `.text` and `.reasoning` pieces as they arrive, `.usage` token counts, and `.reply` once a model call's whole reply is saved. It throws a `BotdLoopError` when the turn fails. One turn runs at a time.
- `agent.cancel()` stops the running turn, and so does leaving the loop early. The conversation stays valid for the next turn.
- `agent.setModel(model:)` changes the model, from the next model call.

With no handler, the model is offered no tools. A call to a tool the handler does not list is answered with an error and never reaches it.

## Build

On Linux or macOS, `crates/botd-loop-ffi/scripts/swift-bindings.sh` generates bindings in `crates/botd-loop-ffi/build/swift`. Use the default Cargo target directory so the script can find the static library.

The Swift package needs macOS with Xcode. Run both commands from the repository root.

```sh
crates/botd-loop-ffi/scripts/build-xcframework.sh
swift test
```

The script builds the library for iPhone, the iOS simulator and macOS, all on Apple silicon, generates the bindings, and writes `crates/botd-loop-ffi/build/BotdLoopFFI.xcframework` and `crates/botd-loop-ffi/swift/Sources/BotdLoop/Generated/BotdLoop.swift`. Git ignores both. Add the local checkout as a package in Xcode after running the script.

## Releases

[Package.swift](../../Package.swift) expects a local `BotdLoopFFI` binary target. If Xcode cannot find it, run the [build](#build) in the checkout you added to Xcode.
