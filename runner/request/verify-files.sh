#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
heme=$(cd "$here/../.." && pwd)
source_dir=$(cd "$1" && pwd)
test "$(git -C "$source_dir" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$here/../LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
lab=$(mktemp -d "$PWD/request-files.XXXXXXXX")
printf 'Verification directory %s\n' "$lab"
git -C "$heme" archive bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2 runner | tar xf - -C "$lab"
git -C "$heme" archive 6fe28e50bf0a47cd96a0e498749f8b1da79f641b runner/tools | tar xf - -C "$lab"
git -C "$heme" archive 5b75f284d622fc70b12a3e6889317ff896b01575 compatibility/opencode | tar xf - -C "$lab"
mkdir "$lab/home" "$lab/root"
export HOME="$lab/home" TMPDIR="$lab/home"
cp "$here"/*.blood "$lab/runner/request/"
cd "$lab/runner"
cp tools/driver.blood.in tools/driver.blood
cat > request/compare.blood <<'BLOOD'
namespace runner.request

pub fn main() needs { std.sys.Env, std.sys.Stdio } fails { std.sys.IoError, std.json.Bad, Unsupported } {
  let args = std.os.args()
  let result = match args[0] {
    "fileDefinition" => fileDefinition(args[1])?
    "prepare" => prepare("primary", args[1])?
    "toolRequest" => toolRequest(args[1], args[2])?
    "executeTool" => executeTool(args[1])?
    _ => fail Unsupported { part: "operation" }
  }
  std.sys.Stdio.write_out(result)?
}
BLOOD
blood check
blood test --engine vm
blood build runner.tools.main -o "$lab/files"
blood build runner.request.main -o "$lab/requests"
tapes="$lab/compatibility/opencode"
cd "$source_dir/packages/core"
cat "$tapes/permissions.mjs" "$lab/runner/tools/oracle.mjs" "$here/file-oracle.mjs" |
  env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" TAPES="$tapes" ROOT="$lab/root" \
    BINARY="$lab/files" REQUEST="$lab/requests" OUT="$lab/direct.jsonl" timeout 120 bun run -
