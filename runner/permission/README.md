# Runner permissions

This port covers the local tool calls in the OpenCode reference turn. It preserves the distinction between a configured denial, which fails the tool, and a declined prompt, which can stop the step. The enclosing runner owns that mapping.

## Sources

Both [the fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) are pinned at `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See [LICENSE.opencode](../LICENSE.opencode) for the MIT notice.

| Blood | OpenCode |
| --- | --- |
| `policy.blood` | `packages/core/src/permission.ts` configured and evaluateInput, `packages/core/src/permission/policy.ts` relevant, matchLast, evaluate and evaluateAll, literal and full-star subset of `packages/core/src/util/wildcard.ts` |
| `service.blood` | `packages/core/src/permission.ts` request, create, blocked, ask, assert, allows, reply and close, plus `packages/schema/src/permission.ts` events and types |
| `oracle.mjs` | Runs the original Permission.node. Host fixtures and bus recording follow Heme `5b75f284d622fc70b12a3e6889317ff896b01575`, `compatibility/opencode/attempt.mjs` |
| `file.blood` | `packages/core/src/file-access.ts` authorizeRead and aliases, `file-write.ts` authorize, `permission.ts` evaluateInput, request and reply, `permission/policy.ts` candidates and fallback, `permission/saved.ts` AddInput |

## Direct read and edit

Use the `runner.permission` namespace. The caller implements the two
`runner.tools.Permission` operations and owns the suspension boundary.
Create one `Service.new()` per location. Obtain a fresh trusted
`ToolPolicy { root, rules, saved, unattended }` for each call.

- `root` is the same canonical absolute POSIX root supplied to the file tool.
  `rules` is the ordered compact JSON rules array below. Only literal patterns
  and the full star are supported. The last rule matching either the basename
  or its absolute alias wins.
- `saved` defaults to `"[]"`. Pass only project-scoped action/resource
  projections supplied by the trusted host, e.g. `[{"action":"read","resource":"*"}]`.
  Only read and edit full-star saves are supported. They can settle ask,
  never override deny. A save offer on the call is not a saved approval.
- `unattended` defaults to false. True represents OpenCode's empty unattended
  rules array. An unresolved ask becomes a BlockedError with the upstream reason.
  Never take the policy, permission ID, project, root or replies from model input.

Pass the exact compact AssertInput and AssertOptions from the plugin, in order.
For a read under `/project` they look like this.

```json
{"action":"read","resources":["value.js"],"save":["*"],"sessionID":"ses_reference","agent":"build","source":{"type":"tool","messageID":"msg_0","id":"call_0"}}
```

```json
{"aliases":{"value.js":["/project/value.js"]}}
```

Keep the file tool's single nonhidden ASCII basename, build agent, tool source
and exact alias. Edit may include `metadata` after `save`, with one modified
file preview (`file`, `patch`, `status`, `additions`, `deletions`) for the same
target and one line replaced. The trusted plugin computes the patch. This port
checks the shape and file identity and forwards it without applying it.

| Call | Contract |
| --- | --- |
| `service.assert_tool(id, input, options, policy)` | Supply a host-issued `per_…` ID separately. Some contains the immediate Effect Exit. None means suspend until the matching settlement. Only the canonical void Success permits the operation. |
| `tool_allows(input, options, policy)` | Boolean for the nonprompting read hint check. |
| `service.reply(raw)` | Use for once and reject. Feedback, cancellation and batch rejection follow the recorded service below. |
| `service.reply_saved(raw, project_id)` | Use for always on a single pending file request. Provide `Saved.add(input: str) fails { Unsupported }` to acknowledge the exact upstream AddInput, e.g. `{"projectID":"global","action":"read","resources":["*"]}`. |

Forward events and settlements as described below. The replied event is
queued before the save callback. The assertion succeeds only after the
callback returns successfully. botd owns persistence and decisions. Refresh
the saved projection from it for subsequent calls. On callback failure abort
the operation and discard that service instance. Never retry a mutation on
a permission error. Concurrent pending requests requiring reevaluation on
always, managed statements, hooks, nonempty unattended rules, machine paths,
and durable host delivery remain unqualified. Reject unsupported host profiles
before calling. Propagate `Unsupported` without a fallback grant.

## Recorded calls

Include `policy.blood`, `service.blood` and `file.blood` in the runner package. Create one `runner.permission.Service.new()` per location. Serialize calls. The three JSON arguments below show the required field order for input, configured rules and reply respectively.

```json
{"id":"per_read","sessionID":"ses_reference","agent":"build","action":"read","resources":["value.js"],"source":{"type":"tool","messageID":"msg_read","id":"call_read"}}
```

```json
[{"action":"*","resource":"*","effect":"ask"}]
```

```json
{"requestID":"per_read","reply":"once"}
```

| Call | Result |
| --- | --- |
| `service.ask(input, rules)` | Compact Effect Exit string with AskResult value `{"id":"per_read","effect":"ask"}` on this input. A prompt stays pending without a waiting assert. |
| `runner.permission.allows(input, rules)` | Boolean Exit. Never publishes. |
| `service.assert_permission(input, rules)` | `Option<str>`. Some holds the immediate Exit. None means suspend until that ID appears in `service.settled`. |
| `service.reply(reply)` | Void or missing-request Exit. Accepts once, always or reject with optional trailing string field `message`. |
| `service.close()` | Void Exit. Records reject for outstanding prompts and cancels suspended assertions. |

After each operation, forward new `service.events` strings in order to the host callback, then consume `service.settled` entries by `id` and `exit`. Clear both vectors after consumption. Events use the shared tape's `publish` wrapper. The driver records the direct Exit before reading resumed assertions. Bare ID lines correlate those assertions with the Bun fibers joined by the oracle. These lines belong only to the test driver. No fields are added to Exits or events.

The host must route prompts to botd and pass back its recorded decisions. This module has no durable grants, storage, transport or scheduler. Pending assertions must stay suspended until resolved. A configured deny yields Fail with BlockedError and relevant rules. A reject with nonempty feedback yields Fail with CorrectedError for the same session and message batch. Empty or absent feedback yields Die with DeclinedError. Shutdown yields Die with CancelledError. Duplicate prompts fail ask and defect assert.

## Recorded profile boundary

Use only for the recorded profile. A present build agent supplies the ordered rules array, with no session overrides, saved grants, managed statements, unattended mode or hook changes. The session exists. Paths are local and case sensitive with explicit empty aliases. A tool source, supplied permission ID and session ID are required. Actions are read, edit and bash. Resources exclude colons, backslashes and leading double slashes. Patterns are literals or a single full star. The last matching rule per resource wins. Unmatched resources ask. Deny takes precedence over ask, then allow. An empty resource list allows.

The recorded API fails with `runner.permission.Unsupported` on unsupported shapes or noncanonical bytes, including unknown fields, save, metadata, partial globs and invalid replies. Callers must check the host profile separately and preserve errors. Never convert unsupported input to approval or strip fields to fit this profile.

Before replacing the fallback, qualify each remaining boundary against upstream.

- Exercise actual botd delivery, durable decisions, callback errors, interruption, session deletion, races and nested call routing. Current bus recordings assume successful publication.
- Qualify saved grants, always with save and reevaluation, managed and unattended policy, hooks, missing sessions or agents, session overrides, full wildcard matching, path aliases and machine case rules.
- Qualify generated IDs, other agents and actions, optional sources, metadata, broader JSON encodings and integration with the complete step and tool error handlers. The shared stop and last tapes contain no permission calls.

Rollback by omitting or reverting this slice. Existing Rust and Swift entry points remain unchanged.

## Reproduce on Linux

Use Blood 0.0.22, Clang 19, Bun 1.4.4, Git, Python 3, Bash and GNU coreutils.
From Heme's root with a writable scratch parent, run

```sh
set -eu
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git fetch origin 5b75f284d622fc70b12a3e6889317ff896b01575 \
  bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2 6fe28e50bf0a47cd96a0e498749f8b1da79f641b
