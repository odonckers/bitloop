"""Black-box ACP peers over stdio with the staged in-memory AI fixture."""
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile

CAP = "botd.sh/turnCorrelationV1"
KEY = "botd.sh/turnId"
NIL = "00000000-0000-0000-0000-000000000000"
FIRST = "00000000-0000-4000-8000-00000000000a"
SECOND = "00000000-0000-4000-8000-00000000000b"
THIRD = "00000000-0000-4000-8000-00000000000c"


def peer(binary, root, enabled, cancel=False):
    settings = dict(session=dict(id="ses_live", projectID="p"), agent="build",
                    model=dict(model=dict(kind="language", id="local", provider="local",
                                          api=dict(name="chat-completions", kind="language",
                                                   metadataKey="openai", nativeKeys=[], baseURL="fixture"),
                                          auth=dict(type="none")),
                               ref=dict(id="local", providerID="local"), cost=[],
                               capabilities=dict(tools=True, input=["text"], output=["text"]),
                               limit=dict(context=4096, output=512)))
    config = dict(cwd=root, inboxID="msg_u", created="1970-01-01T00:00:00.000Z", delta={},
                  assistantIDs=["msg_a", "msg_b", "msg_c"], permissionIDs=["per_read"], fiberID=77,
                  modelName="Local", initial=[], settings=settings, read=True,
                  nextPrompt=dict(inboxID="msg_next", created="1970-01-01T00:00:01.000Z"))
    if enabled:
        config["assistantIDs"].append("msg_d")
        config["nextPrompt"] = [config["nextPrompt"], dict(inboxID="msg_last", created="1970-01-01T00:00:02.000Z")]
    env = {"HEME_SESSION": json.dumps(config, separators=(",", ":"))}
    with subprocess.Popen([binary], stdin=-1, stdout=-1, stderr=-1, bufsize=0, env=env) as proc:
        def send(**fields):
            proc.stdin.write((json.dumps(dict(jsonrpc="2.0", **fields))+"\n").encode())

        def receive():
            assert select.select([proc.stdout], [], [], 8)[0]
            return json.loads(proc.stdout.readline())

        def prompt(key, turn, text):
            params = dict(sessionId="ses_live", prompt=[dict(type="text", text=text)])
            if turn:
                params["_meta"] = {KEY: turn, "other": "private"}
            send(id=key, method="session/prompt", params=params)

        def events(key, turn, decision=False):
            kinds = []
            while True:
                row = receive()
                if row.get("id") == key:
                    assert row["result"]["stopReason"] == ("cancelled" if cancel else "end_turn")
                    assert KEY not in json.dumps(row)
                    return kinds
                p = row["params"]
                assert p["sessionId"] == "ses_live"
                assert p.get("_meta") == ({KEY: turn} if enabled else None), row
                if row["method"] == "session/request_permission":
                    assert decision and row["id"] == "per_read"
                    decision = False
                    kinds.append("permission")
                    if cancel:
                        send(method="session/cancel", params=dict(sessionId="ses_live"))
                    else:
                        send(id=row["id"], result=dict(outcome=dict(outcome="selected", optionId="once")))
                else:
                    assert row["method"] == "session/update"
                    kinds.append(row["params"]["update"]["sessionUpdate"])

        try:
            caps = {"_meta": {CAP: True}} if enabled else {}
            send(id=1, method="initialize", params=dict(protocolVersion=1, clientCapabilities=caps))
            assert receive()["result"]["agentCapabilities"] == caps
            send(id=2, method="session/new", params=dict(cwd=root, mcpServers=[]))
            assert receive()["result"] == {"sessionId": "ses_live"}
            prompt(3, FIRST if enabled else None, "read")
            kinds = events(3, FIRST, True)
            assert kinds[:4] == ["tool_call", "tool_call_update", "permission", "tool_call_update"], kinds
            if not cancel:
                assert kinds[4:] == ["agent_message_chunk"]
                if enabled:
                    for key, bad in enumerate([None, SECOND.upper(), "invalid", NIL, FIRST], 4):
                        prompt(key, bad, "refused")
                        row = receive()
                        assert row.get("id") == key and row["error"]["code"] == -32602, (bad, row)
                    prompt(9, SECOND, "/refused")
                    assert receive()["error"]["code"] == -32602
                    prompt(10, SECOND, "continue")
                    assert events(10, SECOND) == ["agent_message_chunk"]
                    for key, used in [(11, FIRST), (12, SECOND)]:
                        prompt(key, used, "refused")
                        row = receive()
                        assert row.get("id") == key and row["error"]["code"] == -32602, (used, row)
                prompt("finish", THIRD if enabled else NIL, "think")
                assert events("finish", THIRD) == ["agent_thought_chunk", "agent_message_chunk"]
            out, err = proc.communicate(timeout=5)
            assert proc.returncode == 0 and not out and not err
        finally:
            if proc.poll() is None:
                proc.kill()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        Path(root, "note.txt").write_text("one\n")
        for enabled, cancel in [(True, False), (False, False), (True, True)]:
            peer(sys.argv[1], root, enabled, cancel)
            print("correlation", enabled, "cancel", cancel, "passed")
