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
        events = []
        requests = []
        waiting = {}
        next_id = 2
        titles = ["value.js", "value.js", "bun test.js"]
        settled = False

        def submit(cmd, expected):
            nonlocal next_id
            command(sock, thread, cmd, next_id)
            waiting[next_id] = expected
            next_id += 1

        def choose(request_id, option):
            return dict(type="answer_request", request=request_id, answer=dict(kind="choose", option=option))

        while not settled or waiting:
            if pending:
                request, turn, details = pending
                pending = None
                stage = len(requests)
                assert details["summary"] == titles[stage], details
                assert [option["id"] for option in details["options"]] == ["once", "reject"]
                assert request not in requests
                requests.append(request)
                if stage:
                    submit(choose(requests[stage - 1], "reject"), "rejected")
                if stage == 1 and action == "loss":
                    lose_worker(project)
                elif stage == 1 and action == "cancel":
                    submit(dict(type="interrupt", turn=turn), "accepted")
                else:
                    reject = action == ["read", "edit", "test"][stage]
                    submit(choose(request, "reject" if reject else "once"), "accepted")
            frame = receive(sock)
            if frame["type"] == "response":
                assert frame["body"]["result"] == waiting.pop(frame["id"]), frame
            elif frame["type"] == "event":
                assert frame["previous"] == sequence
                sequence = frame["sequence"]
                event = frame["body"]["event"]
                events.append(event)
                if event["type"] == "request_opened":
                    pending = event["request"], event["turn"], event["details"]
                if event["type"] == "turn_settled":
                    settled = True
            else:
                raise AssertionError(frame)
        resolutions = [e for e in events if e["type"] == "request_resolved"]
        assert [e["request"] for e in resolutions] == requests
        assert len(requests) == {"once": 3, "read": 1, "edit": 2, "test": 3, "cancel": 2, "loss": 2}[action]
        outcome, = [e["outcome"]["kind"] for e in events if e["type"] == "turn_finishing"]
        expected = {"once": "completed", "loss": "failed"}.get(action, "interrupted")
        assert outcome == expected, events
        for index, event in enumerate(resolutions):
            resolution = event["resolution"]
            if index == 1 and action in ("cancel", "loss"):
                assert resolution["kind"] == "expired", resolution
            else:
                reject = action == ["read", "edit", "test"][index]
                option = "reject" if reject else "once"
                assert resolution == dict(kind="answered", answer=dict(kind="choose", option=option)), resolution
        closed = [e["outcome"] for e in events if e["type"] == "item_closed"]
        successes = [item for item in closed if item["status"] == "completed" and not item.get("result", {}).get("is_error")]
        assert len(successes) == len(requests) - int(action != "once"), events
        if action == "once":
            usage, = [e["usage"] for e in events if e["type"] == "usage_recorded"]
            assert usage == dict(input_tokens=40, cache_read_tokens=12, cache_write_tokens=8, output_tokens=16), usage
            assert "Tests passed." in json.dumps(events)
        submit(choose(requests[-1], "reject" if action == "once" else "once"), "rejected")
        late = receive(sock)
        assert late["body"]["result"] == waiting.pop(late["id"]), late
        print(action, len(requests), "requests", outcome, "late answers rejected")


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
        for case in ("once", "read", "edit", "test", "cancel", "loss"):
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
