"""Stage an isolated Blood workspace from immutable Heme artifacts."""
from pathlib import Path
import json
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
work = Path(sys.argv[1]).resolve()
work.mkdir()
runner = "bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2"
reference = "5b75f284d622fc70b12a3e6889317ff896b01575"
for pin, path in [(runner, "runner"), (reference, "compatibility/opencode")]:
    data = subprocess.check_output(["git", "archive", pin, path], cwd=root)
    subprocess.run(["tar", "xf", "-"], cwd=work, input=data, check=True)
(work / "workspace.blood").write_text('Workspace { members: ["runner", "acp"] }\n')
adapter = work / "acp"
adapter.mkdir()
for path in here.glob("*.blood"):
    shutil.copyfile(path, adapter / path.name)

tape = json.loads((work / "compatibility/opencode/read/input.json").read_bytes())
prompt = tape["messages"][0]["content"][0]["text"]
request = tape.pop("decision")["id"]
del tape["toolResult"]
events = tape.pop("events")
compact = json.dumps(tape, separators=(",", ":"))
def raw(value):
    assert '"#' not in value
    return 'r#"' + value + '"#'

with (adapter / "fixture.blood").open("w") as out:
    print("namespace runner.acp", file=out)
    for name, value in [("fixture", compact), ("fixture_prompt", prompt), ("request_id", request)]:
        print('fn ' + name + '() -> str { r#"' + value + '"# }', file=out)
    print("fn recorded_events() -> Vec<str> { [", file=out)
    for event in events:
        print("  " + raw(json.dumps(event, separators=(",", ":"))) + ",", file=out)
    print("] }", file=out)
