# Local model requests

This is the deterministic request boundary of OpenCode's session runner. It has no
I/O, tool executor, provider connection, decision authority or durable state. It
can be imported under `runner.request` in a Blood 0.0.22 package. The Rust
fallbacks remain in place.

## Source map

Both [odonckers/opencode](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [anomalyco/opencode](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
use commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac` here. The prompt and
ported code retain the MIT notice in [LICENSE.opencode](../LICENSE.opencode).

| Blood | Source under `packages/core/src/` unless indicated |
| --- | --- |
| `prepare.blood` | `session/model-request.ts` layer's prepare, provider, outputLimit and agentHook, `session/affinity.ts`, `app.ts`, `packages/ai/src/text.ts` request and `packages/ai/src/schema/messages.ts` Message.make |
| `system.blood` | System portion of baseTranscript, `session/system-prompt.ts`, `session/runner/prompt/system.txt` including final newline, `instructions/index.ts` join |
| `tools.blood` | prepare's given and hooked definitions with no hooks, executeTool's snapshot call and catchCauseFilter, `tool.ts` Snapshot |
| `file_definitions.blood` | Direct ToolDefinition bytes from `tool.ts` snapshot with `tool/plugin/read.ts` and `tool/plugin/edit.ts` registered, including the schemas from `tool/read-filesystem.ts` |
| File results and history | `tool/runtime.ts` settle and settleError, `session/runner/to-llm-message.ts` toolCall and toolResult, `session/to-session-error.ts` toSessionError |
| `json.blood` | Local serialization and subset checks only |

## Calling contract

All arguments and returns are Blood `str`. Pass compact Bun `JSON.stringify`
values in upstream field order, except for the plain kind and agentSystem
strings. Use trusted local inputs. The parser checks supported shapes and
retains raw nested values. It does not canonicalize arbitrary JSON or validate
tool schemas. Unsupported variants fail with `runner.request.Unsupported`.
Malformed input, missing fields and incorrect JSON types can fail with
`std.json.Bad`. Neither failure represents an upstream tool error.

1. `baseSystem(agentSystem, tools, initial)` takes an agent override (empty
   selects the upstream template), a ToolDefinition array, and rendered
   instruction records with key and text. It returns the SystemPart array.
   Tool guidance follows shell, write, edit order regardless of definition
   order. Rendered text keeps its source order and instruction metadata.
2. `prepare(kind, input)` accepts primary, generate, compaction or title.
   Input is the serializable subset of SessionModelRequest.Input built in
   [oracle.mjs](oracle.mjs). Supply session (id, projectID, optional parentID
   and fork.sessionID), agent, resolved model, system, messages and optionally
   tools.definitions and inputTokens (measured and estimated). Use the tape
   fixture's test provider, unauthenticated ChatCompletions API on
   `https://provider.invalid/v1`, empty cost and text capabilities. The
   resolved model includes its model object, ref, capabilities, cost and limit.
   A tape's short model ref alone is insufficient. Counts with estimates are
   bounded to unsigned 32-bit values. The result is the ordered JSON object
   containing event, request and options. Stored metadata remains in the
   event. History supports optional message IDs, user and assistant text,
   assistant tool calls and tool messages with text or text-only content
   results. Local history preserves explicit providerExecuted false and
   error results with tool.execution or permission.rejected and text content.
   Definitions use type, name, description and object inputSchema.
   Names must be unique and cannot start with digits.
3. `toolRequest(call, tools)` takes the snapshot arguments (sessionID, agent,
   messageID, call) and the prepared request's tools array. It returns the
   forwarded arguments with the definition Map encoded as ordered
   `[name, definition]` pairs. Unadvertised names fail at this adapter.
   The runner owns last-step suppression. Progress and cancellation effects
   stay outside JSON.
4. `executeTool(exit)` takes the trusted JSON Exit from Snapshot.execute and
   returns the filtered Exit. Text-only success, read pages, edit strings,
   Tool.Error and their metadata pass through byte for byte. A blocked or
   corrected permission inside Tool.Error remains an ordinary tool failure.
   The first supported interaction in cause order becomes a single
   Fail, whether it arrived as Die or inside Tool.Error.error. Supported
   classes are Permission.DeclinedError, Permission.CancelledError and
   QuestionTool.CancelledError. Only the trusted adapter may translate
   instances to tags. A tag supplied by a model cannot establish class
   identity or grant permission.

## Native read and edit integration

`fileDefinition(name)` returns one compact definition for `read` or `edit`.
The host first decides which names are available. Select only those names
and retain Tool.snapshot order (edit before read if both are present). Use
the resulting array for `baseSystem` and `input.tools.definitions`. A native
definition with outputSchema must match the corresponding pinned definition
exactly. The descriptions and schemas come from the fork. They describe the
full upstream plugins, including variants outside the qualified file adapter.
Existing definitions without outputSchema remain supported for tape replay.

Use the prepared request's tools array for `toolRequest`. The event contains
only description and input per tool. The request and forwarded Map entries
retain the original inputSchema and outputSchema. Leave validation of native
`path`, offset, limit, oldString, newString and replaceAll to the executor.
The request layer never translates filePath or invokes a tool.

Pass the resulting snapshot JSON to `runner.tools.execute(root, snapshot)`
with a trusted permission layer and confined file service. Pass its complete
Exit to `executeTool`. On success the value retains output, content and
metadata. A declined edit produces Fail with Permission.DeclinedError. The
step owns interruption and publication. This layer never grants access or commits
an edit. A trusted caller must correlate the reply and tool ID.

The pinned core still uses filePath or command in `adapter.blood` and a
supplied toolResult in `step.blood`. Its replay path does not call this file
executor. Integrating native calls requires forwarding path, save, aliases
and preview metadata through the permission service, avoiding duplicate
prompts, handling ordinary failures and passing successful values into step
settlement. The outer history projector handles a single local success and
rejects failed continuations. This slice does not alter those paths.

## Reproduction

Run in a disposable working directory outside both checkouts. Use Bun 1.4.4,
Blood 0.0.22, Clang 19, Python 3 and a populated Bun cache matching bun.lock.
Set BUN_CACHE to that cache directory and HEME to this checkout with the
pins available. The file comparison also uses GNU timeout. After fetching
the pinned sources, the oracles use only local fixtures.

```sh
export HEME=/absolute/path/to/heme
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git clone --no-checkout https://github.com/odonckers/opencode.git oracle
git -C oracle checkout --detach "$pin"
git -C oracle fetch --depth=1 https://github.com/anomalyco/opencode.git "$pin"
test "$(git -C oracle rev-parse FETCH_HEAD)" = "$pin"
(cd oracle && bun install --frozen-lockfile --ignore-scripts --offline --cache-dir "$BUN_CACHE" --filter @opencode/core)
git -C "$HEME" fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575 bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2 6fe28e50bf0a47cd96a0e498749f8b1da79f641b
bash "$HEME/runner/request/verify.sh" oracle "$HEME"
bash "$HEME/runner/request/verify-files.sh" oracle
```

The first verifier creates a temporary package with a disposable HOME. It checks the
source pin, working tree, license and tool versions, then runs the following
commands in that package.

```sh
blood check
blood test --engine vm
blood build runner.main -o compare
```

The retained `request-check.*/rows.jsonl` contains arrays of operation,
arguments and expected output. Each output is Bun's original JSON string.
The verifier checks it in the VM and compares native stdout as bytes, without
sorting keys, parsing the output, trimming whitespace or adding a newline.
The executable accepts the operation and arguments as separate argv entries.

## Evidence and qualification

The oracle reads read, edit, test, stop, denied and last from Heme
`5b75f284d622fc70b12a3e6889317ff896b01575` under `compatibility/opencode`.
Those captures bypass prepare. The oracle builds fresh inputs from their
messages, events, model identity and recorded results. The minimal object
schemas are local test definitions. It executes the original
SessionModelRequest layer, plugin registry, transport context and
`session/runner/step.ts` attempt. OpenCode's TestLLM plays the taped events.
The bus, snapshot and truncation services are test boundaries. No tool or
provider runs. The denied case supplies a real DeclinedError as a defect.
The runner consumes the exact prepared request on each attempt and never
calls the snapshot executor for stop or last.

The 77 byte comparisons cover 52 preparations (all four kinds, metadata,
tool history, affinity and budget cases), nine system arrays, four snapshot
calls captured from the runner and twelve Exit mappings including a mixed
cause. Twelve additional VM tests cover contracts and rejection.

The second verifier exports runner base `bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2`
and tools prototype `6fe28e50bf0a47cd96a0e498749f8b1da79f641b` into a
disposable directory. It overlays this request module and compiles both
native test drivers alongside the runner. The prototype's oracle runs its
36 direct cases and three attempts first. [file-oracle.mjs](file-oracle.mjs)
then reuses those fixtures and their typed Exits in the same Bun process.
It registers the actual plugins with Code Mode denied and compares 90
native stdout byte strings against the executed fork.

- Two exact definitions and six forwarded calls.
- Six prepared requests across the fork and Blood tool passes, plus 33
  follow-up requests using SessionModelRequest.replay on completed and
  failed tool states. Stop interactions have no follow-up in this test.
- 43 filtered Exits covering 36 direct outcomes, six step calls and one
  additional Tool.Error with edit metadata.

The three additional SessionStep comparisons cover read, edit and declined
edit. They use Blood's forwarded definitions and success values and compare
all 42 publications, step Exits and file bytes. The test retains runtime
error instances after byte comparison. The recorded filePath becomes path
in the pinned fixture before either execution. OpenCode supplies the
permission service, model request runtime and step. Provider events come
from TestLLM. No real provider, shell tool or botd transport runs. This
does not qualify a fully Blood outer loop.

Before replacing a fallback, independently qualify each remaining boundary.

- Compare stored transcript replay, media repair and limits, native metadata,
  context overflow recovery and project discovery.
- Exercise real plugin conversion, tool identity and renames, Code Mode,
  generation overrides, cache TTL and HTTP and WebSocket interceptors.
- Verify trusted error identity, missing snapshots, arbitrary defects, media
  results, interrupts, progress, cancellation and retry callbacks. The JSON
  projection omits Effect context and callable fields.
- Qualify actual tool, permission and provider integrations, event ordering,
  finish and recovery paths separately. No live transport, credential handling,
  ACP, Wire or scheduling is supplied here.

Rollback by omitting this slice or reverting its cherry-pick. No package
manifest, Rust target, persisted format or launch path changes.
