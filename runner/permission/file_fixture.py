"""Instrument disposable PR #8 host inputs and the pinned tools oracle only."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
host, tools = (Path(path).read_text() for path in sys.argv[1:])


def replace(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"unexpected fixture at {old}")
    return source.replace(old, new)


host = replace(host, 'permissions: [{ action: "*", resource: "*", effect: "ask" }]',
               'permissions: configured')
host = replace(host, 'list: () => Effect.succeed([])', '''list: () => Effect.sync(() => savedRules),
        add: input => Effect.sync(() => { savedInput = JSON.stringify(input) })''')
tools = replace(tools, 'serial = index', 'serial = index; mode = reply; feedback = message')
tools = replace(tools, 'serial = name', 'serial = name; mode = decision.reply; feedback = undefined')
tools = replace(tools, 'const answer = yield* permission[op]',
                'const start = events.length\n      const answer = yield* permission[op]')
tools = replace(tools, r'child.stdin.write(json(answer) + "\n")',
                r'''child.stdin.write(comparePermission(op, input, opts, answer, start))
      child.stdin.write("\n")''')
tools = replace(tools, '  }).pipe(Effect.provide(layer))',
                '    yield* extraCases(base)\n  }).pipe(Effect.provide(layer))')
print(host, (here / "file_compare.mjs").read_text(), tools, sep="\n")
