"""Drive a native Blood session one request at a time and compare untouched oracle bytes."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from compare import FORK, HERE, TURNS, output



def instrument(test):
    # Separate prompt. Observe static settings only, never history, result or exit.
    original = test.read_text()
    code = original.replace('const input = tapes[0].messages[0].content[0].text',
                            'const input = "Independent context and interrupt probe"')
    code = code.replace('const emit = (row) => rows.push(JSON.stringify(row))', """
const obs = {}
const emit = (row) => {
  if (row.request && !obs.context) {
    const {model,system,tools,maxTokens,http,affinity} = row.request
    obs.context = {model,system,tools,maxTokens,http,affinity}
  }
  if (row.publish?.[0].type === "session.instructions.updated") obs.delta = row.publish[1].delta
  if (row.publish?.[0].type === "session.step.failed") {
    const owner = Fiber.getCurrent()
    obs.owner = owner.id
    const interrupt = owner.interruptUnsafe.bind(owner)
    owner.interruptUnsafe = (id, annotations) => {
      obs.interruptor = id
      return interrupt(id, annotations)
    }
  }
}
""").replace(r'rows.join("\n") + "\n"', 'JSON.stringify(obs)')
    assert "Independent context and interrupt probe" in code and "obs.interruptor" in code
    test.write_text(code)


def probe(oracle, source, target):
    instrument(oracle / "turn.ts")
    subprocess.run(["bash", oracle / "capture.sh", source, target], check=True)


def extra_case(oracle, source, work, flow, names):
    """Run a fresh upstream scenario and an independent input probe."""
    mixed = work / flow
    mixed.mkdir()
    for name in names:
        shutil.copytree(oracle / name, mixed / name)
    if flow == "reasoning":
        path = mixed / "stop/input.json"
        tape = json.loads(path.read_bytes())
        tape["events"][:0] = [
            {"type": "reasoning-start", "id": "r"},
            {"type": "reasoning-delta", "id": "r", "text": "Synthetic test."},
            {"type": "reasoning-end", "id": "r"},
        ]
        path.write_text(json.dumps(tape))
    for name in ("permissions.mjs", "fixture.py"):
        shutil.copy(oracle / name, mixed)
    turn = (oracle / "turn.ts").read_text()
    original = 'const names = FLOW === "approved" ? ["read", "edit", "test", "stop"] : ["denied"]'
    assert original in turn
    turn = turn.replace(original, "const names = " + json.dumps(names))
    (mixed / "turn.ts").write_text(turn)
    for label in ("expected", "observed"):
        root = mixed / label
        core = root / "packages/core"
        core.mkdir(parents=True)
        repo = root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", repo], check=True)
        (repo / "value.js").write_text("export default 1\n")
        for name in names:
            shutil.copytree(mixed / name, root / name)
        shutil.copy(mixed / "permissions.mjs", core)
        if label == "observed":
            instrument(mixed / "turn.ts")
        subprocess.run([sys.executable, mixed / "fixture.py", root], cwd=source / "packages/core", check=True)
        env = dict(PATH=os.environ["PATH"], HOME=str(root), TMPDIR=str(root), OUT=str(root),
                   REPO=str(repo), FLOW=flow)
        subprocess.run(["bun", "test", "--timeout", "30000", core / "test/turn.test.ts"],
                       env=env, cwd=source / "packages/core", check=True)
        assert (repo / "value.js").read_text() == "export default 1\n"
    return mixed / "expected", mixed / "observed"


def send(proc, data):
    proc.stdin.write(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode() + b"\n")
    proc.stdin.flush()


def drive(binary, oracle, observations, flow, names):
    settings = json.loads((observations / f"{flow}.jsonl").read_bytes())
    tapes = [json.loads((oracle / name / "input.json").read_bytes()) for name in names]
    text = tapes[0]["messages"][0]["content"][0]["text"]
    actual = bytearray()
    with subprocess.Popen([binary], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            send(proc, dict(text=text, context=settings["context"], delta=settings["delta"]))
            count = 0
            for line in proc.stdout:
                actual.extend(line)
                row = json.loads(line)
                if "request" not in row:
                    continue
                if count >= len(tapes):
                    raise ValueError(f"{flow} requested another response after its last tape")
                tape = tapes[count]
                tape.update(sessionID="ses_runner_test", assistantMessageID=f"msg_turn_{count+2}",
                            model={"id": "fake-model", "providerID": "fake"}, clock=0)
                if "toolResult" in tape:
                    tape["toolResult"]["metadata"] = {"truncated": False}
                data = {"tape": tape}
                if tape.get("decision", {}).get("reply") == "reject":
                    tape["fiberId"] = settings["owner"]
                    data["interruptor"] = settings["interruptor"]
                send(proc, data)
                count += 1
            if proc.wait(timeout=10) or count != len(tapes):
                raise ValueError(f"{flow} failed after {count} requests")
        finally:
            if proc.poll() is None:
                proc.kill()
    expected = (oracle / f"{flow}.jsonl").read_bytes()
    if flow == "reasoning":
        # packages/schema/src/session-event.ts:446–482 at the pinned OpenCode revision.
        definitions = [row["publish"][0] for row in map(json.loads, actual.splitlines()) if "publish" in row]
        assert [(d["type"], d["durability"]) for d in definitions if d["type"].startswith("session.reasoning.")] == [
            ("session.reasoning.started", "durable"),
            ("session.reasoning.delta", "ephemeral"),
            ("session.reasoning.ended", "durable"),
        ]
    if actual != expected:
        pos = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b), min(len(actual), len(expected)))
        raise ValueError(f"{flow} byte {pos}: {actual[pos:pos+100]!r} != {expected[pos:pos+100]!r}")
    print(f"{flow} {names} matched {count} requests, {len(actual.splitlines())} lines, {len(actual)} bytes")


def export(work, commit, path):
    archive = subprocess.check_output(["git", "archive", commit, path], cwd=HERE.parent.parent)
    subprocess.run(["tar", "-xf", "-"], cwd=work, input=archive, check=True)


if __name__ == "__main__":
    source = Path(sys.argv[1]).resolve()
    assert output(source, "git", "rev-parse", "HEAD") == FORK
    assert not output(source, "git", "status", "--porcelain")
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        work = Path(tmp)
        os.environ.update(HOME=tmp, TMPDIR=tmp)
        if len(sys.argv) == 3:
            ref = Path(sys.argv[2]).resolve()
            assert output(ref, "git", "rev-parse", "HEAD") == TURNS
            assert not output(ref, "git", "status", "--porcelain")
            shutil.copytree(ref / "compatibility/opencode", work / "compatibility/opencode")
        else:
            export(work, TURNS, "compatibility/opencode")
        oracle = work / "compatibility/opencode"
        assert (source / "LICENSE").read_bytes() == (oracle / "LICENSE.opencode").read_bytes()
        cases = [("rejected", ["read", "denied"]), ("reasoning", ["stop"])]
        extra = [(extra_case(oracle, source, work, flow, names), flow, names) for flow, names in cases]
        probe(oracle, source, work / "observations")
        package = work / "runner"
        for file in HERE.parent.rglob("*.blood"):
            if ".blood" in file.parts or package in file.parents or not file.is_file():
                continue
            dest = package / file.relative_to(HERE.parent)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(file, dest)
        shutil.copy(HERE / "session_main.blood.txt", package / "outer/session_main.blood")
        binary = work / "session"
        subprocess.run(["blood", "build", "runner.outer.main", "-o", binary], check=True, cwd=package)
        drive(binary, oracle, work / "observations", "approved", ["read", "edit", "test", "stop"])
        drive(binary, oracle, work / "observations", "rejected", ["denied"])
        for (expected, observed), flow, names in extra:
            drive(binary, expected, observed, flow, names)
