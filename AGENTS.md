# Heme

Follow [odonckers/conventions](https://github.com/odonckers/conventions) for the rules every odonckers repository shares. This file adds only this project's own.

botd-loop is botd's own agent loop as a library: a conversation, a model provider and a loop that runs tool calls. [botd](https://github.com/odonckers/botd) runs its bots on it through its `botd-harness-botd` adapter, and any other program can link it.

Keep the published Rust crates `botd-loop` and `botd-loop-tools` as the fallback. Preserve the Swift product `BotdLoop` and binary target `BotdLoopFFI`.

The experimental Blood worker `heme` runs under botd's supervision. Use [odonckers/opencode](https://github.com/odonckers/opencode) as the compatibility reference. The [reference turn](https://github.com/odonckers/botd/issues/201), [port](https://github.com/odonckers/botd/issues/202), [provider helper](https://github.com/odonckers/botd/issues/203) and [supervision tests](https://github.com/odonckers/botd/issues/204) are separate work.

For changes in `blood/`, follow [botd#195](https://github.com/odonckers/botd/issues/195). Reuse botd's checksum-verified Blood installer and run `blood check` and `blood test --engine vm` in the package directory alongside the existing CI checks.

## Rules

- botd-loop knows nothing of botd, bots, tasks or daemons. The program that links it implements `Host` to pick the model, run tools and watch the turn.
- The conversation file format is specified in `docs/conversation.md`. A change a reader of those files could observe goes into the spec first, with its version.
- `botd-loop-tools` holds the workspace tools and their guards. It does not depend on `botd-loop`.
- `botd-loop-ffi` is a thin UniFFI layer over `botd-loop` for Swift (`BotdLoop`, `Package.swift` at the root because SwiftPM needs it there). Swift builds and tests only on macOS, in CI's `swift` job.
- No telemetry. A request goes only to the provider the caller names, with the caller's key.

## Commands

- `cargo test --workspace --locked`: unit tests and the turn tests against a stub provider.
- `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --features botd-loop-ffi/bindgen --locked -- -D warnings`.
- `crates/botd-loop-ffi/scripts/swift-bindings.sh` generates the Swift bindings on Linux or macOS; `crates/botd-loop-ffi/scripts/build-xcframework.sh` then `swift test` builds and tests the package on macOS.
- To try a change in botd before it is published, point botd's workspace at this checkout with `[patch.crates-io]`.
