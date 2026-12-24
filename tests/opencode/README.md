# OpenCode reference turn

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) both pointed to `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac` on `dev` at capture. The commit has no fork delta. See the [MIT notice](./LICENSE).

The fixture imports the real `createStreamEventPublisher` from `packages/core/src/session/runner/publish-stream-event.ts` (Git blob `1aaa129363fc0fed8f3ab73b21b88660a7514d42`). Its caller in OpenCode is `packages/core/src/session/runner/step.ts` (blob `32bc0543d573ce6729173e5ff48c419c9e5aedfb`). See also `packages/core/test/session-runner-tool-events.test.ts` and `packages/core/test/session-step-duplicate-tool-id.test.ts`.

## What the trace proves

[The driver](./capture.mjs) supplies a synthetic model stream, an in-memory event sink and explicit fixture decisions. It splits tool arguments, reads a known file, exclusively creates a second file and tests its bytes in a fresh Git repository. A second run denies the edit. The test operation is an equality assertion. No arbitrary commands run as tools.

[The trace](./trace.jsonl) preserves publisher event types and payloads in order. The driver adds `host.decision` inputs and `provider.finish` records from the publisher. IDs, usage, model text and start time are deterministic inputs. Every scenario runs twice with deep equality and no postprocessing. Separate probes verify rejection of duplicate tool calls and a single failed event on repeated interruption.

[The ACP test](../acp.py) checks ordered calls, arguments, decision correlation, terminal tool feedback, final text, aggregate usage and the mapping of provider `stop` to ACP `end_turn`. ACP has no matching event for every internal fragment. The fixture omits the upstream session database, agent loop, retry scheduler, context recovery, provider network and actual OpenCode tools. This is event-publisher evidence only.

## Reproduce or update

Use a disposable copy of that exact fork snapshot with its locked dependencies already present (Bun 1.4.4). From Heme's root, set `REF` to its absolute path. Only the capture step needs OpenCode or Bun. Ordinary Heme tests read the checked-in trace.

```sh
test "$(git hash-object "$REF/packages/core/src/session/runner/publish-stream-event.ts")" = 1aaa129363fc0fed8f3ab73b21b88660a7514d42
cmp "$REF/LICENSE" tests/opencode/LICENSE
scratch=$(mktemp -d)
cp tests/opencode/capture.mjs "$REF/packages/core/heme-capture.mjs"
HOME="$scratch" bun --no-install "$REF/packages/core/heme-capture.mjs" > "$scratch/trace.jsonl"
cmp tests/opencode/trace.jsonl "$scratch/trace.jsonl"
```

For an update, record both remote SHAs and any fork differences. Review the publisher, step, stream types and license before repeating the capture. Inspect the raw trace diff, explain each changed event and rerun the native comparisons. Record elapsed time and open risks with the new pin. Do not replace the reference to silence a mismatch.
