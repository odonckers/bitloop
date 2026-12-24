"""Linux integration test with disposable botd state and exact-thread Wire attachment."""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import uuid

botd, work = (Path(arg).resolve() for arg in sys.argv[1:])
worker = work / "heme-acp"
prompt = json.loads((work / "compatibility/opencode/read/input.json").read_bytes())["messages"][0]["content"][0]["text"]


def send(sock, **fields):
    data = json.dumps(fields).encode()
    sock.sendall(struct.pack(">I", len(data)) + data)


def receive(sock):
    length, = struct.unpack(">I", sock.recv(4, socket.MSG_WAITALL))
    assert 0 < length <= 16777216
    return json.loads(sock.recv(length, socket.MSG_WAITALL))


def lose_worker(project):
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if not (proc / "cwd").samefile(project):
                continue
            fd = os.pidfd_open(int(proc.name))
            try:
                if (proc / "exe").samefile(worker) and (proc / "cwd").samefile(project):
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                    return
            finally:
                os.close(fd)
        except (FileNotFoundError, ProcessLookupError, PermissionError):
            continue
    raise AssertionError("no supervised worker in test project")


def command(sock, thread, cmd, number):
    send(sock, type="request", id=number, body=dict(method="thread_command", thread=thread,
         command_id=str(uuid.uuid4()), command=cmd))


def exercise(root, env, address, action):
    project = root / action
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, env=env, check=True)
    thread = subprocess.check_output(
        [botd, "new", "--project", project, "--model", "heme/default", prompt],
        cwd=project, env=env, timeout=15, text=True).strip()
    assert str(uuid.UUID(thread)) == thread
    print(action, "attach --thread", thread, flush=True)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.settimeout(12)
        sock.connect(str(address))
        send(sock, type="hello", protocol=1, client="heme-acp-lab")
        assert receive(sock)["role"] == "operator"
        send(sock, type="request", id=1, body=dict(method="subscribe", subscription=1,
             target=dict(kind="thread", thread=thread)))
        pending = None
        subscribed = False
        sequence = None
        while not pending or not subscribed:
            frame = receive(sock)
            if frame["type"] == "response":
                assert frame["body"]["kind"] == "subscribed"
                subscribed = True
            elif frame["type"] == "snapshot":
                sequence = frame["sequence"]
                stream = frame["body"]["stream"]
                assert stream["id"] == thread
                for item in stream["thread"]["requests"]:
                    if item["resolution"] is None:
                        pending = item["id"], item["turn"], item["details"]
            elif frame["type"] == "event":
                assert frame["previous"] == sequence
                sequence = frame["sequence"]
                event = frame["body"]["event"]
                if event["type"] == "request_opened":
                    pending = event["request"], event["turn"], event["details"]
                assert event["type"] != "turn_settled", event
            else:
                raise AssertionError(frame)
        request, turn, details = pending
        assert details["summary"] == "value.js", details
        assert [option["id"] for option in details["options"]] == ["once", "reject"]
        answer = dict(type="answer_request", request=request, answer=dict(kind="choose", option="once"))
        if action == "loss":
            lose_worker(project)
        elif action == "cancel":
            command(sock, thread, dict(type="interrupt", turn=turn), 2)
        else:
            answer["answer"]["option"] = action
            command(sock, thread, answer, 2)

        events = []
        accepted = action == "loss"
        settled = False
        while not settled or not accepted:
            frame = receive(sock)
            if frame["type"] == "response":
                assert frame["body"]["result"] == "accepted", frame
                accepted = True
            elif frame["type"] == "event":
                assert frame["previous"] == sequence
                sequence = frame["sequence"]
                event = frame["body"]["event"]
                events.append(event)
                settled = event["type"] == "turn_settled"
            else:
                raise AssertionError(frame)
        resolution, = [e["resolution"] for e in events if e["type"] == "request_resolved"]
        outcome, = [e["outcome"]["kind"] for e in events if e["type"] == "turn_finishing"]
        assert outcome == {"once": "completed", "reject": "interrupted",
                           "cancel": "interrupted", "loss": "failed"}[action], events
        if action in ("once", "reject"):
            assert resolution == dict(kind="answered", answer=answer["answer"]), resolution
        else:
            assert resolution["kind"] == "expired", resolution
        tools = [e["outcome"].get("result", {}) for e in events if e["type"] == "item_closed"]
        if action == "once":
            assert tools == [dict(kind="tool", output={}, is_error=False)], events
        else:
            assert not any(t.get("is_error") is False for t in tools), events
        answer["answer"]["option"] = "reject" if action == "once" else "once"
        command(sock, thread, answer, 3)
        late = receive(sock)
        assert late["id"] == 3 and late["body"]["result"] == "rejected", late
        print(action, resolution["kind"], outcome, "late answer rejected")


@contextmanager
def serve(root, env, address):
    with (root / "daemon.log").open("wb") as log:
        daemon = subprocess.Popen([botd, "serve"], env=env, cwd=root, stdout=log, stderr=log)
        try:
            for _ in range(200):
                if address.is_socket():
                    break
                assert daemon.poll() is None, (root / "daemon.log").read_text()
                time.sleep(0.05)
            assert address.is_socket()
            yield
        finally:
            daemon.terminate()
            daemon.wait(timeout=15)


with tempfile.TemporaryDirectory(dir=work) as tmp:
    root = Path(tmp)
    env = dict(PATH="/usr/bin:/bin", HOME=tmp, GIT_CONFIG_NOSYSTEM="1")
    if shutil.which("initdb"):
        env["PATH"] = str(Path(shutil.which("initdb")).parent) + ":" + env["PATH"]
    if "LD_LIBRARY_PATH" in os.environ:
        env["LD_LIBRARY_PATH"] = os.environ["LD_LIBRARY_PATH"]
    for name in ("CONFIG_HOME", "DATA_HOME", "STATE_HOME", "CACHE_HOME", "RUNTIME_DIR"):
        path = root / name
        path.mkdir(mode=0o700)
        env["XDG_" + name] = str(path)
    config = root / "CONFIG_HOME/botd"
    config.mkdir()
    (config / "config.toml").write_text(
        '[threads]\npermission_mode = "approval_required"\n[profiles.heme]\nharness = "acp"\nbinary = '
        + json.dumps(str(worker)) + "\n")
    address = root / "RUNTIME_DIR/botd/server.sock"
    with serve(root, env, address):
        for case in ("once", "reject", "cancel", "loss"):
            exercise(root, env, address, case)

    # Reopen the same disposable store with the released botd-loop harness.
    # Registration probes are passive. Never start a provider turn here.
    (config / "config.toml").write_text(
        '[providers.offline]\napi = "openai"\nbase_url = "http://127.0.0.1:1/v1"\n'
        '[profiles.fallback]\nharness = "botd"\nprovider = "offline"\n')
    with serve(root, env, address):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.settimeout(10)
            sock.connect(str(address))
            send(sock, type="hello", protocol=1, client="heme-rollback")
            assert receive(sock)["role"] == "operator"
            send(sock, type="request", id=1, body=dict(method="describe_server"))
            profiles = [p["profile"] for p in receive(sock)["body"]["profiles"]]
            assert "fallback" in profiles and "heme" not in profiles and "codex" not in profiles, profiles
            print("Rust fallback registered, ACP profile absent, native Codex unavailable")
