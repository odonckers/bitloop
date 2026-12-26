"""Exercise sequential prompts in a single live ACP process."""
import json
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import threading

from http_test import Handler, ThreadingHTTPServer, compact, rpc, session_config


def exchange(proc, key, method, **params):
    proc.stdin.write(rpc(key, method, **params).encode())
    proc.stdin.flush()
    chunks = []
    while True:
        assert select.select([proc.stdout], [], [], 10)[0], "ACP timeout"
        row = json.loads(proc.stdout.readline())
        if "id" in row:
            assert row["id"] == key
            return row, chunks
        assert row["method"] == "session/update" and row["params"]["sessionId"] == "ses_live"
        update = row["params"]["update"]
        chunks.append((update["messageId"], update["content"]["text"]))


def check(worker, root, server, enabled, mode="text"):
    server.posts = []
    server.mode = mode
    host = session_config(root, server, "text")
    host["watchStdin"] = True
    if enabled:
        host["nextPrompt"] = dict(inboxID="msg_next", created="1970-01-01T00:00:01.000Z")
    with subprocess.Popen([worker], stdin=-1, stdout=-1, stderr=-1, bufsize=0,
                          env={"HEME_SESSION": compact(host)}) as proc:
        try:
            assert exchange(proc, 1, "initialize", protocolVersion=1)[0]["result"]["protocolVersion"] == 1
            assert exchange(proc, 2, "session/new", cwd=root, mcpServers=[])[0]["result"]["sessionId"] == "ses_live"
            expected = []
            for i, text in enumerate(('Remember λ\n"one"', "Repeat it", "Again?")):
                row, chunks = exchange(proc, i+3, "session/prompt", sessionId="ses_live",
                                       prompt=[dict(type="text", text=text)])
                if i == 1 + (enabled and mode == "text"):
                    assert row["error"]["code"] == -32602 and not chunks and len(server.posts) == i
                    break
                assert row.get("result", {}).get("stopReason") == "end_turn", row
                if mode == "reasoning":
                    assert chunks.pop(0)[1] == "synthetic thought"
                assert {key for key, _ in chunks} == {host["assistantIDs"][i]}
                reply = "".join(piece for _, piece in chunks)
                assert reply == "café 雪"
                expected.append(dict(role="user", content=text))
                assert len(server.posts) == i+1
                path, headers, body = server.posts[i]
                assert path == "/v1/chat/completions" and "Authorization" not in headers
                messages = json.loads(body)["messages"]
                if i == 0:
                    system = messages[0]
                    assert system["role"] == "system"
                assert messages == [system, *expected], messages
                expected.append(dict(role="assistant", content=reply))
            out, err = proc.communicate(timeout=5)
            assert not out and not err and proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    print(mode, len(server.posts), "POSTs, next prompt refused", flush=True)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("assertions required")
    with tempfile.TemporaryDirectory() as root, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            worker = str(Path(sys.argv[1]).resolve())
            check(worker, root, server, False)
            check(worker, root, server, True)
            check(worker, root, server, True, "reasoning")
        finally:
            server.shutdown()
