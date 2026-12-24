"""Check standalone tapes and optionally compare all bytes with a fresh run."""

import json
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Run without -O")

base = Path(__file__).parent


def load(path):
    data = (base / path).read_bytes()
    if len(sys.argv) == 2:
        assert data == (Path(sys.argv[1]) / path).read_bytes(), path
    if path.endswith(".jsonl"):
        return [json.loads(line) for line in data.splitlines()]
    return json.loads(data)


def check(name):
    tape = load(f"{name}/input.json")
    *rows, result = load(f"{name}/trace.jsonl")
    definitions, data = zip(*(row["publish"] for row in rows))
    types = [d["type"] for d in definitions]
    assert types[0] == "session.step.started"
    assert data[0]["started"] == tape["clock"]
    assert all(item["sessionID"] == tape["sessionID"] for item in data)
    assert data[-1]["tokens"] == {
        "input": 10, "output": 4, "reasoning": 2, "cache": {"read": 3, "write": 2}
    }
    assert [item["delta"] for kind, item in zip(types, data) if kind == "session.text.delta"] == [
        e["text"] for e in tape["events"] if e["type"] == "text-delta"
    ]
    if "decision" in tape:
        asked = types.index("permission.asked")
        answered = types.index("permission.replied")
        assert types.index("session.tool.called") < asked < answered
        assert data[asked]["id"] == data[answered]["requestID"] == tape["decision"]["id"]
        assert data[answered]["reply"] == tape["decision"]["reply"]
        assert answered < types.index("session.tool.failed" if name == "denied" else "session.tool.success")
    if name == "denied":
        assert types[-1] == "session.step.failed" and "toolResult" not in tape
        assert result["failure"]["reasons"] == [{"_tag": "Interrupt", "fiberId": tape["fiberId"]}]
    else:
        assert types[-1] == "session.step.ended"
        assert data[-1]["finish"] == tape["events"][-1]["reason"]
        assert result["outcome"] == {"_tag": "Completed", "needsContinuation": "toolResult" in tape}
    if name == "last":
        assert tape["lastStep"] and "permission.asked" not in types
        assert data[types.index("session.tool.failed")]["error"]["type"] == "tool.execution"
    return tape


def turn(flow, tapes):
    *rows, result = load(flow + ".jsonl")
    requests = [row["request"] for row in rows if "request" in row]
    assert len(requests) == len(tapes)
    assert requests[0]["messages"][0]["content"] == tapes[0]["messages"][0]["content"]
    assert all(r["system"] and r["model"]["auth"] == {"type": "none"} for r in requests)
    events = [row["publish"] for row in rows if "publish" in row]

    def items(kind):
        return [data for definition, data in events if definition["type"] == kind]

    assert [d["id"] for d in items("permission.asked")] == [
        t["decision"]["id"] for t in tapes if "decision" in t
    ]
    assert [(d["requestID"], d["reply"]) for d in items("permission.replied")] == [
        (t["decision"]["id"], t["decision"]["reply"]) for t in tapes if "decision" in t
    ]
    assert [d["input"] for d in items("session.tool.called")] == [
        e["input"] for t in tapes for e in t["events"] if e["type"] == "tool-call"
    ]
    assert [d["content"] for d in items("session.tool.success")] == [
        t["toolResult"]["content"] for t in tapes if "toolResult" in t
    ]
    if flow == "approved":
        assert result["exit"]["_tag"] == "Success"
        assert [d["finish"] for d in items("session.step.ended")] == ["tool-calls"] * 3 + ["stop"]
        for request, tape in zip(requests[1:], tapes):
            part = request["messages"][-1]["content"][0]
            assert part["result"]["value"] == tape["toolResult"]["content"][0]["text"]
    else:
        assert result["exit"]["_tag"] == "Failure"
        assert items("session.step.failed")[0]["error"]["type"] == "aborted"
        assert not items("session.step.ended")


turn("approved", [check(name) for name in ("read", "edit", "test", "stop")])
turn("rejected", [check("denied")])
check("last")
