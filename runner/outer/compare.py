"""Run the pinned TestLLM scenarios and check Blood against their actual outputs."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RUNNER = "5a0bc47a94d505488716623694fca4e3c7c7ef72"
FORK = "1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac"
TURNS = "5b75f284d622fc70b12a3e6889317ff896b01575"
ORACLE = "d362cc39e9054618e461de89175671d80e6c054f"


def output(cwd, *cmd):
    return subprocess.check_output(cmd, cwd=cwd, text=True).removesuffix("\n")


def reference(core):
    source = (core / "test/session-runner.test.ts").read_text()
    source = 'import { SessionHistory } from "@opencode/core/session/history"\n' + source
    source += """
for (const at of [{_tag:"Fresh",forced:false},{_tag:"Fresh",forced:true},
                  {_tag:"Continue",step:2},{_tag:"BetweenTurns"}])
  for (const entering of [false,true])
    for (const scope of ["input","steer"])
      console.log("OUTER reach", SessionRunner.reach(at,entering,scope))
"""
    cases = {
        "forces a text response": 'console.log("OUTER plain",s.requests[1].messages.at(-1).content[0].text)',
        "allows structured_output": 'console.log("OUTER structured",s.requests[1].messages.at(-1).content[0].text)',
        "preserves a stale subagent": """
    for (const event of yield* recordedStepSettlementEvents(sessionID, assistantMessageID))
      if (event.type.includes(".failed.")) console.log("OUTER",event.type,JSON.stringify(event.data))
""",
    }
    for name, probe in cases.items():
        start = source.index('scenario("' + name)
        index = source.index("    yield* s.resume\n", start)
        before = ""
        if "stale" in name:
            before = '    console.log("OUTER rows", JSON.stringify(yield* SessionHistory.incompleteAssistants(s.db,sessionID)))\n'
        source = source[:index] + before + '    yield* s.resume\n    ' + probe + '\n' + source[index+len("    yield* s.resume\n"):]
    for name, key in [("caps empty stop", "empty"), ("caps output token", "length")]:
        cases[name] = None
        index = source.index('expect(yield* s.runPrompt("Keep going").pipe(Effect.flip))', source.index(name))
        source = source[:index] + f"""
    const failure = yield* s.runPrompt("Keep going").pipe(Effect.flip)
    console.log("OUTER {key}Error",JSON.stringify(failure.error))
    for (const m of yield* s.context) if (m.type === "synthetic") console.log("OUTER {key}",m.text)
    expect(failure)""" + source[index+len('expect(yield* s.runPrompt("Keep going").pipe(Effect.flip))'):]
    start = source.index('scenario("retries after a mid-stream rate limit')
    take = "yield* Queue.take(scheduled)"
    index = source.index(take, start)
    source = source[:index] + """
    console.log("OUTER retryID", yield* Queue.take(scheduled))
    const [row] = yield* s.db.select({ data: EventTable.data }).from(EventTable)
      .where(eq(EventTable.type, "session.retry.scheduled.1")).all().pipe(Effect.orDie)
    console.log("OUTER retry", JSON.stringify(row.data))
