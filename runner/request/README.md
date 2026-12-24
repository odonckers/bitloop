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
   results. Definitions use type, name, description and object inputSchema.
   Names must be unique and cannot start with digits.
3. `toolRequest(call, tools)` takes the snapshot arguments (sessionID, agent,
   messageID, call) and the prepared request's tools array. It returns the
   forwarded arguments with the definition Map encoded as ordered
   `[name, definition]` pairs. Unadvertised names fail at this adapter.
   The runner owns last-step suppression. Progress and cancellation effects
   stay outside JSON.
4. `executeTool(exit)` takes the trusted JSON Exit from Snapshot.execute and
   returns the filtered Exit. Text-only success and plain Tool.Error pass
   through. The first supported interaction in cause order becomes a single
   Fail, whether it arrived as Die or inside Tool.Error.error. Supported
   classes are Permission.DeclinedError, Permission.CancelledError and
   QuestionTool.CancelledError. Only the trusted adapter may translate
   instances to tags. A tag supplied by a model cannot establish class
   identity or grant permission.

## Reproduction

Run in a disposable working directory outside both checkouts. Use Bun 1.4.4,
Blood 0.0.22, Clang 19, Python 3 and a populated Bun cache matching bun.lock.
Set BUN_CACHE to that cache directory and HEME to this checkout with the
tape commit available. After fetching the
pinned sources, the oracle uses only local fixtures.

```sh
export HEME=/absolute/path/to/heme
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git clone --no-checkout https://github.com/odonckers/opencode.git oracle
git -C oracle checkout --detach "$pin"
git -C oracle fetch --depth=1 https://github.com/anomalyco/opencode.git "$pin"
test "$(git -C oracle rev-parse FETCH_HEAD)" = "$pin"
(cd oracle && bun install --frozen-lockfile --ignore-scripts --offline --cache-dir "$BUN_CACHE" --filter @opencode/core)
bash "$HEME/runner/request/verify.sh" oracle "$HEME"
```

The verifier creates a temporary package with a disposable HOME. It checks the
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
`d362cc39e9054618e461de89175671d80e6c054f` under `compatibility/opencode`.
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
cause. Six additional VM tests cover contracts and rejection. These checks
qualify only the local cases above.

Before replacing a fallback, independently qualify each remaining boundary.

- Compare stored transcript replay, media repair and limits, native metadata,
  context overflow recovery and project discovery.
- Exercise real plugin conversion, tool identity and renames, Code Mode,
  generation overrides, cache TTL and HTTP and WebSocket interceptors.
- Verify trusted error identity, missing snapshots, arbitrary defects, rich
  results, interrupts, progress, cancellation and retry callbacks. The JSON
  projection omits Effect context and callable fields.
- Qualify actual tool, permission and provider integrations, event ordering,
  finish and recovery paths separately. No live transport, credential handling,
  ACP, Wire or scheduling is supplied here.

Rollback by omitting this slice or reverting its cherry-pick. No package
manifest, Rust target, persisted format or launch path changes.
