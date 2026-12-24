#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../.." && pwd)
source_dir=$(cd "$1" && pwd)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
reference=5b75f284d622fc70b12a3e6889317ff896b01575
base=bc9b852e4f0e2d9ab91dc7303ad7bb7feb65dee2
prototype=6fe28e50bf0a47cd96a0e498749f8b1da79f641b
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$here/../LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
work=$(mktemp -d "$PWD/permission-files.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
cd "$work"
export HOME="$work/home" TMPDIR="$work/home"
mkdir home root
git -C "$repo" archive "$reference" compatibility/opencode | tar xf -
git -C "$repo" archive "$base" runner | tar xf -
git -C "$repo" archive "$prototype" runner/tools | tar xf -
cp "$here"/*.blood runner/permission/
cp "$here/file_driver.blood.in" runner/permission/probe.blood
cp runner/tools/driver.blood.in runner/tools/driver.blood
(
  cd runner
  blood check
  blood test --engine vm
  blood build runner.permission.main -o "$work/probe"
  blood build runner.tools.main -o "$work/snapshot"
)
tapes="$work/compatibility/opencode"
python3 "$here/file_fixture.py" "$tapes/permissions.mjs" runner/tools/oracle.mjs > compare.mjs
cd "$source_dir/packages/core"
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" TAPES="$tapes" ROOT="$work/root" \
  PROBE="$work/probe" BINARY="$work/snapshot" OUT="$work/trace.jsonl" timeout 90 bun run - < "$work/compare.mjs"
