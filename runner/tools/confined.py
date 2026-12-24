"""Exercise the native file guard independently of upstream's wider path support."""
import json
import os
import subprocess
import sys
from pathlib import Path

work = Path(sys.argv[1])
root = work / "guards"
root.mkdir()
target = root / "target.txt"
target.write_bytes(b"before\n")
(root / "link.txt").symlink_to(target)
os.link(target, root / "hard.txt")


def command(name, filename):
    args = {"path": filename}
    if name == "edit":
        args.update(oldString="before", newString="after")
    snapshot = {
        "sessionID": "ses_reference", "agent": "build", "messageID": "msg_guard",
        "call": {"type": "tool-call", "id": "call_guard", "name": name, "input": args},
        "definitions": [[name, {"type": "tool", "name": name}]],
    }
    return [work / "compare", root, json.dumps(snapshot, separators=(",", ":"))]


def run(name, filename, reply=None):
    proc = subprocess.run(
        command(name, filename),
        input=reply or b"", capture_output=True, timeout=5,
    )
    assert proc.returncode != 0 and b"blood failure:" in proc.stderr, proc
    return proc


for link in ("link.txt", "hard.txt"):
    for op in ("read", "edit"):
        result = run(op, link, b'{"_id":"Exit","_tag":"Success"}\n')
        assert b"single-link regular file" in result.stderr
        assert target.read_bytes() == b"before\n"

plain = root / "plain.txt"
plain.write_bytes(b"before\n")
for reply in (None, b"{}\n", b'{"_id":"Exit","_tag":"Success","value":true}\n'):
    result = run("edit", "plain.txt", reply)
    assert result.stdout.startswith(b"assert\n")
    assert plain.read_bytes() == b"before\n"
with subprocess.Popen(command("edit", "plain.txt"), stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
    assert proc.stdout.readline() == b"assert\n"
    assert json.loads(proc.stdout.readline())["action"] == "edit"
    assert "aliases" in json.loads(proc.stdout.readline())
    plain.write_bytes(b"changed\n")
    _, err = proc.communicate(b'{"_id":"Exit","_tag":"Success"}\n', timeout=5)
    assert proc.returncode != 0 and b"changed during approval" in err
    assert plain.read_bytes() == b"changed\n"
print("8 native confinement and settlement checks passed")
