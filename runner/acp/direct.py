"""Compare complete raw Session and ACP payloads from independent Bun runs."""
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile

work = Path(sys.argv[1]).resolve()
tape = json.loads((work / "compatibility/opencode/read/input.json").read_bytes())
prompt = tape["messages"][0]["content"]
sid = "ses_runner_test"


def frame(**fields):
    return json.dumps({"jsonrpc": "2.0", **fields}, separators=(",", ":")).encode() + b"\n"


def equal(actual, expected, where):
    if actual != expected:
        i = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                 min(len(actual), len(expected)))
        raise AssertionError((where, i, actual[i:i+160], expected[i:i+160]))


def exercise(action, trace):
    worker = subprocess.Popen([work / "heme-acp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=trace, bufsize=0, cwd=work, env={})
    try:
        def send(data):
            worker.stdin.write(data)

        def receive():
            assert select.select([worker.stdout], [], [], 12)[0], "ACP timeout"
            row = worker.stdout.readline()
            if not row:
                trace.seek(0)
                raise AssertionError(trace.read()[-450:])
            return row

        init = frame(id=1, method="initialize", params={"protocolVersion": 1, "clientCapabilities": {}})
        send(init[:7])
        send(init[7:] + frame(id=2, method="session/new", params={"cwd": "/lab", "mcpServers": []}))
        assert json.loads(receive())["result"]["protocolVersion"] == 1
        assert json.loads(receive())["result"]["sessionId"] == sid
        send(frame(id=3, method="session/prompt", params={"sessionId": sid, "prompt": prompt}))
        interrupted = action in ("cancel", "cancelled", "stale")
        case = work / ("approved" if interrupted else action)
        expected = (case / "acp.jsonl").read_bytes().splitlines()
        asked = []
        for payload in expected:
            obj = json.loads(payload)
            if "toolCall" in obj:
                key = obj["toolCall"]["toolCallId"].replace("call_", "per_")
                asked.append(key)
                prefix = frame(id=key, method="session/request_permission")
            elif "update" in obj:
                prefix = frame(method="session/update")
            else:
                prefix = frame(id=3)
            field = b',"result":' if "stopReason" in obj else b',"params":'
            equal(receive(), prefix[:-2] + field + payload + b'}\n', action)
            if "toolCall" not in obj:
                continue
            assert not select.select([worker.stdout], [], [], 0.05)[0], "premature tool result"
            if interrupted and len(asked) == 2:
                if action == "cancel":
                    send(frame(method="session/cancel", params={"sessionId": sid}))
                elif action == "cancelled":
                    send(frame(id=key, result={"outcome": {"outcome": "cancelled"}}))
                else:
                    send(frame(id=asked[0], result={"outcome": {"outcome": "selected", "optionId": "once"}}))
                    break
                assert json.loads(receive())["params"]["update"]["status"] == "failed"
                assert json.loads(receive())["result"]["stopReason"] == "cancelled"
                break
            choice = "reject" if key == "per_" + action else "once"
            send(frame(id=key, result={"outcome": {"outcome": "selected", "optionId": choice}}))
        worker.stdin.close()
        status = worker.wait(timeout=8)
        assert not worker.stdout.read()
        trace.seek(0)
        actual = trace.read()
        if action == "stale":
            assert status != 0 and b"export default 2" not in actual
        elif interrupted:
            assert status == 0 and b"export default 2" not in actual
            assert json.loads(actual.splitlines()[-1])["exit"]["_tag"] == "Failure"
        else:
            assert status == 0
            equal(actual, (case / "trace.jsonl").read_bytes(), action)
        print(action, len(asked), "prompts,", len(actual), "bytes")
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()


for name in ("approved", "read", "edit", "test", "cancel", "cancelled", "stale"):
    with tempfile.TemporaryFile(dir=work) as trace:
        exercise(name, trace)
