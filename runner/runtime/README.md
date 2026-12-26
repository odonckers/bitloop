# Heme supervised turn

The worker serves one ACP v1 session per process. The host owns IDs,
workspace, model, credentials, permissions and durable state. The linked
frontend offers a single optional read tool. Use a private, disposable,
case-sensitive project directory. No shell or edit tool is exposed by this
entry point.

## Build and check

On Linux use Blood 0.0.22, Clang 19, libcurl development headers with
curl_easy_header and Python 3.11+. The reference also needs Bun 1.4.4.
Run from a clean checkout. [stage.sh](stage.sh) archives the runner and
ACP sender together from HEAD. Only the staged workspace
exposes Curl and grants the ACP package access to its FFI.

```sh
set -eu
lab=$(mktemp -d)
bash acp/tests/correlation.sh
bash runner/runtime/build.sh "$lab/heme"
python3 -B runner/runtime/http_test.py "$lab/heme"
python3 -B runner/runtime/two_test.py "$lab/heme"
(cd runner && blood check && blood test --engine vm && blood test --engine native)
bash runner/runtime/joint.sh
```

To include the botd ACP bridge and compare the runner against OpenCode,
continue in the same shell.

```sh
checkout_pin() {
  git init -q "$lab/$1"
  git -C "$lab/$1" fetch --depth=1 "https://github.com/odonckers/$1.git" "$2"
  git -C "$lab/$1" checkout -q --detach "$2"
}
checkout_pin botd bfc9afd525db26359c2cf55927ef7ab83fca6ee2
python3 -B runner/runtime/http_test.py "$lab/heme" "$lab/botd"
checkout_pin opencode 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
(cd "$lab/opencode" && bun install --frozen-lockfile --ignore-scripts)
python3 -B runner/runtime/compare.py "$lab/opencode"
python3 -B runner/runtime/two_test.py "$lab/heme" "$lab/opencode"
python3 -B runner/runtime/read_test.py "$lab/heme" "$lab/opencode"
```

## Contract

[http_test.py](http_test.py) constructs the complete compact HEME_SESSION
object and ACP frames. The host supplies the resolved language model and
matching ref, session, agent, text capabilities, empty cost table, limit,
modelName, initial rendered instructions, optional agentSystem, inbox ID,
creation time, instruction delta, fiber ID, cwd and unique ID arrays.
Keep assistantIDs and permissionIDs in allocation order. The transport
accepts host-provided HEME_CHAT_TOKEN separately for HTTPS. Tests use
unauthenticated IPv4 loopback only. Never put a credential in the model,
prompt, URL, ACP input or command arguments.

For optional ACP v1 turn correlation, send
`initialize.params.clientCapabilities._meta["botd.sh/turnCorrelationV1"] = true`.
Require the same flag in `result.agentCapabilities._meta` before using it.
On every negotiated prompt set `params._meta["botd.sh/turnId"]` to the
canonical, non-nil committed turn UUID. Each admitted ID is unique within
the session. Missing, malformed or reused IDs return -32602 before admission.
A refused prompt leaves its unused ID available. Every update and
permission request echoes the admitted ID
in the same field. Prompt results and permission replies keep their JSON-RPC
IDs. Without an echo, use one turn per worker for unambiguous attribution.
The linked single-turn `acp.serve` retains its original unnegotiated interface.

By default the worker accepts one prompt. For sequential prompts, supply
`nextPrompt` as an ordered array of additional host admissions such as
`[{"inboxID":"msg_next","created":"1970-01-01T00:00:01.000Z"}]`.
A single object still reserves one follow-up. Reserve an assistant ID per
model step and a permission ID per read. A read, final answer and follow-up
answer need three assistant IDs. Wait for each result before the next prompt.

History accepts plain text ending in stop, optionally preceded in that
turn by one approved, successful, untruncated local read. The next request
includes the original tool call and result. Each new read requires fresh
approval. Model and instructions stay fixed. Exhausted admissions, other
tool histories, reasoning, retries, native text metadata or interruption
end continuation. Further prompts return -32602. State ends at process exit.

The fork tests compare ordered text and delta IDs, and Chat messages after
a read with a synthetic tool result. They exclude the host system prompt.

A literal slash or a slash followed by whitespace is text. A leading
slash command such as /help returns -32602 before any provider request.

Set watchStdin for a duplex client that keeps stdin open during the request.
Only session/cancel notifications are supported while the model is streaming.
A matching session/cancel also interrupts pending approval.
The alternate cancelFD3 option lets a supervisor interrupt a blocked transfer
through descriptor 3. The two flags are mutually exclusive. With read enabled,
wait for session/request_permission before sending the matching once or
reject reply. Unsupported inputs, missing IDs and host failures stop the turn.
Never replay a failed mutation. The underlying read implementation supports
bounded ASCII LF files at the project root.

For a linked host, call runner.runtime.open on a newly admitted session and
run under Host, AI and Publications. On session.synthetic, supply the actual
event ID as Loaded.syntheticEventID on the next load. The stdio binding
does not supply synthetic event IDs. The native snapshot owns permission
delivery and returns an Effect Exit. Never also invoke runner.hold.

## Source and evidence

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share the commit above. See the [MIT notice](../LICENSE.opencode).
Under packages/core/src, the sources are session/model-request.ts,
plugin/identity.ts, session/runner/{llm,step,publish-stream-event,retry,to-llm-message}.ts,
session/message-updater.ts, tool-output.ts and session/to-session-error.ts.
The event-to-message ID mapping comes from packages/schema/src/session-message.ts.
The stream boundary is packages/ai/src/route/client.ts.

The differential driver executes the pinned SessionRunner scenarios with
TestLLM stimuli. An independent prompt supplies settings and external
observations. The comparison checks the entire request, publication and
exit byte stream, including final newlines. The HTTP test separately checks
ACP frames and requests through the linked libcurl transport. The optional botd test
uses open_env, a fresh modeless session and synthetic request_resolved
rows to approve or reject a read. It also cancels during approval.
This does not establish byte parity for HTTP errors or all ACP output.

Unqualified areas include parallel tool fibers, scheduling before provider EOF,
retained large outputs, compaction, full context recovery, hooks beyond
identity, retry interruption during sleep, location handoff, persistent
grants, persistent sessions, real providers, Mac and full daemon supervision. The
library handles deferred serial tool completion. The host must only advertise
tools it can execute. No Codex adapter or Wire changes are included.
