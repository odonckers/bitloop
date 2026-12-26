# Session usage

Use `record` to price a response and `add` to combine priced results. [Check the totals](#reproduce) against OpenCode with synthetic inputs.

The Blood module `runner.usage` ports [SessionUsage](https://github.com/odonckers/opencode/blob/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac/packages/core/src/session/usage.ts).
Both the fork and [upstream](https://github.com/anomalyco/opencode/commit/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
use commit `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`.

## Contract

Both functions take compact JSON strings and return compact JSON without a trailing newline.
The caller supplies validated, unique-key objects with finite binary64 numbers and finite arithmetic results.

- `pub fn record(usage: str, costs: str) -> str` accepts an OpenCode Usage object or JSON `null` for undefined, plus the Model cost array. It returns Recorded in `tokens,cost` order.
- `pub fn add(a: str, b: str) -> str` accepts two Recorded objects and returns their fieldwise sum in `cost,tokens` order. It does no repricing.

For example, `record("null", "[]")` returns
`{"tokens":{"input":0,"output":0,"reasoning":0,"cache":{"read":0,"write":0}},"cost":0}`.

| Source under packages/ | Mapping |
| --- | --- |
| ai/src/schema/events.ts | Usage.visibleOutputTokens subtracts reasoningTokens from outputTokens before clamping. Fresh input uses nonCachedInputTokens. Cache uses cacheReadInputTokens and cacheWriteInputTokens. Missing counts default to zero. |
| schema/src/model.ts and schema/src/money.ts | Rates have input, output and cache.read/write in USD per million tokens. The optional tier is `{"type":"context","size":200000}` with an integer threshold. A provider cost such as `{"source":"provider","usd":0}` in Usage.cost wins, including zero. Estimates use catalog pricing. |
| core/src/session/usage.ts | Internal tokens and calculate_cost mirror tokens and calculateCost. The largest strictly exceeded threshold wins, with first match on ties, then first untiered fallback or zero. contextTokens overrides the billed prompt size for tier selection and resizes stored counts. Pricing uses original billed counts including reasoning. |
| schema/src/token-usage.ts | Tokens have input, output, reasoning and cache.read/write. Recorded.cost is USD. |

Blood's JSON encoder supplies the digits. The serializer removes integral `.0` and applies JavaScript exponent spelling and decimal boundaries. The oracle compares untouched stdout bytes with Bun's JSON.stringify. The test-only main takes an operation and two JSON arguments. Its text suffix keeps it out of the runner build.

## Reproduce

Complete the [OpenCode setup](differential/README.md#prepare-opencode). In the same shell from the Heme root run

```sh
(
set -eu
R="$root/runner"
work=$(mktemp -d)
cd "$work"
blood new runner --lib
cp "$R/usage.blood" "$R/usage_test.blood" runner/
cp "$R/oracles/usage/main.blood.txt" runner/lib.blood
(
  cd runner
  blood check
  blood test --engine vm
  blood test --engine native
  blood lint
  blood build runner.main -o ../usage
)
cd "$fork"
bun --no-install test ./packages/core/test/session-usage.test.ts
bun --no-install "$R/oracles/usage/compare.ts" "$work/usage"
)
```

Expect the native executable to match 1,116 records and 1,115 sums, including context resizing, cache ties, tier precedence, signed fractional prices and exponent boundaries.

## Qualification and rollback

- The JSON adapter assumes the shapes above. Malformed input, duplicate keys, nonfinite values, overflow and Money schema exceptions remain unqualified. Cursor defaults can hide invalid fields. Validate before calling.
- This comparison covers the session usage module. Full turn event sequencing, provider adapters and runner integration require separate qualification. If the totals differ, check tier selection and numeric serialization before updating a fixture.

See the shared [OpenCode MIT notice](LICENSE.opencode).
