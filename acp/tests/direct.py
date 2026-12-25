"""Drive the supervised binary over its real stdin/stdout."""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


model = {"id": "local", "providerID": "local"}
settings = {
    "session": {"id": "ses_live", "projectID": "p"},
    "agent": "build",
    "model": {
        "model": {
            "kind": "language", "id": "local", "provider": "local",
            "api": {"name": "chat-completions", "kind": "language",
                    "baseURL": "http://127.0.0.1:9009/v1", "metadataKey": "openai", "nativeKeys": []},
            "auth": {"type": "none"},
        },
        "ref": model, "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
        "cost": [], "limit": {"context": 4096, "output": 512},
    },
    "system": [],
}
config = {
    "cwd": "/project", "inboxID": "msg_u", "created": "1970-01-01T00:00:00.000Z",
    "delta": {}, "settings": settings,
}


def request(key, method, **params):
    return (encode(dict(jsonrpc="2.0", id=key, method=method, params=params)) + "\n").encode()


init = request("start", "initialize", protocolVersion=1)
opened = request(2, "session/new", cwd="/project", mcpServers=[])
prompt = request(3, "session/prompt", sessionId="ses_live", prompt=[
    {"type": "text", "text": "intro"}, {"type": "text", "text": '雪\n"quoted"'}])


def run(data, mode="", status=0):
    result = subprocess.run([sys.argv[1]], input=data, capture_output=True,
                            env={"HEME_SESSION": encode(config), "MODE": mode}, timeout=10)
    assert result.returncode == status and not result.stderr, result
    return result.stdout


hello = b'{"jsonrpc":"2.0","id":"start","result":{"protocolVersion":1,"agentCapabilities":{}}}\n'
ready = hello + b'{"jsonrpc":"2.0","id":2,"result":{"sessionId":"ses_live"}}\n'
assert run(init) == hello
assert run(init + opened) == ready
assert run(init + opened + prompt, "interrupt") == ready + (
    b'{"jsonrpc":"2.0","id":3,"result":{"stopReason":"cancelled","_meta":{}}}\n')
assert run(init + opened + prompt) == ready + (
    b'{"jsonrpc":"2.0","method":"session/update","params":{"sessionId":"ses_live","update":'
    b'{"sessionUpdate":"agent_message_chunk","messageId":"msg_0","content":{"type":"text","text":"answer"}}}}\n'
    b'{"jsonrpc":"2.0","id":3,"result":{"stopReason":"end_turn","usage":'
    b'{"inputTokens":0,"outputTokens":0,"totalTokens":0},"_meta":{}}}\n')
for bad in (init[:-1], b"\xff\n", b"{}\n", b"x" * 4194305 + b"\n"):
    assert run(bad, status=1) == b""
for bad in (prompt.replace(b"ses_live", b"ses_old"), prompt.replace(b'"text":"intro"', b'"text":42'),
            prompt.replace(b'"type":"text"', b'"type":"image"')):
    output = run(init + opened + bad)
    assert output.startswith(ready) and b"-32602" in output and b"session/update" not in output


def reply(option, key="per_1"):
    return (encode(dict(jsonrpc="2.0", id=key, result=dict(
        outcome=dict(outcome="selected", optionId=option)))) + "\n").encode()


cases = ["/", "/ hello", "/\tname", "  /\nname", "/\u3000hello", "/\ufeffname",
         "/name", "  /name arg", "\ufeff/name", "/\u0085name", "//", "a/b"]
oracle = Path(__file__).with_name("oracle.mjs").read_bytes()
cli = Path(sys.argv[2], "packages/cli")
rows = subprocess.check_output(["bun", "--no-install", "run", "-"], cwd=cli, input=oracle,
                               env={**os.environ, "SLASH_CASES": encode(cases)}, timeout=30)
for text, row in zip(cases, rows.splitlines(), strict=True):
    original, command = json.loads(row)
    assert original == text
    frame = request(3, "session/prompt", sessionId="ses_live", prompt=[dict(type="text", text=text)])
    output = run(init + opened + frame)
    assert (b'"code":-32602' in output if command else b'"stopReason":"end_turn"' in output), (text, output)

with tempfile.TemporaryDirectory() as root:
    config["cwd"] = root
    note = Path(root, "note.txt")
    note.write_text("one\n")
    prefix = init + request(2, "session/new", cwd=root, mcpServers=[]) + prompt
    expected = subprocess.check_output(
        ["bun", "--no-install", "run", "-"], cwd=Path(sys.argv[2], "packages/cli"),
        input=Path(__file__).with_name("oracle.mjs").read_bytes(), env={**os.environ, "PROJECT": root},
        timeout=30)
    assert len(expected.splitlines()) == 6
    saved = subprocess.check_output(
        ["bun", "--no-install", "run", "-"], cwd=Path(sys.argv[2], "packages/cli"),
        input=Path(__file__).with_name("oracle.mjs").read_bytes(),
        env={**os.environ, "PROJECT": root, "OFFER_SAVE": "yes"}, timeout=30)
    always = b'{"optionId":"always","kind":"allow_always","name":"Always allow"},'
    assert saved.count(always) == 1 and always not in expected
    assert saved == expected.replace(b'{"optionId":"reject"', always + b'{"optionId":"reject"')
    for decision in (reply("reject"), reply("always"),
                     b'{"jsonrpc":"2.0","method":"session/cancel","params":{"sessionId":"ses_live"}}\n'):
        output = run(prefix + decision, "read")
        assert output.count(b"session/request_permission") == 1
        assert b'"cancelled"' in output and b'"failed"' in output and b"1: one" not in output
    for invalid in (b"", reply("once", "stale"), reply("once").replace(b'"id":', b'"id":"per_1","id":')):
        output = run(prefix + invalid, "read", 1)
        assert b"-32603" in output and b"1: one" not in output

    for terminate in (True, False):
        with subprocess.Popen([sys.argv[1]], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env={"HEME_SESSION": encode(config), "MODE": "read"}) as proc:
            proc.stdin.write(prefix)
            proc.stdin.flush()
            first = b"".join(proc.stdout.readline() for _ in range(5))
            assert first == ready + b"".join(expected.splitlines(keepends=True)[:3]), first
            if terminate:
                proc.terminate()
                assert proc.wait(timeout=5) < 0
                assert not proc.stdout.read()
            else:
                rest, errors = proc.communicate(reply("once"), timeout=10)
                assert proc.returncode == 0 and not errors, errors
                assert first + rest == ready + expected, (first + rest, ready + expected)
    assert note.read_text() == "one\n"
    note.write_text("Permission.CancelledError\n")
    marker = subprocess.check_output(["bun", "--no-install", "run", "-"], cwd=cli, input=oracle,
                                     env={**os.environ, "PROJECT": root}, timeout=30)
    assert b"1: Permission.CancelledError" in marker and b'"stopReason":"end_turn"' in marker
    assert run(prefix + reply("once"), "read") == ready + marker
    print(f"{len(cases)} fork slash cases and {len(marker)} marker bytes matched")
    print(f"ACP passed, {len(expected)} raw bytes from the OpenCode projection matched")
