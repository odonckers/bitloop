"""Execute the pinned Step with the same read call and two different replies."""

import os
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
source, reference, work = (Path(arg).resolve() for arg in sys.argv[1:])
pin = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"
assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip() == pin
assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=source)
assert subprocess.check_output(["bun", "--version"]).strip() == b"1.4.4"
assert (source / "LICENSE").read_bytes() == (reference / "LICENSE.opencode").read_bytes()
home = work / "oracle"
repo = home / "repo"
repo.mkdir(parents=True)
(repo / "value.js").write_text("export default 1\n")
core = home / "packages/core"
core.mkdir(parents=True)
for path in ("src", "node_modules", "package.json", "../ai"):
    (core / path).symlink_to((source / "packages/core" / path).resolve())
(core / "permissions.mjs").write_bytes((reference / "permissions.mjs").read_bytes())
env = {"HOME": str(home), "PATH": os.environ["PATH"]}
for reply in ("once", "reject"):
    out = work / reply
    out.mkdir()
    body = (reference / "attempt.mjs").read_text()
    marker = 'const id = "text_"'
    assert body.count(marker) == 1
    body = body.replace(marker, 'writeFileSync(OUT + "/request.json", JSON.stringify(request))\n' + marker)
    if reply == "reject":
        for key in ('reply: name === "denied"', 'stopReason, name === "denied"'):
            assert body.count(key) == 1
            body = body.replace(key, key.replace('"denied"', '"read"'))
    (core / "attempt.mjs").write_text(body)
    subprocess.run(["bun", "run", "attempt.mjs"], cwd=core, check=True, timeout=30,
                   env=dict(env, CASE="read", OUT=str(out)))
    if reply == "once":
        for name in ("trace.jsonl", "input.json"):
            assert (out / name).read_bytes() == (reference / "read" / name).read_bytes()
    with (out / "acp.jsonl").open("wb") as output:
        subprocess.run(["bun", "run", "-"], cwd=source / "packages/cli", check=True,
                       input=(here / "oracle.mjs").read_bytes(), stdout=output, timeout=30,
                       env=dict(env, PROJECT="/lab", REPLY=reply, TRACE=str(out / "trace.jsonl")))

request = (work / "once/request.json").read_text()
assert request == (work / "reject/request.json").read_text()
assert '"#' not in request
(work / "acp/request.blood").write_text(
    'namespace runner.acp\nfn recorded_request() -> str { r#"' + request + '"# }\n')
