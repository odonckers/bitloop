import json
from pathlib import Path


def check(name, reply):
    root = Path(__file__).parent / name
    tape = json.loads((root / "input.json").read_bytes())
    *events, exit = map(json.loads, (root / "trace.jsonl").read_bytes().splitlines())
    types = [row["publish"][0]["type"] for row in events]
    assert types[0] == "session.step.started"
    assert "session.text.delta" in types
    if reply:
        asked = types.index("permission.asked")
        answered = types.index("permission.replied")
        assert types.index("session.tool.called") < asked < answered
        assert events[asked]["publish"][1]["id"] == events[answered]["publish"][1]["requestID"] == tape["decision"]["id"]
        assert events[answered]["publish"][1]["reply"] == reply
        assert answered < types.index("session.tool.failed" if reply == "reject" else "session.tool.success")
    if reply == "reject":
        assert types[-1] == "session.step.failed" and "failure" in exit
        assert exit["failure"]["reasons"] == [{"_tag": "Interrupt", "fiberId": tape["fiberId"]}]
    else:
        assert types[-1] == "session.step.ended"
        assert exit["outcome"] == {"_tag": "Completed", "needsContinuation": bool(reply)}


for case in ("read", "edit", "test"):
    check(case, "once")
check("denied", "reject")
check("stop", None)