lab=$(mktemp -d "$PWD/../permission.XXXXXXXX")
git init -q "$lab/source"
git -C "$lab/source" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$lab/source" checkout -q --detach "$pin"
mkdir "$lab/home"
(cd "$lab/source" && HOME="$lab/home" bun install --filter @opencode/core --frozen-lockfile --ignore-scripts)
bash runner/permission/verify.sh "$lab/source"
bash runner/permission/verify_files.sh "$lab/source"
```

Both scripts check the pin and MIT notice, run `blood check`,
`blood test --engine vm` and native builds, and remove their temporary packages.
The first compares six PR #8 tapes and the original service trace (48 calls,
85 lines, 8,620 bytes). The second overlays only the prototype tools in
a disposable PR #9 package. `runner/tools.blood` uses namespace `runner` and
`runner/tools/` uses `runner.tools`. Both compile together.

The second script instruments the pinned test host with `file_fixture.py`.
It executes the fork's read/edit plugins and Permission.node with synthetic
host inputs and records the bus. It compares the exact publish wrappers and
terminal Exit or boolean before sending Blood's answer to the native tools.
Expect 36 snapshot Exits, 30 permission calls, 52 permission publications,
file byte checks and three real SessionStep attempts. Seven additional calls
cover save, fallback, absolute deny and rule order for 40 callbacks in total.
The save test compares AddInput and supplies a subsequent host projection.
Each probe gets one callback. Live suspension, persistent storage and botd
integration require separate qualification. No provider connection is needed.
