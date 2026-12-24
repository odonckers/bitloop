"""Extend the pinned PR #8 attempt fixture inside a disposable directory."""
from pathlib import Path
import shutil
import sys

here = Path(__file__).resolve().parent
oracle, core, target = map(Path, sys.argv[1:])
setup = (core / "test/session-search.test.ts").read_text()
prefix = setup[:setup.index('describe("SessionSearch"')]
(target / "test/search.test.ts").write_text(prefix + (here / "search.ts").read_text())
shutil.copyfile(oracle / "permissions.mjs", target / "permissions.mjs")

# Keep the step, event capture and deferred execution from attempt.mjs.
# Replace file operations and their permission exchange with the search result.
source = (oracle / "attempt.mjs").read_text()
start = source.index("const repo =")
end = source.index("const sessionID =", start)
source = source[:start] + """const { name: tool, input } = JSON.parse(readFileSync(OUT + "/call"))
const text = "Searching"
""" + source[end:]
start = source.index("const decision =")
end = source.index("const model =", start)
source = source[:start] + "const decision = undefined\n" + source[end:]
start = source.index("function execute(call)")
end = source.index("let toolResult", start)
source = source[:start] + source[end:]
start = source.index("            const answer =")
end = source.index("            return toolResult", start)
source = source[:start] + """            assert.equal(call.name, tool)
            assert.deepEqual(call.input, input)
            toolResult = { content: [{ type: "text", text: readFileSync(OUT + "/result", "utf8") }] }
""" + source[end:]
(target / "attempt.mjs").write_text(source)
