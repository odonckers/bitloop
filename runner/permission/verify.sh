#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(cd "$1" && pwd)
work=$(mktemp -d "$PWD/permission-check.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
tapes=5b75f284d622fc70b12a3e6889317ff896b01575
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$here/../LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
git -C "$here/../.." archive "$tapes" compatibility/opencode | tar -x -C "$work"
reference="$work/compatibility/opencode"
export HOME="$work/home"
mkdir "$HOME"
cd "$work"

bash "$reference/capture.sh" "$source_dir" "$work/replay"
for name in read edit test stop denied last; do
  cmp "$reference/$name/input.json" "replay/$name/input.json"
  cmp "$reference/$name/trace.jsonl" "replay/$name/trace.jsonl"
done

(
  cd "$source_dir/packages/core"
  env -i PATH="$PATH" HOME="$HOME" TAPES="$reference" COMMANDS="$work/commands" \
    timeout 60 bun run - < "$here/oracle.mjs" > "$work/expected"
)

blood new probe
cp "$here"/*.blood probe/
cp "$here/driver.blood.in" probe/main.blood
cd probe
blood check
blood test --engine vm
blood build -o "$work/permission"
"$work/permission" < "$work/commands" > "$work/actual"
cmp "$work/expected" "$work/actual"
wc -lc "$work/commands" "$work/actual"
