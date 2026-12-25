# Resume text history

`runner.session.resume(sessionID, inboxID, text, created, delta, snapshot, target, current)`
returns a `runner.outer.Session` for one new plain prompt. Use the same resolved
model for `target` (JSON cursor) and `nextRequest`. Pass the serving credential
ID as `current`, or an empty string when unknown. Never pass a key.

The host supplies a private, validated JSON snapshot with unique keys,
`sessionID` and `messages` from OpenCode Session.messages, newest first.
Use complete user and assistant pairs with unique IDs, plain text and
finish `stop`. The runner restores chronological context and publishes
only the new admission. Keep snapshots and requests private. Native state
replays under the API metadata key or provider name when model and provider
match and no two known credential IDs differ.

Storage, compaction, interrupted turns, tools, reasoning and ACP resume
remain outside this entry point. The host must supply the entire history
for the session and resolve the instruction delta.

[OpenCode](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session)
defines projection in runner/to-llm-message.ts and credential matching in
history.ts. See the [MIT notice](../LICENSE.opencode).

Use Blood 0.0.22, Bun 1.4.4 and Python 3.11+ with a clean checkout at that pin.

```sh
(cd "$OPENCODE" && bun install --frozen-lockfile --ignore-scripts --filter @opencode/core)
(cd runner && blood check && blood test --engine vm && blood test --engine native)
python3 -B runner/session/compare.py "$OPENCODE"
```

The differential runs three prompts through one SessionRunner with TestLLM.
It compares each full request byte for byte against a fresh native process
using stored messages and separately observed settings.
