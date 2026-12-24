"""Exercise native ACP framing, the suspension point and raw differential traces."""
import json
from pathlib import Path
import select
import subprocess
import sys

work = Path(sys.argv[1]).resolve()
tape = json.loads((work / "compatibility/opencode/read/input.json").read_bytes())
sid = tape["sessionID"]
prompt = tape["messages"][0]["content"]
request = tape["decision"]["id"]


def frame(**fields):
    return json.dumps({"jsonrpc": "2.0", **fields}, separators=(",", ":")).encode() + b"\n"


def exercise(action):
    worker = subprocess.Popen([work / "heme-acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, bufsize=0, cwd=work, env={})
    try:
        def send(data):
            worker.stdin.write(data)

        def receive():
            assert select.select([worker.stdout], [], [], 5)[0], "ACP timeout"
            row = worker.stdout.readline()
            assert row, "worker exited"
            return row

        init = frame(id=1, method="initialize", params={"protocolVersion": 1, "clientCapabilities": {}})
        send(init[:7])
        send(init[7:] + frame(id=2, method="session/new", params={"cwd": "/lab", "mcpServers": []}))
        assert json.loads(receive())["result"]["protocolVersion"] == 1
        assert json.loads(receive())["result"]["sessionId"] == sid
        send(frame(id=3, method="session/prompt", params={"sessionId": sid, "prompt": prompt}))
        expected = (work / ("reject" if action == "reject" else "once") / "acp.jsonl").read_bytes().splitlines()
        for index in range(5):
            prefix = (frame(id=request, method="session/request_permission") if index == 4
                      else frame(method="session/update"))
            actual = receive()
            assert actual == prefix[:-2] + b',"params":' + expected[index] + b'}\n', actual
        assert not select.select([worker.stdout], [], [], 0.1)[0], "tool ran before authority"
        if action == "cancel":
            send(frame(method="session/cancel", params={"sessionId": sid}))
        elif action == "cancelled":
            send(frame(id=request, result={"outcome": {"outcome": "cancelled"}}))
        else:
            send(frame(id=request, result={"outcome": {"outcome": "selected", "optionId": action}}))
        tool, result = receive(), receive()
        worker.stdin.close()
        assert worker.wait(timeout=5) == 0
        trace = worker.stderr.read()
        assert not worker.stdout.read()
        if action in ("once", "reject"):
            assert tool == frame(method="session/update")[:-2] + b',"params":' + expected[5] + b'}\n', tool
            assert result == frame(id=3)[:-2] + b',"result":' + expected[6] + b'}\n', result
            assert trace == (work / action / "trace.jsonl").read_bytes(), trace
        else:
            assert json.loads(tool)["params"]["update"]["status"] == "failed"
            assert json.loads(result)["result"]["stopReason"] == "cancelled"
            assert b"session.tool.success" not in trace and b"export default" not in trace
        print("ACP", action, "passed")
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()


for case in ("once", "reject", "cancel", "cancelled"):
    exercise(case)
