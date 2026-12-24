"""Stateless model-step protocol over pipes, including a fragmented frame."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


with tempfile.TemporaryDirectory() as cwd:
    helper = subprocess.Popen([Path(sys.argv[1]).resolve()], cwd=cwd, env={},
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def step(frame):
        wire = json.dumps(frame).encode() + b"\n"
        for part in (wire[:3], wire[3:]):
            helper.stdin.write(part)
            helper.stdin.flush()
        return json.loads(helper.stdout.readline())

    start = {"type": "start", "text": "heme edit"}
    expected = {"type": "tool", "name": "edit",
                "input": {"path": "heme-proof.txt", "text": "approved\n"}}
    assert step(start) == expected
    assert step({"type": "grant", "optionId": "allow_once"})["type"] == "error"
    assert step({"type": "feedback", "name": "edit", "ok": False}) == {
        "type": "stop", "reason": "end_turn"}
    assert step({"type": "cancel"}) == {"type": "stop", "reason": "cancelled"}
    assert step(start) == expected
    helper.stdin.write(b"{bad json}\n")
    helper.stdin.flush()
    assert json.loads(helper.stdout.readline())["type"] == "error"
    helper.stdin.close()
    assert helper.wait(timeout=3) == 0
    assert not list(Path(cwd).iterdir())
