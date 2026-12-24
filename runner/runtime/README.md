# Heme supervised turn

This slice runs one ACP v1 text prompt in one process. The host owns IDs,
workspace, model, credentials, permissions and durable state. The linked
frontend offers a single optional read tool. Use a private, disposable,
case-sensitive project directory. No shell or edit tool is exposed by this
entry point.

## Build and check

Use Blood 0.0.22, Clang 19, libcurl development headers, Python 3.11+ and
Bun 1.4.4 on Linux. Run from a clean Heme checkout. The build stages the
committed runner and the pinned adapters in a temporary workspace. It makes
the curl service public in that workspace and permits its FFI dependency.

```sh
set -eu
git fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575 \
  413b54ada6a7f8ea773f967f8b939796db901df1 \
  8d92421a4a5e648f651605d3aa3013bb2bc01472 \
  78797acf45f490bbacde7c647669aab6f3596f9b
lab=$(mktemp -d)
(cd runner && blood check && blood test --engine vm && blood test --engine native)
bash runner/runtime/joint.sh
bash runner/runtime/build.sh "$lab/heme"
python3 -B runner/runtime/http_test.py "$lab/heme"
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q "$lab/reference"
git -C "$lab/reference" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$lab/reference" checkout -q --detach "$pin"
git -C "$lab/reference" fetch --depth=1 https://github.com/anomalyco/opencode.git "$pin"
test "$(git -C "$lab/reference" rev-parse FETCH_HEAD)" = "$pin"
(cd "$lab/reference" && bun install --frozen-lockfile --ignore-scripts)
python3 -B runner/runtime/compare.py "$lab/reference"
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

Set watchStdin for a duplex client that keeps stdin open during the request.
Only session/cancel notifications are supported while the model is streaming.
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
ACP frames and requests through the linked libcurl transport. It does not
establish byte parity for HTTP errors or all ACP output.

Unqualified areas include parallel tool fibers, scheduling before provider EOF,
retained large outputs, compaction, full context recovery, hooks beyond
identity, retry interruption during sleep, location handoff, persistent
grants, multiple prompts, real providers, Mac and botd supervision. The
library handles deferred serial tool completion. The host must only advertise
tools it can execute. No Codex adapter or Wire changes are included.
