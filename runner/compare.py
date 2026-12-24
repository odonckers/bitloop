"""Compare complete JSONL bytes against an exported, pinned reference tree."""
import argparse
import json
from pathlib import Path
import subprocess


def compare(binary, case):
    expected = (case / "trace.jsonl").read_bytes()
    result = subprocess.run([binary], input=(case / "input.json").read_bytes(),
                            capture_output=True, check=True, timeout=10)
    actual = result.stdout
    if actual != expected:
        pos = next((i for i, (a, b) in enumerate(zip(actual, expected)) if a != b),
                   min(len(actual), len(expected)))
        raise SystemExit(f"{case.name} differs at byte {pos}\n"
                         f"expected {expected[pos:pos + 100]!r}\n"
                         f"received {actual[pos:pos + 100]!r}")
    print(f"{case.name} matched {len(actual)} bytes")


def compare_publications(binary, reference, flow, steps):
    # Mirror the session fixture's ID allocator, Effect test clock, model ref
    # and ToolOutput.truncate result. Never take inputs from expected bytes.
    rows = (reference / f"{flow}.jsonl").read_bytes().splitlines(keepends=True)
    spans = []
    active = None
    for row in rows:
        payload = json.loads(row)
        if "publish" not in payload:
            continue
        kind = payload["publish"][0]["type"]
        if kind == "session.step.started":
            if active is not None:
                raise ValueError("overlapping attempt spans")
            active = []
        if active is not None:
            active.append(row)
            if kind in ("session.step.ended", "session.step.failed"):
                spans.append(b"".join(active))
                active = None
    if active is not None or len(steps) != len(spans):
        raise ValueError(f"incomplete {flow} reference")
    for index, (name, expected) in enumerate(zip(steps, spans), start=2):
        tape = json.loads((reference / name / "input.json").read_bytes())
        tape.update(sessionID="ses_runner_test", assistantMessageID=f"msg_turn_{index}",
                    model={"id": "fake-model", "providerID": "fake"}, clock=0)
        if "toolResult" in tape:
            tape["toolResult"]["metadata"] = {"truncated": False}
        result = subprocess.run([binary], input=json.dumps(tape).encode(), check=True,
                                capture_output=True, timeout=10)
        *publications, terminal = result.stdout.splitlines(keepends=True)
        if not ({"outcome", "failure"} & json.loads(terminal).keys()):
            raise ValueError("missing attempt exit")
        # The outer runPrompt exit belongs to a different Effect fiber.
        if b"".join(publications) != expected:
            raise SystemExit(f"{flow}/{name} publication bytes differ")
        print(f"{flow}/{name} matched {len(expected)} publication bytes")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binary", type=Path)
    parser.add_argument("reference", type=Path)
    args = parser.parse_args()
    for name in ("read", "edit", "test", "stop", "denied", "last"):
        compare(args.binary.resolve(), args.reference / name)
    compare_publications(args.binary.resolve(), args.reference, "approved",
                         ("read", "edit", "test", "stop"))
    compare_publications(args.binary.resolve(), args.reference, "rejected", ("denied",))
