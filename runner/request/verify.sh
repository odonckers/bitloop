#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(cd "$1" && pwd)
heme=$(cd "$2" && pwd)
work=$(mktemp -d "$PWD/request-check.XXXXXXXX")
printf "Verification directory %s\n" "$work"
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
tapes=5b75f284d622fc70b12a3e6889317ff896b01575
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$here/../LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
git -C "$heme" archive "$tapes" compatibility/opencode | tar -x -C "$work"
cd "$work"
mkdir home
export HOME="$work/home"
(
  cd "$source_dir/packages/core"
  env -i PATH="$PATH" HOME="$HOME" TAPES="$work/compatibility/opencode" bun run - < "$here/oracle.mjs"
) > rows.jsonl
mkdir -p runner/request
cp "$here"/*.blood runner/request/
cat > package.blood <<'BLOOD'
Package {
  name: "runner"
  version: "0.1.0"
}
BLOOD
cat > main.blood <<'BLOOD'
namespace runner

fn invoke(args: Vec<str>) -> str fails { std.json.Bad, request.Unsupported } {
  match args[0] {
    "prepare" => request.prepare(args[1], args[2])?,
    "baseSystem" => request.baseSystem(args[1], args[2], args[3])?,
    "toolRequest" => request.toolRequest(args[1], args[2])?,
    "executeTool" => request.executeTool(args[1])?,
    _ => fail request.Unsupported { part: "operation" },
  }
}

pub fn main() needs { std.sys.Env, std.sys.Stdio } fails { std.json.Bad, request.Unsupported, std.sys.IoError } {
  std.sys.Stdio.write_out(invoke(std.os.args())?)?
}
BLOOD
python3 - <<'PY'
import json

with open("rows.jsonl") as rows, open("cases.blood", "w") as cases:
    print("namespace runner", file=cases)
    for n, line in enumerate(rows, 1):
        op = json.loads(line)[0]
        assert '"#' not in line
        print(f'test "oracle {n} {op}" {{', file=cases)
        print(f'  let args = std.json.decode<Vec<str>>(r#"{line.rstrip()}"#)?', file=cases)
        print('  let expected = args.pop()?', file=cases)
        print('  assert invoke(args)? == expected', file=cases)
        print('}', file=cases)
PY
blood check
blood test --engine vm
blood build runner.main -o compare
python3 - <<'PY'
from collections import Counter
import json
import subprocess

counts = Counter()
with open("rows.jsonl") as rows:
    for line, row in enumerate(rows, 1):
        op, *args, expected = json.loads(row)
        got = subprocess.check_output(["./compare", op, *args])
        if got != expected.encode():
            raise SystemExit(f"row {line} {op}\nexpected {expected.encode()!r}\nreceived {got!r}")
        counts[op] += 1
print(counts)
assert counts == {"prepare": 52, "baseSystem": 9, "toolRequest": 4, "executeTool": 12}
PY
