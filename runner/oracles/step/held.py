"""Interrupt the pinned SessionStep while Permission.assert is suspended."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
pin = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"


def capture(root, source, ref):
    core = source / "packages/core"
    assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=core).decode().strip() == pin
    target = root / "packages/core"
    target.mkdir(parents=True)
    subprocess.run([sys.executable, ref / "fixture.py", root], cwd=core, check=True)
    shutil.copy(ref / "permissions.mjs", target)
    script = (ref / "attempt.mjs").read_text()
    # Replace the answer fiber with an external caller that interrupts the
    # attempt only after the real assertion has published its prompt.
    script = script.replace("Clock, Deferred,", "Clock, Fiber, Deferred,")
    script = script.replace("const exit = yield* step", "const running = yield* step")
    script = script[:script.index("            const answer =")] + script[script.index("            yield* permission\n"):]
    script = script.replace("    .pipe(Effect.exit)", """    .pipe(Effect.forkScoped)
  yield* Deferred.await(asked)
  yield* Fiber.interrupt(running)
  const exit = yield* Fiber.await(running)
  assert.ok(Exit.hasInterrupts(exit))
  assert.equal(toolResult, undefined)""")
    assert "Fiber.interrupt(running)" in script
    (target / "interrupt.mjs").write_text(script)
    subprocess.run(["bun", "--no-install", target / "interrupt.mjs"], cwd=core,
                   env=dict(PATH=os.environ["PATH"], CASE="edit", HOME=str(root), OUT=str(root)),
                   timeout=30, check=True)


def run(binary, data, interrupt):
    header = {k: v for k, v in data.items() if k not in ("decision", "events", "toolResult", "fiberId")}
    payload = [header, data["events"], data["decision"]["id"], data["fiberId"]]
    if interrupt:
        payload.append("")
    else:
        payload += [data["decision"]["reply"], data.get("toolResult")]
    return subprocess.check_output([binary], input=json.dumps(payload, separators=(",", ":")).encode(), timeout=15)


if __name__ == "__main__":
    source, ref = [Path(x).resolve() for x in sys.argv[1:]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        capture(root, source, ref)
        package = root / "runner"
        for src in HERE.parent.parent.rglob("*.blood"):
            if ".blood" in src.parts or not src.is_file() or package in src.parents:
                continue
            dest = package / src.relative_to(HERE.parent.parent)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, dest)
        shutil.copy(HERE / "held.blood.txt", package / "held.blood")
        binary = root / "held"
        subprocess.run(["blood", "build", "runner.oracle.main", "-o", binary], check=True, cwd=package)
        for case in ("edit", "denied", "interrupted"):
            location = root if case == "interrupted" else ref / case
            tape = json.loads((location / "input.json").read_bytes())
            actual = run(binary, tape, case == "interrupted")
            expected = (location / "trace.jsonl").read_bytes()
            if actual != expected:
                raise ValueError((case, actual[-450:], expected[-450:]))
            print(case, len(actual), "bytes")
