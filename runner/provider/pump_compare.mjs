// Linux test harness. The independent FIFO interrupts a poll while stdin stays open.
import assert from "node:assert/strict"
import { execFileSync } from "node:child_process"
import { closeSync, mkdtempSync, openSync, readFileSync, rmdirSync, unlinkSync, writeSync } from "node:fs"
import { AIError, StreamEvent } from "@opencode/ai/effect"
import { TestLLM } from "@opencode/ai/testing"
import { Clock, Deferred, Effect, Exit, Fiber, Stream } from "effect"
import { Bus } from "./src/bus"
import { SessionStep } from "./src/session/runner/step"
import { Snapshot } from "./src/snapshot"
import { ToolOutput } from "./src/tool-output"

assert.equal(execFileSync("git", ["rev-parse", "HEAD"], { encoding: "utf8" }).trim(),
  "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac")
const [binary, reference] = process.argv.slice(2)
const row = readFileSync(reference + "/approved.jsonl", "utf8").split("\n")
  .filter(line => line.startsWith('{"request":')).at(-1)
const { request } = JSON.parse(row)
assert.equal(JSON.stringify({ request }), row)
const { events, fiberId: recorded, ...header } = JSON.parse(readFileSync(reference + "/stop/input.json"))
const partial = [StreamEvent.textStart({ id: "t" }), StreamEvent.textDelta({ id: "t", text: "a\nβ" })]
const limited = new AIError({ reason: new AIError.RateLimit({ message: "busy", retryAfterMs: 3000 }) })

for (const [name, source, terminal] of [
  ["recorded", events, "ok"],
  ["late", [...events, ...partial], "ok"],
  ["failed", partial, "failure"],
  ["failed after finish", events, "failure"],
  ["blocked", partial, "cancel"],
  ["blocked before snapshot", [], "cancel"],
  ["blocked after snapshot", [], "cancel"],
  ["blocked with pending delta", [...partial, StreamEvent.textDelta({ id: "t", text: "pending" })], "cancel"],
]) {
  const dir = mkdtempSync(process.env.TMPDIR + "/pump-")
  const path = dir + "/cancel"
  execFileSync("mkfifo", [path])
  const signal = openSync(path, "r+")
  unlinkSync(path)
  rmdirSync(dir)
  let ready = false
  let child
  let reader
  let rows = ""
  let delivered = Buffer.alloc(0)
  const bus = {
    publish: ({ type, durability, durable }, data) => Effect.sync(() => {
      rows += JSON.stringify({ publish: [{ type, durability, durable }, data] }) + "\n"
    }),
  }
  async function receive(untilPull) {
    const chunks = []
    while (true) {
      const { done, value } = await reader.read()
      if (done) {
        assert.ok(!untilPull, "unexpected EOF")
        return Buffer.concat(chunks)
      }
      chunks.push(value)
      const bytes = Buffer.concat(chunks)
      if (untilPull && bytes.subarray(-5).equals(Buffer.from("pull\n"))) return bytes.subarray(0, -5)
    }
  }
  const run = Effect.gen(function* () {
    const fiber = yield* Effect.fiberId
    const llm = yield* TestLLM.Test
    const step = yield* SessionStep.make
    const waiting = Deferred.makeUnsafe()
    child = Bun.spawn([binary, JSON.stringify({ request, options: {} }), "null", JSON.stringify(header), String(fiber)], {
      stdio: ["pipe", "pipe", "inherit", signal], env: {},
    })
    reader = child.stdout.getReader()
    const actual = yield* Effect.promise(() => receive(true))
    assert.ok(actual.equals(Buffer.from(JSON.stringify(request) + "\n{}\nnull\n")))
    const after = Effect.gen(function* () {
      assert.ok(delivered.equals(Buffer.from(rows)), name + " live prefix")
      if (terminal === "failure") return yield* Effect.fail(limited)
      if (terminal === "cancel") {
        yield* Deferred.succeed(waiting, undefined)
        yield* Effect.never
      }
    })
    yield* llm.serve(observed => {
      assert.equal(JSON.stringify(observed), JSON.stringify(request))
      return Stream.fromArray(source).pipe(
        Stream.rechunk(1),
        Stream.tap(event => Effect.promise(async () => {
          assert.ok(delivered.equals(Buffer.from(rows)), name + " live prefix")
          child.stdin.write(JSON.stringify(event) + "\n")
          await child.stdin.flush()
          delivered = Buffer.concat([delivered, await receive(true)])
        })),
        Stream.concat(Stream.fromEffectDrain(after)),
      )
    })
    const attempt = step.attempt({
      ...header, model: { ref: header.model, model: request.model, cost: header.cost },
      prepared: { request, options: {} },
      isLocationClosed: () => false,
      retry: () => Effect.succeed({ retry: false }),
      recoverOverflow: Effect.succeed(false),
      recoverSignature: Effect.succeed(false),
    })
    if (terminal !== "cancel") return yield* Effect.exit(attempt)
    const task = yield* Effect.forkChild(attempt, { startImmediately: true })
    yield* Deferred.await(waiting)
    yield* Effect.promise(async () => {
      while (!readFileSync("/proc/" + child.pid + "/wchan", "utf8").includes("poll")) {
        await Bun.sleep(1)
      }
    })
    if (name === "blocked after snapshot") {
      yield* Effect.yieldNow
      assert.ok(ready)
    }
    if (name === "blocked before snapshot") assert.ok(!ready)
    writeSync(signal, ready ? "1" : "0")
    yield* Fiber.interrupt(task)
    return yield* Fiber.await(task)
  })
  try {
    const clock = Object.create(Effect.runSync(Clock.Clock))
    clock.currentTimeMillis = Effect.succeed(header.clock)
    const exit = await Effect.runPromise(run.pipe(
      Effect.provide(TestLLM.layer()),
      Effect.provideService(Bus.Service, bus),
      Effect.provideService(Snapshot.Service, { capture: () => name === "blocked before snapshot" ? Effect.never : Effect.sync(() => { ready = true }) }),
      Effect.provideService(ToolOutput.Service, { truncate: x => Effect.succeed(x) }),
      Effect.provideService(Clock.Clock, clock),
    ))
    if (terminal === "cancel") assert.ok(Exit.hasInterrupts(exit))
    else if (terminal === "failure") {
      const error = exit.cause.reasons[0].error
      assert.equal(error._tag, "AI.Error")
      child.stdin.write(JSON.stringify(error) + "\n")
    }
    if (terminal !== "cancel") child.stdin.end()
    rows += JSON.stringify(Exit.isSuccess(exit) ? { outcome: exit.value } : { failure: exit.cause }) + "\n"
    const full = Buffer.concat([delivered, await receive(false)])
    assert.equal(await child.exited, 0)
    assert.equal(full.toString(), rows, name)
    assert.ok(full.equals(Buffer.from(rows)))
    if (name === "recorded") assert.ok(full.equals(readFileSync(reference + "/stop/trace.jsonl")))
    console.log(name, source.length, full.length)
  } finally {
    if (child && child.exitCode === null) child.kill()
    closeSync(signal)
  }
}
