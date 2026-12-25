"""Run the fork twice, using the second run only for independent host observations."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "outer"))
from session_compare import FORK, export, extra_case, output, probe


def compact(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def drive(binary, oracle, observed, flow, names):
    obs = json.loads((observed / f"{flow}.jsonl").read_bytes())
    context = obs["context"]
    model = context["model"]
    settings = dict(session=dict(id="ses_runner_test", projectID="global"), agent="build",
                    model=dict(model=model, ref=dict(id=model["id"], providerID=model["provider"]),
                               capabilities=dict(tools=True, input=["text"], output=["text"]),
                               cost=[], limit=dict(context=0, output=context["maxTokens"])),
                    tools=dict(definitions=context["tools"]))
    instructions = context["system"][-1]["metadata"]["experimental"]["instructions"]
    tapes = [json.loads((oracle / name / "input.json").read_bytes()) for name in names]
    text = tapes[0]["messages"][0]["content"][0]["text"]
    lines = []
    for index, tape in enumerate(tapes):
        lines.append(f"msg_turn_{index+2}")
        lines.append(obs.get("events", {}).get(str(index), ""))
        lines.extend(map(compact, tape["events"]))
        lines.append("")
        if "decision" in tape:
            effect = dict(decision=tape["decision"])
            if "toolResult" in tape:
                effect.update(toolResult=tape["toolResult"])
            else:
                effect.update(owner=obs["owner"], interruptor=obs["interruptor"])
            lines.append(compact(effect))
    argv = [binary, compact(settings), text, compact(obs["delta"]), compact(instructions)]
    result = subprocess.run(argv, input=("\n".join(lines)+"\n").encode(), stdout=subprocess.PIPE, timeout=30)
    actual = result.stdout
    expected = (oracle / f"{flow}.jsonl").read_bytes()
    if actual != expected:
        pos = next((i for i, (a,b) in enumerate(zip(actual, expected)) if a != b), min(len(actual), len(expected)))
        raise ValueError(f"{flow} byte {pos}: {actual[pos:pos+120]!r} != {expected[pos:pos+120]!r}")
    result.check_returncode()
    print(f"{flow} matched {len(names)} requests, {len(actual.splitlines())} lines, {len(actual)} bytes", flush=True)


def verify(source, work):
    assert output(source, "git", "rev-parse", "HEAD") == FORK
    assert not output(source, "git", "status", "--porcelain")
    assert (source / "LICENSE").read_bytes() == (HERE.parent / "LICENSE.opencode").read_bytes()
    os.environ.update(HOME=str(work), TMPDIR=str(work))
    # Same fixture tree as the original capture, including in a shallow clone.
    tree = output(HERE, "git", "rev-parse", "HEAD:compatibility/opencode")
    assert tree == "74eb3452a19b1021e9c1a4de6151cbc8b90de13a"
    export(work, "HEAD", "compatibility/opencode")
    oracle = work / "compatibility/opencode"
    package = work / "runner"
    export(work, "HEAD", "runner")
    (package / "runtime/driver.blood.in").rename(package / "runtime/driver.blood")
    binary = work / "live"
    subprocess.run(["blood", "build", "runner.runtime.main", "-o", binary], cwd=package, check=True)
    actual = work / "fresh"
    subprocess.run(["bash", oracle / "capture.sh", source, actual], check=True)
    observations = work / "probe"
    separate = work / "independent"
    shutil.copytree(oracle, separate)
    probe(separate, source, observations)
    drive(binary, actual, observations, "approved", ["read", "edit", "test", "stop"])
    drive(binary, actual, observations, "rejected", ["denied"])
    # Observe IDs in the independent run. Never pass expected trace rows to Blood.
    turn = oracle / "turn.ts"
    turn.write_text(turn.read_text().replace("const result = publish(definition, data, options)", """
      const result = publish(definition, data, options)
      if (type === "session.synthetic" && typeof obs !== "undefined") {
        return result.pipe(Effect.tap(() => Effect.sync(() => {
          obs.events ??= {}
          obs.events[message - 1] = "evt_turn_" + event
        })))
      }
    """))
    cases = [("mixed", ["read", "denied"])]
    for mode in ("length", "empty"):
        names = []
        for n in range(3):
            name = mode + str(n)
            names.append(name)
            path = oracle / name / "input.json"
            path.parent.mkdir()
            tape = json.loads((oracle / "stop/input.json").read_bytes())
            if mode == "length":
                tape["events"][-1]["reason"] = "length"
            else:
                tape["events"] = [dict(type="finish", reason="stop")]
            path.write_text(compact(tape))
        cases.extend([(mode, [names[0], "stop"]), (mode+"max", names)])
    cases.append(("reasoning", ["stop"]))
    for flow, names in cases:
        if flow == "reasoning":
            path = oracle / "stop/input.json"
            tape = json.loads(path.read_bytes())
            tape["messages"][0]["content"][0]["text"] = 'A fresh prompt\n"雪" 🌊'
            path.write_text(compact(tape))
        expected, observed = extra_case(oracle, source, work, flow, names)
        drive(binary, expected, observed, flow, names)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 2:
        sys.exit("usage: python3 -B compare.py OPENCODE")
    with tempfile.TemporaryDirectory() as directory:
        verify(Path(sys.argv[1]).resolve(), Path(directory))
