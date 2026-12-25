"""Compare provider requests after restarting Blood at each prompt."""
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
    context = json.loads((work / "context").read_bytes())

    def run(data):
        return subprocess.run([binary], input=json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(),
                              capture_output=True, timeout=10)

    for i, row in enumerate(rows):
        data = dict(context=context, text=row["text"], id=f"msg_history_{2*i+1}",
                    snapshot=dict(sessionID="ses_runner_test", messages=row["history"]))
        result = run(data)
        result.check_returncode()
        if result.stdout != row["request"].encode():
            raise AssertionError(f"turn {i+1} request differs")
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
    print("3 requests, 5 metadata checks, 3 rejected snapshots")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("usage: python3 -B compare.py OPENCODE")
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        check(capture(Path(sys.argv[1]).resolve(), work), work)
