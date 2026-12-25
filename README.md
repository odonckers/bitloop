# Heme

[Replay a denied edit offline](runner/README.md#reproduce). You’ll see the request to edit `value.js`, the rejection and an interrupted step. The runner uses a recording and leaves your files alone.

Heme is a Blood preview of [OpenCode’s agent loop](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/runner). The standalone program runs one recorded attempt. Installing [Bot D](https://botd.sh/basics) does not enable Heme. Bot D controls scheduling, grants, decisions and durable history.

## Replay the Blood experiment

| Goal | Start here |
| --- | --- |
| Check all six attempts against recorded bytes | [Compare recordings](runner/README.md#compare-recordings) |
| Understand what the runner accepts | [Input and output](runner/README.md#scope) · [OpenCode MIT notice](runner/LICENSE.opencode) |
| Check a whole turn, including model requests | [Session comparison](runner/outer/README.md#whole-session-comparison) |
| Test one fixed prompt under Bot D | [Disposable ACP lab](runner/acp/README.md) |

## Use the Rust loop

For an application that needs a model conversation, Bot D uses the published [`botd-loop` library](crates/botd-loop/src/lib.rs). Implement `Host` to choose the model, handle tool calls and receive events. [The turn tests](crates/botd-loop/tests/turn.rs) show how to call `run_turn` with a local server.

Add [`botd-loop-tools`](crates/botd-loop-tools/src/lib.rs) for guarded workspace operations. For an iPhone or Mac app, [build the Swift package](crates/botd-loop-ffi/README.md#build) and supply your own tools.

## Conversations

[Read, resume or fork a conversation](docs/conversation.md) saved by `botd-loop`. Runner traces record events for comparison and use a different format.

## Develop

Choose the [Blood checks](runner/README.md#compare-recordings) or the [library checks](AGENTS.md#commands) for your change. To regenerate expected output, follow the [capture guide](compatibility/opencode/README.md#reproduce).
