// Run with Bun from the pinned OpenCode checkout. See usage.md.
import { resolve } from "node:path"
import { strictEqual } from "node:assert"
import { execFileSync } from "node:child_process"

const pin = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"
strictEqual(execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim(), pin)
const { Usage } = await import(resolve("packages/ai/src/effect.ts"))
const { SessionUsage } = await import(resolve("packages/core/src/session/usage.ts"))
const binary = process.argv[2]
const base = { input: 1, output: 2, cache: { read: 0.25, write: 4 } }
const tier = (size: number, input: number) => ({ ...base, input, tier: { type: "context", size } })
const mixed = {
  nonCachedInputTokens: 2,
  outputTokens: 5,
  reasoningTokens: 3,
  cacheReadInputTokens: 3,
  cacheWriteInputTokens: 3,
}
const rates = [tier(8, 5), base, tier(4, 3), tier(8, 9)]
const catalog = [
  { input: 3, output: 15, cache: { read: 0.3, write: 3.75 } },
  { ...tier(200000, 6), output: 22.5, cache: { read: 0.6, write: 7.5 } },
]
const long = { nonCachedInputTokens: 40000, cacheReadInputTokens: 200000, outputTokens: 1000 }
const amounts = [0.1, 0.2, -0.0000123, 1e20, 1e21, 1e-8, 5e-324, 1.25e-6, 1.2345678901234567e19]
const cases = [
  [long, catalog],
  [{ ...long, contextTokens: 120000 }, catalog],
  [{ nonCachedInputTokens: 10000, cacheReadInputTokens: 50000, outputTokens: 1000, contextTokens: 250000 }, catalog],
  [null, []],
  [{ inputTokens: 99, totalTokens: 101 }, [base]],
  [mixed, rates],
  [{ ...mixed, contextTokens: 9 }, rates],
  [{ ...mixed, contextTokens: 4 }, rates],
  [{ ...mixed, contextTokens: -1 }, rates],
  [{ cacheReadInputTokens: 1, cacheWriteInputTokens: 1, contextTokens: 1 }, [base]],
  [{ outputTokens: 1, reasoningTokens: 4, nonCachedInputTokens: -2 }, [base]],
  [{ outputTokens: 5, reasoningTokens: -2 }, [base]],
  [{ nonCachedInputTokens: 1 }, [base, tier(0, 0.25)]],
  [{ nonCachedInputTokens: 1 }, [base, { ...base, input: 3 }]],
  [{ nonCachedInputTokens: 2 }, [tier(2, 1)]],
  [{ ...mixed, cost: { source: "provider", usd: 0 } }, rates],
  [{ ...mixed, cost: { source: "estimate", usd: 99 } }, rates],
  ...amounts.map(usd => [{ cost: { source: "provider", usd } }, []]),
]
// Exercise rounding around the two tier boundaries for every small cache split.
for (let read = 0; read <= 8; read++) {
  for (let contextTokens = 0; contextTokens <= 9; contextTokens++) {
    cases.push([{ cacheReadInputTokens: read, cacheWriteInputTokens: 8 - read, contextTokens }, rates])
  }
}

// Vary decimal exponents and fractional prices independently of the tier cases.
for (let i = 1; i <= 500; i++) {
  const usd = Math.sin(i) * 10 ** ((i % 310) - 160)
  cases.push([{ cost: { source: "provider", usd } }, []])
  cases.push([
    { ...mixed, contextTokens: i * 0.35, nonCachedInputTokens: Math.sqrt(i) },
    [{ ...base, input: Math.sin(i), output: Math.cos(i) }],
  ])
}

function compare(op: string, args: unknown[], result: unknown) {
  const inputs = args.map(value => JSON.stringify(value))
  const expected = JSON.stringify(result)
  const actual = execFileSync(binary, [op, ...inputs])
  strictEqual(actual.equals(Buffer.from(expected)), true,
    `${op} ${inputs.join(" ")} expected ${expected} got ${actual}`)
}
const records = cases.map(([usage, costs]) => {
  const result = SessionUsage.record(usage === null ? undefined : new Usage(usage), costs)
  compare("record", [usage, costs], result)
  return result
})
for (let i = 1; i < records.length; i++) {
  const pair = [records[i - 1], records[i]]
  compare("add", pair, SessionUsage.add(...pair))
}
console.log(`Matched ${records.length} records and ${records.length - 1} sums`)
