#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
heme=$(cd "$here/../.." && pwd)
source_dir=$(cd "$1" && pwd)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
reference=5b75f284d622fc70b12a3e6889317ff896b01575
base=5a0bc47a94d505488716623694fca4e3c7c7ef72
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$here/../LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
work=$(mktemp -d "$PWD/files-check.XXXXXXXX")
printf 'Verification directory %s\n' "$work"
git -C "$heme" archive "$reference" compatibility/opencode | tar xf - -C "$work"
git -C "$heme" archive "$base" runner | tar xf - -C "$work"
for pair in 245c1e68dc52653f702724cee03e0a6b655b2356:permission 09c9749649f16f13972bf473a052449f0b338949:request; do
  git -C "$heme" archive "${pair%:*}" "runner/${pair#*:}" | tar xf - -C "$work"
done
mkdir "$work/home" "$work/root" "$work/runner/tools"
export HOME="$work/home" TMPDIR="$work/home"
cp "$here"/*.blood "$work/runner/tools/"
cp "$here/driver.blood.in" "$work/runner/tools/driver.blood"
(
  cd "$work/runner"
  blood check
  blood test --engine vm
  blood build runner.tools.main -o "$work/compare"
)
tapes="$work/compatibility/opencode"
(
  cd "$source_dir/packages/core"
  cat "$tapes/permissions.mjs" "$here/oracle.mjs" |
    env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" TAPES="$tapes" ROOT="$work/root" \
      BINARY="$work/compare" OUT="$work/trace.jsonl" timeout 90 bun run -
)
python3 "$here/confined.py" "$work"
