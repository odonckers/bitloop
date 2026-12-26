"""Exercise sequential prompts in a single live ACP process."""
import json
from pathlib import Path
import runpy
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


PROMPTS = ["Remember λ", "Repeat it", "Again?", 'Last\n"雪"']


def fork_turns(source):
    # Reuse the pinned session test. Change only stimulus, length and capture.
    repo = Path(__file__).resolve().parents[2]
    pin = "81b88f5eae2bbc7489d02b9cc7ac7edda9f69257"
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        archive = subprocess.check_output(["git", "archive", pin, "runner/session",
                                           "compatibility/opencode/fixture.py"], cwd=repo)
        subprocess.run(["tar", "xf", "-"], input=archive, cwd=work, check=True)
        scenario = work / "runner/session/turn.ts"
        script = scenario.read_text().replace('["Remember λ", "Repeat it", "Again?"]', compact(PROMPTS))
        start = script.index('      { type: "text-delta"')
        end = script.index("      StreamEvent.finish", start)
        script = script[:start] + '''      { type: "text-delta", id: "a", text: `café ${rows.length + 1} ` },
      { type: "text-delta", id: "a", text: "雪" },
      { type: "text-end", id: "a" },
''' + script[end:]
        script = script.replace("toBe(3)", "toBe(4)").replace("rows.push({ history,",
            "rows.push({ request: s.requests[rows.length], history,")
        scenario.write_text(script)
        capture = runpy.run_path(str(scenario.with_name("compare.py")))["capture"]
        out = work / "capture"
        out.mkdir()
        rows = capture(source, out)["rows"]
        assert len(rows) == len(PROMPTS)
        result = []
        for row in rows:
            messages = [dict(role=m["role"], content="".join(p["text"] for p in m["content"]))
                        for m in row["request"]["messages"]]
            publications = [json.loads(line)["publish"] for line in row["trace"].splitlines()
                            if "publish" in json.loads(line)]
            chunks = [(data["assistantMessageID"], data["delta"]) for event, data in publications
                      if event["type"] == "session.text.delta"]
            result.append((messages, chunks))
        return result


def check(worker, root, server, count, mode="text", oracle=None):
    server.posts = []
    server.mode = mode
    host = session_config(root, server, "text")
    host["watchStdin"] = True
    host["inboxID"] = "msg_history_1"
    host["assistantIDs"] = [f"msg_history_{2*i+2}" for i in range(count)]
    slots = [dict(inboxID=f"msg_history_{2*i+1}", created=f"1970-01-01T00:00:0{i}.000Z")
             for i in range(1, count)]
    if slots:
        host["nextPrompt"] = slots[0] if count == 2 else slots
    with subprocess.Popen([worker], stdin=-1, stdout=-1, stderr=-1, bufsize=0,
                          env={"HEME_SESSION": compact(host)}) as proc:
        try:
            assert exchange(proc, 1, "initialize", protocolVersion=1)[0]["result"]["protocolVersion"] == 1
            assert exchange(proc, 2, "session/new", cwd=root, mcpServers=[])[0]["result"]["sessionId"] == "ses_live"
            expected = []
            for i, text in enumerate([*PROMPTS, "extra"]):
                row, chunks = exchange(proc, i+3, "session/prompt", sessionId="ses_live",
                                       prompt=[dict(type="text", text=text)])
                if i == count or (mode == "reasoning" and i == 1):
                    assert row["error"]["code"] == -32602 and not chunks and len(server.posts) == i
                    break
                assert row.get("result", {}).get("stopReason") == "end_turn", row
                if mode == "reasoning":
                    assert chunks.pop(0)[1] == "synthetic thought"
                assert {key for key, _ in chunks} == {host["assistantIDs"][i]}
                reply = "".join(piece for _, piece in chunks)
                assert reply == (f"café {i+1} 雪" if mode == "ordered" else "café 雪")
                expected.append(dict(role="user", content=text))
                assert len(server.posts) == i+1
                path, headers, body = server.posts[i]
                assert path == "/v1/chat/completions" and "Authorization" not in headers
                messages = json.loads(body)["messages"]
                if i == 0:
                    system = messages[0]
                    assert system["role"] == "system"
                assert messages == [system, *expected], messages
                if oracle:
                    assert (messages[1:], chunks) == oracle[i]
                expected.append(dict(role="assistant", content=reply))
            out, err = proc.communicate(timeout=5)
            assert not out and not err and proc.returncode == 0
        finally:
            if proc.poll() is None:
                proc.kill()
    print(mode, len(server.posts), "POSTs, next prompt refused", flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) not in (2, 3):
        sys.exit("usage: python3 -B two_test.py WORKER [OPENCODE]")
    oracle = fork_turns(Path(sys.argv[2]).resolve()) if len(sys.argv) == 3 else None
    with tempfile.TemporaryDirectory() as root, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            worker = str(Path(sys.argv[1]).resolve())
            check(worker, root, server, 1)
            check(worker, root, server, 2)
            check(worker, root, server, 4, "ordered", oracle)
            if oracle:
                print("Four fork message sequences and ordered text publications matched")
            check(worker, root, server, 4, "reasoning")
        finally:
            server.shutdown()
