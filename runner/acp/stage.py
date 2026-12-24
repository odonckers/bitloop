"""Stage immutable inputs separately from the oracle and the test worker."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
work = Path(sys.argv[1]).resolve()
work.mkdir(mode=0o700)
runner = "df0d08de5ab56141bf4311ef41b9904bd2d1bf16"
reference = "5b75f284d622fc70b12a3e6889317ff896b01575"
for pin, paths in [(runner, ["runner", ":(exclude)runner/acp"]),
                   (reference, ["compatibility/opencode"])]:
    data = subprocess.check_output(["git", "archive", pin, *paths], cwd=root)
    subprocess.run(["tar", "xf", "-"], cwd=work, input=data, check=True)
(work / "workspace.blood").write_text('Workspace { members: ["runner", "acp"] }\n')
adapter = work / "acp"
adapter.mkdir()
for path in here.glob("*.blood"):
    shutil.copyfile(path, adapter / path.name)

# Only model stimuli and the corresponding fixture permission IDs cross here.
reference_dir = work / "compatibility/opencode"
stimuli = []
requests = {}
for name in ("read", "edit", "test", "stop"):
    tape = json.loads((reference_dir / name / "input.json").read_bytes())
    stimuli.append(tape["events"])
    for event in tape["events"]:
        if event["type"] == "tool-call":
            requests[event["id"]] = tape["decision"]["id"]
(work / "events.json").write_text(json.dumps(stimuli, separators=(",", ":")))
(work / "ids.json").write_text(json.dumps(requests, separators=(",", ":")))
for name in ("model.mjs", "effect.mjs"):
    shutil.copyfile(here / name, work / name)
