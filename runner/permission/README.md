# Permission calls in the recorded runner

This port covers the local tool calls in the OpenCode reference turn. It preserves the distinction between a configured denial, which fails the tool, and a declined prompt, which can stop the step. The enclosing runner owns that mapping.

## Sources

Both [the fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) are pinned at `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`. See [LICENSE.opencode](../LICENSE.opencode) for the MIT notice.

| Blood | OpenCode |
| --- | --- |
| `policy.blood` | `packages/core/src/permission.ts` configured and evaluateInput, `packages/core/src/permission/policy.ts` relevant, matchLast, evaluate and evaluateAll, literal and full-star subset of `packages/core/src/util/wildcard.ts` |
| `service.blood` | `packages/core/src/permission.ts` request, create, blocked, ask, assert, allows, reply and close, plus `packages/schema/src/permission.ts` events and types |
| `oracle.mjs` | Runs the original Permission.node. Host fixtures and bus recording follow Heme `d362cc39e9054618e461de89175671d80e6c054f`, `compatibility/opencode/attempt.mjs` |

## Calling from Blood

Include `policy.blood` and `service.blood` in the runner package. Create one `runner.permission.Service.new()` per location. Serialize calls. The three JSON arguments below show the required field order for input, configured rules and reply respectively.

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

## Qualification boundary

Use only for the recorded profile. A present build agent supplies the ordered rules array, with no session overrides, saved grants, managed statements, unattended mode or hook changes. The session exists. Paths are local and case sensitive with explicit empty aliases. A tool source, supplied permission ID and session ID are required. Actions are read, edit and bash. Resources exclude colons, backslashes and leading double slashes. Patterns are literals or a single full star. The last matching rule per resource wins. Unmatched resources ask. Deny takes precedence over ask, then allow. An empty resource list allows.

All JSON calls fail with `runner.permission.Unsupported` on unsupported shapes or noncanonical bytes, including unknown fields, save, metadata, partial globs and invalid replies. Callers must check the host profile separately and preserve errors. Never convert unsupported input to approval or strip fields to fit this profile.

Before replacing the fallback, qualify each remaining boundary against upstream.

- Exercise actual botd delivery, durable decisions, callback errors, interruption, session deletion, races and nested call routing. Current bus recordings assume successful publication.
- Qualify saved grants, always with save and reevaluation, managed and unattended policy, hooks, missing sessions or agents, session overrides, full wildcard matching, path aliases and machine case rules.
- Qualify generated IDs, other agents and actions, optional sources, metadata, broader JSON encodings and integration with the complete step and tool error handlers. The shared stop and last tapes contain no permission calls.

Rollback by omitting or reverting this slice. Existing Rust and Swift entry points remain unchanged.

## Reproduce on Linux

Use Blood 0.0.22, Clang 19, Bun 1.4.4, Git, Bash and GNU coreutils. From the Heme checkout, with a fresh disposable sibling for the pinned oracle, run

```sh
git fetch origin d362cc39e9054618e461de89175671d80e6c054f
git clone --no-checkout https://github.com/odonckers/opencode.git ../permission-oracle
git -C ../permission-oracle checkout --detach 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
(cd ../permission-oracle && bun install --frozen-lockfile --ignore-scripts)
bash runner/permission/verify.sh ../permission-oracle
```

The script reruns the pinned Bun step and compares all six input and trace files with `cmp`. It then drives the original permission service and a temporary Blood package with identical operation inputs. It runs `blood check`, `blood test --engine vm` and `blood build`, executes the native driver and compares raw bytes. Expect five VM tests, 48 calls, 28 publishes and nine correlation lines, totaling 85 lines and 8,620 bytes. Only the permission portion runs in Blood. No provider connection is needed.
