"""Compare publications, requests and exits after restarting Blood at each prompt."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
PIN = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"


def capture(source, work):
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).decode().strip() != PIN:
        raise ValueError("wrong OpenCode revision")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=source):
        raise ValueError("dirty OpenCode checkout")
    core = source / "packages/core"
    shutil.copy(HERE.parents[1] / "compatibility/opencode/fixture.py", work)
    shutil.copy(HERE / "turn.ts", work)
    subprocess.run([sys.executable, work / "fixture.py", work], cwd=core, check=True)
    repo = work / "repo"
    subprocess.run(["git", "init", "-q", repo], check=True)
    env = dict(PATH=os.environ["PATH"], HOME=str(work), TMPDIR=str(work), OUT=str(work), REPO=str(repo))
    subprocess.run(["bun", "test", "--timeout", "30000", work / "packages/core/test/turn.test.ts"],
                   cwd=core, env=env, check=True)
    return json.loads((work / "rows").read_bytes())


def check(capture, work):
    rows = capture["rows"]
    package = work / "runner"
    shutil.copytree(HERE.parent, package, ignore=shutil.ignore_patterns(".blood"))
    shutil.copy(HERE / "driver.blood.in", package / "session/driver.blood")
    binary = work / "resume"
    subprocess.run(["blood", "build", "runner.session.main", "-o", binary], cwd=package, check=True)
    probe = json.loads((work / "context").read_bytes())

    context = probe["context"]

    def run(data):
        return subprocess.run([binary], input=json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                              capture_output=True, timeout=10)

    def count(trace):
        return sum(line.startswith(b'{"publish":') for line in trace.splitlines())

    differences = []
    for i, row in enumerate(rows):
        tape = dict(sessionID="ses_runner_test", assistantMessageID=f"msg_history_{2*i+2}",
                    agent="build", clock=0, model=dict(id="fake-model", providerID="fake"),
                    cost=[], events=row["events"])
        data = dict(context=context, tape=tape, delta=probe["delta"] if i == 0 else {},
                    text=row["text"], id=f"msg_history_{2*i+1}",
                    snapshot=dict(sessionID="ses_runner_test", messages=row["history"]))
        result = run(data)
        result.check_returncode()
        expected = row["trace"].encode()
        assert count(expected) == (11 if i == 0 else 10)
        print(f"turn {i+1}: {count(result.stdout)} publications, fork {count(expected)}")
        if result.stdout != expected:
            offset = next((j for j, (a, b) in enumerate(zip(result.stdout, expected)) if a != b),
                          min(len(result.stdout), len(expected)))
            differences.append(f"turn {i+1} byte {offset}")
    if differences:
        raise AssertionError("trace mismatch at " + ", ".join(differences))
    data["requestOnly"] = True
    history = capture["history"]
    data["snapshot"]["messages"] = history
    for variant in capture["variants"]:
        model = dict(context["model"], id=variant["id"], provider=variant["providerID"])
        changed = run(dict(data, context=dict(context, model=model), credentialID=variant.get("credentialID", "")))
        changed.check_returncode()
        assert json.loads(changed.stdout)["messages"][:-1] == variant["messages"]
    for bad in (dict(sessionID="other", messages=history),
                dict(sessionID="ses_runner_test", messages=history[1:]),
                dict(sessionID="ses_runner_test", messages=[dict(history[0], content=[{"type": "tool"}]), history[1]])):
        result = run(dict(data, snapshot=bad))
        assert result.returncode != 0 and not result.stdout and b"synthetic" not in result.stderr
    print("3 full traces, 5 metadata checks, 3 rejected snapshots")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("usage: python3 -B compare.py OPENCODE")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        check(capture(Path(sys.argv[1]).resolve(), work), work)
