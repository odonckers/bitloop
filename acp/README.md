# ACP stdio boundary

Use `acp.serve(config)` with one trusted `runner.runtime.Host`, one
`runner.provider.AI` and a shared `acp.Pipe` over stdin. The host supplies
compact JSON with cwd, settings.session.id, inboxID, created and the
instruction delta object named delta. Resolve settings from the same
host for each Host.load. Keep credentials outside this object. The runtime
owns requests, history, retries and settlement. For one prepared native read,
provide `acp.Approval(snapshot, cwd, freshPermissionID)` around X's execute
with the same pipe. Only botd decides. Keep IDs unique across requests.

This slice serves one ACP v1 initialize, session/new and session/prompt per
process. Use absolute canonical cwd and empty mcpServers. Frames are
LF-terminated UTF-8 JSON objects. Heme accepts up to 4 MiB before LF.
With botd, keep each encoded frame in either direction within 1 MiB
before LF, including JSON escaping and any turn metadata. String and signed
integer IDs round-trip. Plain text blocks join with LF, including botd's
intro. Slash commands, annotations and non-text prompts are unsupported.
The sink emits text or reasoning deltas and serial basename read updates.
An exact once reply can authorize a read. A cancelled choice rejects.
A matching session/cancel during approval closes the interaction. Malformed
or stale answers abort the worker. A supervisor must treat EOF or a failed
worker as loss and retire any pending request.

## Reproduce

Use Linux, Blood 0.0.22, Clang 19, Bun 1.4.4, Python 3 and GNU timeout.
Set OPENCODE to a clean disposable odonckers/opencode checkout at
`1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`, also verified in
anomalyco/opencode. See the [MIT notice](../runner/LICENSE.opencode).
From Heme run

```sh
(cd "$OPENCODE" && bun install --frozen-lockfile --ignore-scripts --filter @opencode/cli)
git fetch origin 3f9bca78d4972806349f71d9fc3031c810c7c5ee
git fetch origin 8d92421a4a5e648f651605d3aa3013bb2bc01472
git fetch origin e04728daa84e368493fe58528680078f5eee914d
bash acp/verify.sh "$OPENCODE"
```

The verifier stages the three pins without runner/acp. Only the temporary
test executable links tests/loopback.blood.in, deterministic host settings
and synthetic AI. The test executes the Blood session loop and native file
reader. The independent oracle executes packages/cli/src/acp/{prompt,
content,translate,permission,tool}.ts on deterministic event inputs.
It compares six full JSONL frames for an approved read with no save offer.
The test separately runs the save-bearing variant. The fork offers always
when save patterns exist. This boundary suppresses that option until
botd can acknowledge persistence and rejects a forged always.

The comparison covers ACP projection. It does not establish full upstream
runner parity. A production composition root, live HTTP, cancellation
during blocked provider I/O, retry presentation, concurrent calls, edit
and shell projection, additional turns, real botd supervision and macOS
remain unqualified. Never register the test executable as a product.
