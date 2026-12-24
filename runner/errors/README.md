# Provider errors

Call `runner.errors.classify(error: str) -> Classification fails { std.json.Bad, runner.errors.Unsupported }` with one JSON.stringify serialization of an OpenCode AIError. The input contract is a validated, unique-key AI.Error with its typed reason. The classifier reads reason, ignoring the duplicated cause and partial response just as the reference does. Pass the returned compact `error: str` directly as session JSON and `retryable: bool` as the AIError retry proposal. An unsupported tag raises `Unsupported { reason: str }`. This is not an input schema validator.

The classifier preserves the status, response body (including an empty string) and retryAfterMs in reference order when present. HTTP retry hints use the exact lowercase key and string value for statuses at least 400. A certificate hint may coexist with a true retry proposal. The separate retry policy vetoes that retry. The caller owns recovery, policy state, stream interruptions and publication.

## Reference and checks

The [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac) share the revision below. See the [MIT notice](../LICENSE.opencode). Sources are `packages/ai/src/schema/errors.ts`, `packages/core/src/session/to-session-error.ts`, `packages/core/src/model-retry.ts` and `packages/schema/src/go-refusal.ts`.

Run from Heme's root with Blood 0.0.22, Clang 16+, Bun 1.4.4 and a disposable home. Dependency installation is separate from the offline comparison.

```sh
set -eu
lab=$(mktemp -d)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git init -q "$lab/fork"
git -C "$lab/fork" fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
git -C "$lab/fork" checkout --detach FETCH_HEAD
(cd "$lab/fork" && bun install --frozen-lockfile --ignore-scripts --filter @opencode/core)
cd runner
blood check
blood test --engine vm
bash errors/verify.sh "$lab/fork"
```

The oracle creates actual fork AIError instances for all 18 reason tags. It passes the unmodified serialized bytes as one argument to an isolated Blood driver. Both sides emit session JSON, LF, the lowercase retry boolean and LF. The two newlines only frame the return values for comparison. No parsing, sorting or normalization of output occurs. The fork is a test artifact only. No credentials, provider calls or live runner are required.

## Qualification limits and rollback

Qualification covers the deterministic cases in `oracle.mjs`. General WHATWG URL parsing, international or percent-encoded hostnames, unusual numeric address forms, malformed inputs, arbitrary Unicode edge cases and non-AI causes remain unqualified. Use ordinary HTTP(S) or WS(S) endpoints. Unsupported host forms can raise Unsupported. The adapter uses synthetic inputs small enough for a single process argument. Avoid sensitive inputs since response bodies are retained verbatim.

Runner integration still needs end-to-end failure traces, including policy and recovery. Provider transport, authentication and TLS require their own qualification. Omit this module before integration or revert its caller first. Existing Rust fallback behavior and release paths are unchanged.
