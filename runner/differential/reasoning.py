"""Exercise the full-session serializer with one reasoning fragment."""

import json
import subprocess
import sys


def compare_session(binary, source, target, env, empty, equal):
    # Use the real session fixture, changing only its choice of response tapes.
    turn = target / "turn.ts"
    original = turn.read_text()
    selector = 'const names = FLOW === "approved" ? ["read", "edit", "test", "stop"] : ["denied"]'
    if original.count(selector) != 1:
        raise ValueError("unexpected fixture selector")
    turn.write_text(original.replace(selector, 'const names = ["stop"]'))
    core = source / "packages/core"
    work = target.parents[1]
    subprocess.run([sys.executable, target / "fixture.py", work], env=env, cwd=core, check=True)

    def execute(label, tape):
        out = work / label
        (out / "stop").mkdir(parents=True)
        (out / "stop/input.json").write_text(json.dumps(tape))
        subprocess.run(["bun", "test", "--timeout", "30000", target / "test/turn.test.ts"],
                       env=dict(env, OUT=str(out), REPO=str(empty), FLOW="approved"),
                       cwd=core, check=True, timeout=60)
        return (out / "approved.jsonl").read_bytes()

    def line(row):
        return json.dumps(row, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"

    tape = json.loads((target / "stop/input.json").read_bytes())
    tape["messages"][0]["content"][0]["text"] = "Independent settings probe"
    probe = [json.loads(row) for row in execute("probe", tape).splitlines()]
    request, = [r["request"] for r in probe if "request" in r]
    delta, = [r["publish"][1]["delta"] for r in probe if
              "publish" in r and r["publish"][0]["type"] == "session.instructions.updated"]
    context = {k: request[k] for k in ("model", "system", "tools", "maxTokens", "http", "affinity")}

    text = "Inspect value.js once. Report “λ” or ask before editing.\n"
    tape["messages"][0]["content"][0]["text"] = text
    for event in tape["events"]:
        if event["type"] == "text-delta":
            event["text"] = "λ" + event["text"]
        if event["type"] == "finish":
            event["usage"].update(outputTokens=9, reasoningTokens=1)
    tape["events"][:0] = [
        {"type": "reasoning-start", "id": "r"},
        {"type": "reasoning-delta", "id": "r", "text": "Synthetic test."},
        {"type": "reasoning-end", "id": "r"},
    ]
    response = dict(tape, sessionID="ses_runner_test", assistantMessageID="msg_turn_2",
                    model={"id": "fake-model", "providerID": "fake"}, clock=0)
    del response["messages"]
    with subprocess.Popen([binary], cwd=empty, env={}, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as p:
        try:
            p.stdin.write(line(dict(text=text, context=context, delta=delta)))
            p.stdin.flush()
            prefix = bytearray()
            for row in p.stdout:
                prefix.extend(row)
                if "request" in json.loads(row):
                    break
            rest, _ = p.communicate(line({"tape": response}), timeout=10)
            if p.returncode:
                raise ValueError(f"session exited {p.returncode}")
        finally:
            if p.poll() is None:
                p.kill()
    # The target oracle run starts only after the native process exits.
    equal("reasoning session", bytes(prefix) + rest, execute("oracle", tape))
