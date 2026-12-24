"""Assemble a test in scratch space using the pinned upstream fixture setup."""

import sys
from pathlib import Path

core = Path.cwd()
target = Path(sys.argv[1]) / "packages/core/test"
target.mkdir(parents=True)
for path in ("lib", "fixture", "plugin", "../node_modules", "../package.json", "../src", "../../ai"):
    (target / path).symlink_to((core / "test" / path).resolve())

source = (core / "test/session-runner.test.ts").read_text()
prefix = source[:source.index("// Nominal retry gaps")]

# The fixture normally removes Code Mode instructions and the execute tool.
start = prefix.index("        const transformed =")
end = prefix.index("      },", prefix.index("return transformed", start))
assert "replace(emptyCodeMode" in prefix[start:end]
prefix = prefix[:start] + """        emit({ request })
        requests.push(request)
        return request
""" + prefix[end:]
scenario = Path(__file__).with_name("turn.ts").read_text()
(target / "turn.test.ts").write_text(prefix + scenario)