""" + source[index + len(take):]
    with tempfile.NamedTemporaryFile(mode="w", dir=core/"test", suffix=".test.ts") as test:
        test.write(source)
        test.flush()
        selected = [*cases, "retries a model call without consuming", "retries after a mid-stream rate limit",
                    "preserves a tool continuation and step allowance", "runs the idle hook after a move",
                    "stops a steer-scoped drain", "settles compaction and delivers a move"]
        data = output(core, "bun", "test", test.name, "-t", "|".join(selected))
    result = {"failed": []}
    for line in data.splitlines():
        if line.startswith("OUTER "):
            _, key, payload = line.split(" ", 2)
            if ".failed." in key:
                result["failed"].append(key)
            result.setdefault(key, []).append(payload)
    return result


def checks(ref):
    yield 'namespace runner.outer'
    yield 'test "TestLLM outer transitions" {'
    reaches = iter(ref["reach"])
    assert len(ref["reach"]) == 16
    for at in ("Fresh { forced: false }", "Fresh { forced: true }", "Continue { step: 2 }", "BetweenTurns"):
        for entering in ("false", "true"):
            for scope in ("Input", "Steer"):
                yield f'  assert reach(Position.{at}, {entering}, Promotable.{scope}) is .{next(reaches).title()}'
    for key, tool in [("plain", ""), ("structured", "structured_output")]:
        yield f'  assert lastStepPrompt(2, Option.Some(2), "{tool}") == r#"{ref[key][0]}"#'
    yield f'  let events = settleStaleToolCalls("ses_runner_test", r#"{ref["rows"][0]}"#)?'
    yield '  assert events.len() == 2'
    assert ref["failed"] == ["session.tool.failed.2", "session.step.failed.1"]
    for i, kind in enumerate(ref["failed"]):
        yield f'  assert events[{i}].kind == "{kind.rsplit(".", 1)[0]}"'
        yield f'  assert events[{i}].data == r#"{ref[kind][0]}"#'
    retry_input = {
        "sessionID": "ses_runner_test", "assistantMessageID": ref["retryID"][0],
        "agent": "build", "clock": 0, "model": {"id": "fake-model", "providerID": "fake"},
        "cost": [], "events": [{"type": "text-start", "id": "rate-limited-partial"},
                               {"type": "text-delta", "id": "rate-limited-partial", "text": "Partial"}],
        "streamFailure": {"_tag": "AI.Error", "reason": {"_tag": "RateLimit", "message": "Rate limited",
                                                          "retryAfterMs": 5000}},
        "retryPolicy": {"random": 0.5},
    }
    yield f'  let input = r#"{json.dumps(retry_input)}"#'
    yield '  let attempt = runner.attempt(input)?'
    yield '  let publications = Vec.new<runner.Publication>()'
    yield '  assert wait(mut publications, input, attempt.outcome, WaitClock { scheduled: 0, afterPublish: 0 })? == 5000'
    yield f'  assert publications[0].data == r#"{ref["retry"][0]}"#'
    yield '  let state = testState(Position.Fresh { forced: true })?'
    for key, tag, row in [("empty", "EmptyResponse", "EmptyStop"), ("length", "OutputLimit", "Length")]:
        raw = '{"needsContinuation":false,"_tag":"OutputLimit"}' if tag == "OutputLimit" else '{"_tag":"EmptyResponse"}'
        assert len(ref[key]) == 2
        if key == "length":
            assert ref["lengthError"][0] == ref["lengthError"][1]
        for i in range(3):
            rows = ", ".join(["Recent." + row] * (i + 1))
            variant = "Synthetic" if i < 2 else "StepFailed"
            expected = ref[key][i] if i < 2 else ref[key+"Error"][0]
            yield f'  if runStep(mut state, r#"{raw}"#, "", [{rows}])? is .{variant}(value) {{'
            yield f'    assert value == r#"{expected}"#'
            yield '  } else { assert false }'
    yield '}'


def terminal(case):
    path = f"{ORACLE}:compatibility/opencode/{case}/trace.jsonl"
    line = output(HERE, "git", "show", path).splitlines()[-1]
    field, = json.loads(line)
    assert field in ("outcome", "failure")
    prefix = '{"' + field + '":'
    assert line.startswith(prefix) and line.endswith("}")
    return field, line[len(prefix):-1]


def recorded():
    for case in ("read", "edit", "test", "stop", "last", "denied"):
        path = f"{ORACLE}:compatibility/opencode/{case}"
        tape = json.loads(output(HERE, "git", "show", path + "/input.json"))
        field, payload = terminal(case)
        yield f'test "recorded {case}" {{'
        yield '  let state = testState(Position.Fresh { forced: true })?'
        if field == "failure":
            assert json.loads(payload)["reasons"][0]["fiberId"] == tape["fiberId"]
            yield f'  let raw = r#"{payload}"#'
            yield '  if runStep(mut state, "", raw, [])? is .Failed(cause) { assert cause == raw } else { assert false }'
        else:
            assert tape["lastStep"] == (case == "last")
            yield f'  assert runStep(mut state, r#"{payload}"#, "", [])? is .Finished'
            at = "Continue" if case in ("read", "edit", "test") else "BetweenTurns"
            yield f'  assert state.at is .{at}'
        yield '}'


def turns():
    for flow, names in [("approved", ["read", "edit", "test", "stop"]), ("rejected", ["denied"])]:
        trace = subprocess.check_output(
            ["git", "show", f"{TURNS}:compatibility/opencode/{flow}.jsonl"], cwd=HERE
        ).decode("utf-8")
        rows = [json.loads(line) for line in trace.splitlines()]
        count = sum("request" in row for row in rows)
        assert count == len(names)
        success = rows[-1]["exit"]["_tag"] == "Success"
        yield f'test "recorded drain {flow}" {{'
        yield '  let pending = Pending.Promote { steer: true }'
        yield '  let empty = Boundary { pending: Pending.Empty, promoted: Option.Some(0), inputAfterIdle: false }'
        yield '  let boundaries = [Boundary { pending, promoted: Option.Some(1), inputAfterIdle: false },'
        for _ in range(count - 1 + int(success)):
            yield '    empty,'
        yield '  ]'
        yield '  let attempts = Vec.new<Tape>()'
        # Mirror the test fixture inputs before replay. Compare untouched JSONL output spans.
        for index, name in enumerate(names, start=2):
            tape = json.loads(output(HERE, "git", "show", f"{ORACLE}:compatibility/opencode/{name}/input.json"))
            tape.update(sessionID="ses_runner_test", assistantMessageID=f"msg_turn_{index}",
                        model={"id": "fake-model", "providerID": "fake"}, clock=0)
            if "toolResult" in tape:
                tape["toolResult"]["metadata"] = {"truncated": False}
            yield f'  attempts.push(Tape {{ input: r#"{json.dumps(tape)}"# }})'
        yield '  let replay = drain(Position.Fresh { forced: false }, Promotable.Input, pending, boundaries, attempts)?'
        yield f'  assert replay.decisions.len() == {count}'
        active = False
        expected = []
        for line in trace.splitlines(keepends=True):
            row = json.loads(line)
            if "publish" not in row:
                continue
            kind = row["publish"][0]["type"]
            if kind == "session.step.started":
                assert not active
                active = True
            if active:
                expected.append(line)
            if kind in ("session.step.ended", "session.step.failed"):
                assert active
                active = False
        assert not active and expected
        yield f'  assert replay.events.len() == {len(expected)}'
        yield '  let encoded = runner.jsonl(runner.Attempt { events: move replay.events })'
        yield '  assert encoded.starts_with(r#"' + "".join(expected) + '"#)'
        if success:
            yield '  if replay.exit is .Done(result) { assert result is .Complete } else { assert false }'
        else:
            yield '  assert replay.exit is .Failed'
        yield '}'


if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    assert output(root, "git", "rev-parse", "HEAD") == FORK
    assert not output(root, "git", "status", "--porcelain")
    assert output(root, "bun", "--version") == "1.4.4"
    assert (root/"LICENSE").read_bytes() == (HERE/"LICENSE.opencode").read_bytes()
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as work:
        package = Path(work)
        os.environ["HOME"] = work
        os.environ["TMPDIR"] = work
        ref = reference(root/"packages/core")
        archive = subprocess.check_output(["git", "archive", RUNNER, "runner"], cwd=HERE.parent.parent)
        subprocess.run(["tar", "-xf", "-", "--strip-components=1"], cwd=package, input=archive, check=True)
        (package/"outer").mkdir()
        for src in HERE.glob("*.blood"):
            shutil.copy(src, package/"outer")

        (package/"outer/reference_test.blood").write_text("\n".join([*checks(ref), *recorded(), *turns()]) + "\n")
        for cmd in (["check"], ["test", "--engine", "vm"], ["test", "--engine", "native"]):
            subprocess.run(["blood", *cmd], cwd=package, check=True)
