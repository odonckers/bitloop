"""Follow a real approved ACP read with another prompt on the same pipes."""
import json
from pathlib import Path
import runpy
import select
import shutil
import subprocess
import sys
import tempfile
import threading

from http_test import Handler, ThreadingHTTPServer, compact, rpc, session_config
from two_test import exchange


def reference(source):
    here = Path(__file__).resolve().parent
    pin = "81b88f5eae2bbc7489d02b9cc7ac7edda9f69257"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        archive = subprocess.check_output(["git", "archive", pin, "runner/session/compare.py",
                                           "compatibility/opencode/fixture.py"], cwd=here.parents[1])
        subprocess.run(["tar", "xf", "-"], cwd=work, input=archive, check=True)
        fixture = work / "runner/session"
        shutil.copy(here / "read_turn.ts", fixture / "turn.ts")
        out = work / "out"
        out.mkdir()
        return runpy.run_path(str(fixture / "compare.py"))["capture"](source, out)


def check(worker, root, server, oracle, cancel=False):
    server.posts = []
    server.mode = "once"
    note = Path(root, "note.txt")
    note.write_text("one\n")
    host = session_config(root, server, "once")
    host.update(watchStdin=True, nextPrompt=dict(inboxID="msg_next", created="1970-01-01T00:00:01.000Z"))
    host["assistantIDs"].append("msg_c")
    host["permissionIDs"].append("per_next")
    with subprocess.Popen([worker], stdin=-1, stdout=-1, stderr=-1, bufsize=0,
                          env={"HEME_SESSION": compact(host)}) as proc:
        try:
            exchange(proc, 1, "initialize", protocolVersion=1)
            exchange(proc, 2, "session/new", cwd=root, mcpServers=[])
            proc.stdin.write(rpc(3, "session/prompt", sessionId="ses_live",
                                 prompt=[dict(type="text", text="Read note.txt")]).encode())
            asked = completed = 0
            while True:
                assert select.select([proc.stdout], [], [], 10)[0]
                frame = json.loads(proc.stdout.readline())
                if frame.get("id") == 3:
                    assert frame["result"]["stopReason"] == ("cancelled" if cancel else "end_turn")
                    break
                if frame["method"] == "session/request_permission":
                    assert frame["id"] == "per_read" and not asked
                    asked += 1
                    answer = dict(jsonrpc="2.0", id=frame["id"],
                                  result=dict(outcome=dict(outcome="selected", optionId="once")))
                    if cancel:
                        answer = dict(jsonrpc="2.0", method="session/cancel", params=dict(sessionId="ses_live"))
                    proc.stdin.write((compact(answer)+"\n").encode())
                elif frame["params"]["update"].get("status") == "completed":
                    completed += 1
            assert asked == 1 and completed == int(not cancel)
            assert len(server.posts) == (1 if cancel else 2)
            note.write_text("changed\n")
            row, chunks = exchange(proc, 4, "session/prompt", sessionId="ses_live",
                                   prompt=[dict(type="text", text="Repeat it")])
            if cancel:
                assert row["error"]["code"] == -32602 and not chunks and len(server.posts) == 1
            else:
                assert row.get("result", {}).get("stopReason") == "end_turn", (row, len(server.posts))
                assert chunks == [("msg_c", "café "), ("msg_c", "雪")]
                assert len(server.posts) == 3
                for i, (path, headers, body) in enumerate(server.posts):
                    assert path == "/v1/chat/completions" and "Authorization" not in headers
                    assert json.loads(body)["messages"][1:] == oracle[i], (i, json.loads(body)["messages"][1:], oracle[i])
            out, err = proc.communicate(timeout=5)
            assert not out and not err and proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    print("cancelled read refused continuation" if cancel else "three Chat message arrays matched the fork")


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 3:
        sys.exit("usage: python3 -B read_test.py WORKER OPENCODE")
    oracle = reference(Path(sys.argv[2]).resolve())
    with tempfile.TemporaryDirectory() as root, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            for cancel in (True, False):
                check(str(Path(sys.argv[1]).resolve()), root, server, oracle, cancel)
        finally:
            server.shutdown()
