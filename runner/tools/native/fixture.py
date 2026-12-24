"""Bind the native host to the existing fork fixture in a disposable script."""
from pathlib import Path

here = Path(__file__).resolve().parent
source = (here.parent / "oracle.mjs").read_text()
trace = "      traces.push({ index, name, queries, events, exit })\n"
assert source.count(trace) == 1
source = source.replace(trace, trace + (here / "compare.mjs").read_text())
# The native host owns permission replies. Only the fork pass needs a reply fiber.
reply = "      yield* Effect.forkScoped(\n        Deferred.await(asked)"
assert source.count(reply) == 1
source = source.replace(reply, "      if (!native) yield* Effect.forkScoped(\n        Deferred.await(asked)")
start = source.index("          const bytes = yield* verify(")
end = source.index("          const exit = JSON.parse(bytes)", start)
print(source[:start] + (here / "step.mjs").read_text() + source[end:])
