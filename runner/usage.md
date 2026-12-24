# Session usage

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

Run from the Heme root in Bash on Linux x86-64 with npm, Git, Clang 19 and Blood 0.0.22 on PATH.
The compiler archive `blood-0.0.22-linux-x86_64.tar.gz` from anomalyco/blood v0.0.22 has SHA-256
`f2189452575967f00d754e8a9c67dc6a915f9d8e8110b65514dcf52547e20b7b`
per botd `1065fdfe7819180f5057f168448a0711cd7507e4`, .github/workflows/botd-ci.yml.

```bash
set -eu
R="$PWD/runner"
lab=$(mktemp -d)
cd "$lab"
blood --version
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
git init -q source
git -C source fetch --depth=2 https://github.com/odonckers/opencode 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
git -C source checkout -q FETCH_HEAD
mkdir home
export HOME="$lab/home"
npm install --ignore-scripts --save-exact @oven/bun-linux-x64@1.4.4 effect@4.1.0
mkdir -p node_modules/@opencode
ln -s ../../source/packages/{ai,core,schema} node_modules/@opencode/
export PATH="$lab/node_modules/@oven/bun-linux-x64/bin:$PATH"
cd source
bun --no-install test ./packages/core/test/session-usage.test.ts
bun --no-install "$R/oracles/usage/compare.ts" ../usage
```

Six Blood tests passed on each engine. Three fork tests passed. The native executable matched 1,116 records and 1,115 sums, including context resizing, cache ties, tier precedence, signed fractional prices and exponent boundaries.

## Qualification and rollback

- The JSON adapter assumes the shapes above. Malformed input, duplicate keys, nonfinite values, overflow and Money schema exceptions remain unqualified. Cursor defaults can hide invalid fields. Validate before calling.
- This comparison covers the session usage module. Full turn event sequencing, provider adapters and runner integration require separate qualification. No provider calls or Rust bridge are involved here.
- Integrate the module and tests into the runner package. Revert the cherry-pick and any caller wiring to roll back. The existing Rust fallback is unchanged.

## OpenCode license

MIT License

Copyright (c) 2025 opencode

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
