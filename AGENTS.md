# Heme

Follow [odonckers/conventions](https://github.com/odonckers/conventions) for the rules every odonckers repository shares. This file adds only this project's own.

Start with the [offline replay](runner/README.md#reproduce). Keep the [OpenCode source pin and MIT notice](runner/README.md#source) and compare behavior against the original implementation. Preserve the [recordings](compatibility/opencode/README.md) and independent oracle tests. Use only synthetic inputs.

Keep the published Rust crates `botd-loop` and `botd-loop-tools` as the fallback. Preserve the Swift product `BotdLoop` and binary target `BotdLoopFFI`.

Follow [Bot D’s Blood package requirements](https://github.com/odonckers/botd/issues/195). Reuse botd’s checksum-verified installer and run `blood check` and `blood test --engine vm` in `runner/` alongside existing CI checks. Bot D supervises the worker and owns scheduling, grants, decisions and durable history.

## Rules

- botd-loop knows nothing of botd, bots, tasks or daemons. The program that links it implements `Host` to pick the model, run tools and watch the turn.
- The conversation file format is specified in `docs/conversation.md`. A change a reader of those files could observe goes into the spec first, with its version.
- `botd-loop-tools` holds the workspace tools and their guards. It does not depend on `botd-loop`.
- `botd-loop-ffi` is a thin UniFFI layer over `botd-loop` for Swift (`BotdLoop`, `Package.swift` at the root because SwiftPM needs it there). Swift builds and tests only on macOS, in CI's `swift` job.
- No telemetry. A request goes only to the provider the caller names, with the caller's key.

## Commands

From the repository root, run the checks for each affected package.

- For Blood, run the [recording checks](runner/README.md#compare-recordings), then [compare against OpenCode](runner/differential/README.md#run-from-heme). See [runner CI](.github/workflows/runner.yml) for the checksum-verified compiler and additional drivers.
- For the Rust workspace, use rustup with [the pinned toolchain](rust-toolchain.toml). The turn tests use a local stub provider.

```sh
cargo fmt --all --check
cargo clippy --workspace --all-targets --features botd-loop-ffi/bindgen --locked -- -D warnings
cargo test --workspace --locked
```

- For bindings and macOS tests, follow the [Swift build guide](crates/botd-loop-ffi/README.md#build).
- To try a change in botd locally, point its workspace at this checkout with `[patch.crates-io]`.
