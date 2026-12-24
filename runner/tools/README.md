# Direct read and edit

`runner.tools` ports the local file branch of OpenCode's `Tool.Snapshot.execute`.
It takes the runner's call after request preparation and returns the snapshot
Exit before interaction filtering. It has no scheduler, grant store, shell,
provider or transport.

## Source map

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`.
The [MIT notice](../LICENSE.opencode) covers these ports and the test adaptations.

| Blood | Pinned source under `packages/core/src/` |
| --- | --- |
| `snapshot.blood` | `tool.ts` Snapshot, snapshot.execute, executeTool and complete, `tool/runtime.ts` decodeInput, formatInputIssues, settle, settleError and normalizeContent |
| Permission operations | `file-access.ts` authorizeRead and aliases, `file-write.ts` authorize, `permission.ts` invocation and assert |
| `files.blood` read | `tool/plugin/read.ts` Plugin, toOutput and toModelContent, `tool/read-filesystem.ts` read and textPage |
| `files.blood` edit | `tool/plugin/edit.ts` Plugin, findOccurrences and the single-line portion of matchView, `tool/plugin/file-diff.ts` fileDiff, `file-write.ts` commit |
| `oracle.mjs` | `session/model-request.ts` primary and executeTool, `session/runner/step.ts` attempt, plus `packages/core/test/tool-{read,edit}.test.ts` and `test/lib/tool.ts` registration |

## Integration

Call `runner.tools.execute(root: str, snapshot: str) -> str` with
`runner.tools.Files` and `runner.tools.Permission` supplied by the caller.
The snapshot is compact JSON with the following upstream fields in order.

- `sessionID`, `agent`, `messageID` (the assistant message ID).
- `call` with type `tool-call`, id, name and input. The native inputs are
  `read({path, offset?, limit?})` and
  `edit({path, oldString, newString, replaceAll?})`.
- `definitions` is the trusted Map encoded as ordered pairs of advertised
  name and ToolDefinition. Obtain it from the prepared snapshot. Never accept
  the model's own definitions, permissions, root or host callbacks.

The caller is responsible for the last-step guard and provider-executed
calls. Use compact JSON with unique keys. Only direct, unrenamed tools are
supported. No registration or input-repair hooks run in Blood.

The result is the raw JSON Effect Exit. Success retains output, content and
metadata, including numbered read text, pagination or the exact edit patch.
A tool failure is Fail with Tool.Error. Permission decline and location
cancellation remain Die defects for the enclosing request layer. The caller
owns interaction filtering, truncation, publication and step outcomes.
`runner.tools.Unsupported`, `std.json.Bad` and `std.sys.IoError` indicate
an unsupported adapter case, invalid data or host failure. Propagate these
failures without retrying a mutation or treating a failure as approval.

### Permissions

The host implements two operations. Both take the serialized AssertInput and
AssertOptions, with the latter carrying the absolute aliases for the target.

- `assert_permission(input, options) -> str` suspends until the trusted
  assertion settles. Return its compact Effect Exit. Only the canonical
  void success `{"_id":"Exit","_tag":"Success"}` permits the operation.
- `allows(input, options) -> bool` checks existing permission without asking.
  The edit miss path checks read permission before it can expose a hint.

Keep `action`, `resources`, `save`, optional preview `metadata`, `sessionID`,
`agent` and tool source intact. The host correlates permission IDs and routes
decisions to botd. Read requests permission before reading contents. Edit
reads the source to compute the preview first, then waits for approval before
writing. A missing edit target fails before prompting. An ambiguous or missing
match still asks without preview. A correction preserves its feedback and
nested error. A blocked assertion preserves the denial reason and error.
The module never records a grant.

### Files

Bind `runner.tools.Local` with `std.sys.Fs` only for a fresh, private,
trusted absolute root with stable ancestors. Serialize calls for that root.
The root is a host capability and must never come from tool input. The local
adapter accepts one nonhidden ASCII basename of at most 128 bytes using
letters, digits, dot, underscore and hyphen. It requires a regular file with
one hard link, checks the directory and uses bounded no-follow reads. It
checks the source again after approval and uses atomic replacement.
This guards the disposable test profile. It does not implement upstream
locking, hostile concurrent directory isolation, file mode preservation or
formatting. A host with those requirements must provide qualified Files
operations for `load(file)` and `commit(file, text)`.

## Reproduction

Run in a disposable directory outside both repositories. Use Blood 0.0.22,
Clang 19, Bun 1.4.4, Python 3, GNU timeout and a populated Bun cache for the
pinned lockfile. Set HEME to this checkout and BUN_CACHE to that cache.

```sh
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git clone --no-checkout https://github.com/odonckers/opencode.git oracle
git -C oracle checkout --detach "$pin"
git -C oracle fetch --depth=1 https://github.com/anomalyco/opencode.git "$pin"
test "$(git -C oracle rev-parse FETCH_HEAD)" = "$pin"
(cd oracle && bun install --frozen-lockfile --ignore-scripts --offline --cache-dir "$BUN_CACHE" --filter @opencode/core)
git -C "$HEME" fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575 5a0bc47a94d505488716623694fca4e3c7c7ef72 245c1e68dc52653f702724cee03e0a6b655b2356 09c9749649f16f13972bf473a052449f0b338949
bash "$HEME/runner/tools/verify.sh" oracle
```

The verifier exports the pinned Heme runner, permission and request modules
into a disposable package. It runs `blood check`, `blood test --engine vm`
and `blood build runner.tools.main -o "$work/compare"`. The driver exists
only in this package. Its pipes carry the exact arguments and replies for
the two callbacks. They are test plumbing, outside the runner API.

The oracle uses the pinned PR #8 permissions fixture and recorded events.
It registers the actual read and edit plugins, calls the real snapshot, then
restores the same files at the same paths for the native executable. Both
sides invoke the fork's Permission service with deterministic IDs. The
verifier compares the callback bytes, ordered publications, snapshot stdout
and every fixture file. It retains the direct cases in `trace.jsonl` in the
printed disposable directory. No provider or shell tool runs.

The combined check runs the real SessionModelRequest and SessionStep twice
per case. The second pass delegates the snapshot call to Blood. It compares
the raw snapshot Exit before reconstituting the trusted DeclinedError class
for the Effect runtime. The taped filePath becomes path at the fixture
boundary on both sides. TestLLM supplies the recorded stream. The fixed
clock and stream barrier follow the tape. Formatting, instruction discovery,
step snapshots, output truncation and publication delivery are test boundaries.

### Isolated snapshot results

- 36 VM tests across the combined package, including four new tool tests.
- 36 direct comparisons, 30 permission operations and 52 permission
  publications. Cases cover same-path read/edit/read, pagination, empty and
  unterminated files, invalid arguments, missing files, identical and empty
  searches, multiple matches, replaceAll, a trailing-space match, decline,
  correction, unattended denial and close during approval.
- Read, edit and declined edit through SessionStep matched all 42 publications,
  step Exits and file bytes.
- Eight separate native checks cover symbolic links, hard links, malformed
  or absent settlements and a changed file during approval.

## Remaining qualification

- The integrated check in `bash runner/tools/verify-integrated.sh "$OPENCODE"` uses the current package. It stages the request, permission and file binaries in a disposable home. The pinned reference checkout, if separate, can be passed as the second argument. The native values are compared before being forwarded. The real SessionStep orchestrates this test. Verify live botd decision delivery and supervised filesystem effects separately.
- Qualify the full Blood session loop, parallel scheduling within a turn,
  locks, cancellation during writes, saved grants, retries and recovery.
- Qualify non-ASCII, CRLF, BOM, media, directories, path recovery and name
  suggestions, readable miss hints, negative offsets and oversized pages.
  The tested profile is ASCII LF text up to 50 KiB and 2,000 lines, positive
  page arguments, simple missing names without nearby candidates, and a
  single changed physical line with at most four diff context lines per side.
- Qualify arbitrary schema errors, hooks, alias repair, Code Mode, nested
  calls, durable execution and other tools independently.

Rollback by omitting or reverting this cherry-pick. No production entrypoint,
manifest, Rust fallback, Swift target or stored format changes.
