"""Exercise the compiled ACP worker with isolated workspaces and a loopback Chat endpoint."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys
import tempfile
import threading


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def rpc(key, method, **params):
    return compact(dict(jsonrpc="2.0", id=key, method=method, params=params)) + "\n"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.posts.append((self.path, self.headers, body))
        if self.server.mode == "auth":
            self.send_error(401, "fixture-only detail")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        if self.server.mode in ("fd-cancel", "acp-cancel"):
            self.server.started.set()
            self.server.stop.wait(10)
            return
        first = self.server.mode in ("once", "reject", "stale", "pending", "again") and len(self.server.posts) == 1
        again = self.server.mode == "again" and len(self.server.posts) == 3
        if first or again:
            call = {"index": 0, "id": "call_2" if again else "call_1", "type": "function",
                    "function": {"name": "read", "arguments": '{"path":"note.txt"}'}}
            frames = [({"tool_calls": [call]}, "tool_calls")]
        else:
            frames = [({"content": "café "}, None), ({"content": "雪"}, "stop")]
        if self.server.mode == "ordered":
            frames = [({"content": f"café {len(self.server.posts)} "}, None), ({"content": "雪"}, "stop")]
        if self.server.mode == "reasoning":
            frames.insert(0, ({"reasoning_content": "synthetic thought"}, None))
        for delta, reason in frames:
            choice = dict(delta=delta, finish_reason=reason)
            data = ("data: " + compact(dict(choices=[choice])) + "\r\n\r\n").encode()
            self.wfile.write(data)
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")


def session_config(root, server, mode, bridge=None):
    api = dict(name="chat-completions", kind="language", metadataKey="openai",
               nativeKeys=[], baseURL=f"http://127.0.0.1:{server.server_port}/v1")
    model = dict(kind="language", id="local", provider="local", api=api, auth={"type": "none"})
    resolved = dict(model=model, ref=dict(id="local", providerID="local"),
                    capabilities=dict(tools=True, input=["text"], output=["text"]),
                    cost=[], limit=dict(context=4096, output=512))
    settings = dict(session=dict(id="ses_live", projectID="p"), agent="build", model=resolved)
    return dict(cwd=root, inboxID="msg_u", created="1970-01-01T00:00:00.000Z", delta={},
                assistantIDs=["msg_a", "msg_b"], permissionIDs=["per_read"], fiberID=77,
                modelName="Local", initial=[], settings=settings, cancelFD3=mode == "fd-cancel",
                watchStdin=bool(bridge) or mode == "acp-cancel",
                read=bool(bridge) or mode in ("once", "reject", "stale", "pending"))


def check(worker, root, server, mode, bridge=None):
    server.mode = "once" if bridge else mode
    server.posts = []
    server.started = threading.Event()
    server.stop = threading.Event()
    host = session_config(root, server, mode, bridge)
    if bridge:
        env = dict(os.environ, LAB=root, WORKER=worker, CHOICE=mode, HEME_SESSION=compact(host))
        subprocess.run(["blood", "test", "--engine", "native", "-k", "supervised Heme"],
                       cwd=bridge, env=env, check=True, timeout=180)
        assert len(server.posts) == (2 if mode == "once" else 1)
        for _, headers, body in server.posts:
            assert "Authorization" not in headers
            messages = json.loads(body)["messages"]
            assert messages[1] == dict(role="user", content="/ literal slash")
        if mode == "once":
            assert messages[-1]["role"] == "tool" and "1: one" in messages[-1]["content"]
        print("botd", mode, len(server.posts), "POSTs", flush=True)
        return
    text = 'independent\n"雪" 🌊'
    if mode in ("slash", "literal", "command"):
        text = {"slash": "/", "literal": "/ literal slash", "command": "  /help"}[mode]
    data = rpc("start", "initialize", protocolVersion=1)
    data += rpc(2, "session/new", cwd=root, mcpServers=[])
    data += rpc(3, "session/prompt", sessionId="ses_live", prompt=[dict(type="text", text=text)])
    if mode == "pending":
        reply = compact(dict(jsonrpc="2.0", method="session/cancel", params=dict(sessionId="ses_live"))) + "\n"
    elif host["read"]:
        answer = dict(outcome="selected", optionId="once" if mode == "stale" else mode)
        reply = compact(dict(jsonrpc="2.0", id="old" if mode == "stale" else "per_read",
                             result=dict(outcome=answer))) + "\n"
    kwargs = dict(env={"HEME_SESSION": compact(host)}, stdin=subprocess.PIPE,
                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if host["read"]:
        with subprocess.Popen([worker], **kwargs) as proc:
            try:
                proc.stdin.write(data.encode())
                proc.stdin.flush()
                prefix = bytearray()
                while b"session/request_permission" not in prefix or not prefix.endswith(b"\n"):
                    assert select.select([proc.stdout], [], [], 5)[0], "permission timeout"
                    chunk = os.read(proc.stdout.fileno(), 4096)
                    assert chunk and len(prefix) < 65536
                    prefix.extend(chunk)
                ask = json.loads(prefix.splitlines()[-1])
                assert ask["id"] == "per_read" and ask["params"]["sessionId"] == "ses_live"
                assert len(server.posts) == 1 and b"1: one" not in prefix
                rest, err = proc.communicate(reply.encode(), timeout=15)
                result = bytes(prefix) + rest
            finally:
                if proc.poll() is None:
                    proc.kill()
    elif mode == "acp-cancel":
        with subprocess.Popen([worker], **kwargs) as proc:
            try:
                proc.stdin.write(data.encode())
                proc.stdin.flush()
                assert server.started.wait(5)
                for session in ("ses_old", "ses_live"):
                    cancel = dict(jsonrpc="2.0", method="session/cancel", params=dict(sessionId=session))
                    proc.stdin.write((compact(cancel)+"\n").encode())
                    proc.stdin.flush()
                result, err = proc.communicate(timeout=4)
            finally:
                server.stop.set()
                if proc.poll() is None:
                    proc.kill()
    elif mode == "fd-cancel":
        reader, writer = os.pipe()
        try:
            with subprocess.Popen(["/bin/sh", "-c", f'exec 3<&{reader}; exec "$1"', "sh", worker],
                                  pass_fds=(reader,), **kwargs) as proc:
                proc.stdin.write(data.encode())
                proc.stdin.flush()
                assert server.started.wait(5)
                os.write(writer, b"1")
                result, err = proc.communicate(timeout=5)
        finally:
            server.stop.set()
            os.close(reader)
            os.close(writer)
    else:
        with subprocess.Popen([worker], **kwargs) as proc:
            result, err = proc.communicate(data.encode(), timeout=15)
    assert not err and b"fixture-only detail" not in result, (err, result)
    rows = [json.loads(line) for line in result.splitlines()]
    if mode == "command":
        assert not server.posts and proc.returncode == 0 and rows[-1]["error"]["code"] == -32602
        print("command refused before POST", flush=True)
        return
    assert len(server.posts) == (2 if mode == "once" else 1), (mode, rows)
    for path, headers, body in server.posts:
        assert path == "/v1/chat/completions" and "Authorization" not in headers
        assert headers["x-opencode-session-id"] == "ses_live"
        messages = json.loads(body)["messages"]
        assert messages[1] == dict(role="user", content=text)
        assert "# Your Model\n- Name: Local" in messages[0]["content"]
    assert result.count(b"session/request_permission") == int(host["read"])
    if mode in ("stale", "auth"):
        assert proc.returncode == 1 and rows[-1]["error"]["code"] == -32603, rows
    else:
        assert proc.returncode == 0, rows
        if mode in ("fd-cancel", "acp-cancel", "reject", "pending"):
            assert rows[-1]["result"]["stopReason"] == "cancelled", rows
        else:
            chunks = [r["params"]["update"] for r in rows if r.get("method") == "session/update"]
            texts = [r for r in chunks if r["sessionUpdate"] == "agent_message_chunk"]
            assert "".join(r["content"]["text"] for r in texts) == "café 雪", rows
            assert texts[0]["messageId"] == ("msg_b" if mode == "once" else "msg_a")
            assert rows[-1]["result"]["stopReason"] == "end_turn"
    if mode == "once":
        assert messages[-1]["role"] == "tool" and messages[-1]["tool_call_id"] == "call_1"
        assert "1: one" in messages[-1]["content"]
    else:
        assert b"1: one" not in result
    print(mode, len(server.posts), "POSTs", len(rows), "ACP frames", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        sys.exit("usage: python3 -B http_test.py WORKER [BOTD]")
    with tempfile.TemporaryDirectory() as root, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        note = Path(root, "note.txt")
        note.write_bytes(b"one\n")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            if len(sys.argv) == 3:
                source = Path(sys.argv[2]).resolve()
                pin = "bfc9afd525db26359c2cf55927ef7ab83fca6ee2"
                assert subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=source).strip().decode() == pin
                with tempfile.TemporaryDirectory() as bridge:
                    archive = subprocess.check_output(["git", "archive", "HEAD:blood/acp"], cwd=source)
                    subprocess.run(["tar", "xf", "-"], input=archive, cwd=bridge, check=True)
                    shutil.copy(Path(__file__).with_name("bridge.blood.in"), Path(bridge, "bridge.blood"))
                    for mode in ("cancel", "once", "reject"):
                        check(str(Path(sys.argv[1]).resolve()), root, server, mode, bridge)
                        assert note.read_bytes() == b"one\n"
            for mode in ("text", "slash", "literal", "command", "pending", "once", "reject",
                         "stale", "auth", "fd-cancel", "acp-cancel"):
                check(str(Path(sys.argv[1]).resolve()), root, server, mode)
                assert note.read_bytes() == b"one\n"
        finally:
            server.shutdown()
            thread.join()
