"""Capture real Session.prompt/resume and separate static host observations."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
source, work = (Path(arg).resolve() for arg in sys.argv[1:])
sys.path.insert(0, str(work / "runner/outer"))
from session_compare import instrument

pin = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"
reference = work / "compatibility/opencode"
assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip() == pin
assert not subprocess.check_output(["git", "status", "--porcelain"], cwd=source)
assert subprocess.check_output(["bun", "--version"]).strip() == b"1.4.4"
assert (source / "LICENSE").read_bytes() == (reference / "LICENSE.opencode").read_bytes()
core = source / "packages/core"
(work / "node_modules").symlink_to(core / "node_modules", target_is_directory=True)
names = ["read", "edit", "test", "stop"]


def capture(label, count, probe):
    root = work / (label + ("-probe" if probe else ""))
    target = root / "packages/core"
    target.mkdir(parents=True)
    repo = root / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", repo], check=True)
    (repo / "value.js").write_text("export default 1\n")
    (repo / "test.js").write_text('import value from "./value.js"\nif (value !== 2) throw Error("wrong value")\nconsole.log("ok")\n')
    for name in names[:count]:
        shutil.copytree(reference / name, root / name)
    if count < len(names):
        path = root / names[count - 1] / "input.json"
        tape = json.loads(path.read_bytes())
        tape["decision"]["reply"] = "reject"
        del tape["toolResult"]
        path.write_text(json.dumps(tape))
    for name in ("permissions.mjs", "fixture.py"):
        shutil.copy(reference / name, target)
    turn = (reference / "turn.ts").read_text()
    selection = 'const names = FLOW === "approved" ? ["read", "edit", "test", "stop"] : ["denied"]'
    assert turn.count(selection) == 1
    path = target / "turn.ts"
    path.write_text(turn.replace(selection, "const names = " + json.dumps(names[:count])))
    if probe:
        instrument(path)
    subprocess.run([sys.executable, target / "fixture.py", root], cwd=core, check=True)
    env = dict(PATH=os.environ["PATH"], HOME=str(root), TMPDIR=str(root), OUT=str(root),
               REPO=str(repo), FLOW=label)
    subprocess.run(["bun", "test", "--timeout", "30000", target / "test/turn.test.ts"],
                   env=env, cwd=core, check=True, timeout=45)
    trace = root / (label + ".jsonl")
    if probe:
        return json.loads(trace.read_bytes())
    if label == "approved":
        assert trace.read_bytes() == (reference / "approved.jsonl").read_bytes()
    trace.rename(root / "trace.jsonl")
    with (root / "acp.jsonl").open("wb") as out:
        subprocess.run(["bun", "run", "-"], cwd=source / "packages/cli", check=True,
                       input=(here / "oracle.mjs").read_bytes(), stdout=out, timeout=30,
                       env=dict(env, PROJECT="/lab", TRACE=str(root / "trace.jsonl")))


def raw(value):
    return json.dumps(value, ensure_ascii=False).replace("$", "$$")


def compact(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


capture("approved", 4, False)
observations = []
for i, tool in enumerate(names[:3], 1):
    capture(tool, i, False)
    observations.append(capture(tool, i, True))

context = observations[0]["context"]
delta = observations[0]["delta"]
assert all(o["context"] == context and o["delta"] == delta for o in observations)
prompt = json.loads((reference / "read/input.json").read_bytes())["messages"][0]["content"][0]["text"]
with (work / "acp/fixture.blood").open("w") as out:
    print("namespace runner.acp", file=out)
    for name, value in [
        ("fixture_prompt", prompt), ("context_json", compact(context)), ("delta_json", compact(delta)),
        ("ids_json", (work / "ids.json").read_text()), ("lab", str(work)), ("bun", shutil.which("bun")),
    ]:
        print("fn " + name + "() -> str { " + raw(value) + " }", file=out)
    for key in ("owner", "interruptor"):
        print("fn " + key + "(n: u64) -> u64 {", file=out)
        print("  let ids: Vec<u64> = " + str([o[key] for o in observations]), file=out)
        print("  ids[n]\n}", file=out)
