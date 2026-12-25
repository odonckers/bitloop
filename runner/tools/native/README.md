# Native tool callbacks

Use one serial call per private, trusted, canonical POSIX root with stable ancestors.
The host supplies a fresh [ToolPolicy](../../permission/README.md) and the
[prepared snapshot](../README.md). Only the call input comes from the model.
Keep the advertised definitions, IDs, directory, policy and reply channel under
host control. Run the last-step and provider-executed checks before dispatch.

- For read and edit, call `runner.tools.native.execute(policy, snapshot)`
  with `runner.tools.Local` or an equivalent confined Files implementation.
  The existing file profile applies, including its basename, ASCII LF,
  single-link, size, edit and atomic replacement limits. Do not use it in a
  shared or concurrently mutable tree or where file modes must be preserved.
- For shell, call `runner.tools.shell(policy, snapshot)` with
  `runner.tools.native.LocalCommand`. The supported foreground inputs have
  only `command`, with `pwd`, `true`, `false` or `echo ` followed by ASCII
  letters, digits and spaces, no trailing space, at most 512 bytes total.
  The adapter checks this subset before permission and again before spawning
  /bin/sh with the host cwd and an empty environment. These commands cannot
  reference the session environment. There is no general shell sandbox.
  Use an empty saved projection for shell. Reject unsupported profiles.

Implement `runner.tools.native.Host` for both paths.

1. Return a fresh `per_…` from `request_id()`. The adapter uses the
   permission service to apply configured rules before any prompt.
2. In `publish(event)`, forward each compact `{"publish":[definition,data]}`
   to the shared sink once. Preserve source IDs, save patterns and edit
   previews. The host must fail the callback if delivery fails.
3. In `wait(id)`, suspend for the matching trusted decision. Supply
   `Some` with compact `{"requestID":"per_1","reply":"once"}` or
   `reject` with optional trailing `message`. Return None on location close.
   Leave always disabled. This adapter has no persistence acknowledgement.
   The host owns durable authority and must retire this location after close.

Both entry points return raw compact Effect Exit bytes. The Success value
contains output, content and metadata. Fail carries Tool.Error. Decline and
cancellation remain Die. Propagate runner.tools.Unsupported, std.json.Bad and
std.sys.IoError without granting, replaying a mutation or synthesizing a tool
result. The adapter owns the permission exchange. Calling runner.hold as well
would create a second request.

## Reproduction

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
share the linked revision. The [MIT notice](../../LICENSE.opencode) applies.
Complete the [OpenCode setup](../../differential/README.md#prepare-opencode). In the same shell, from the Heme root, run this check only on a disposable host. Approved synthetic shell cases launch real processes.

```sh
bash runner/tools/native/verify.sh "$fork"
```

The file oracle uses the [original plugins and SessionStep](../README.md).
The fixture adds a native host pass from identical file bytes and supplies
the original decisions. It checks each publication and Exit before decoding
them for SessionStep. The recorded filePath becomes path on both inputs.
The clock, provider stream, IDs and decision delivery are fixture inputs.

The shell oracle uses packages/core/src/shell/{permissions,parse,result}.ts,
permission.ts, tool/plugin/shell.ts and tool/runtime.ts. Bun exposes private
finished, toolResult and StructuredOutput in memory. Each side runs a real
process for approved commands. The fixture supplies a 37 ms duration to both
result paths and checks combined publication and Exit bytes. The native
driver records process completion separately on stderr. Production uses
elapsed_ms. This comparison covers individual foreground functions and
permission delivery. It does not execute the upstream job manager.

## Unqualified

General shell parsing, path access, environment expansion, background jobs,
interruption after launch, signals, timeouts, truncation, persistence,
managed policy, concurrency, full schema errors, live botd and Mac execution
remain unqualified. Other plugin families in packages/core/src/tool/plugin
include write, patch, glob, grep, cd, cancel, question, skill, subagent,
todowrite, classify, websearch, image and video generation, artifact,
automation, machine, MCP events and resources, cross-session operations,
session search and interruption, Code Mode agents and OpenCode worktree,
model and session tools. Do not advertise those through this adapter.
