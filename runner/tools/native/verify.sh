#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
package=$(cd "$here/../.." && pwd)
oracle=$(cd "$1" && pwd)
test "$(git -C "$oracle" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$oracle" status --porcelain)"
cmp "$oracle/LICENSE" "$package/LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir "$work"/{runner,root,home}
export HOME="$work/home" TMPDIR="$work/home"
git -C "$package/.." archive 5b75f284d622fc70b12a3e6889317ff896b01575 compatibility/opencode | tar xf - -C "$work"
(cd "$package" && find package.blood tools permission -type f -name '*.blood' ! -path './.blood/*' -exec cp --parents {} "$work/runner/" \;)
cd "$work/runner"
blood check
blood test --engine vm
cp "$here/preview.blood.in" tools/native/preview.blood
cp "$here/driver.blood.in" tools/native/driver.blood
blood test --engine native -k 'declined preview'
blood build runner.tools.native.main -o "$work/native"
cp "$here/../driver.blood.in" tools/driver.blood
blood build runner.tools.main -o "$work/compare"
tapes="$work/compatibility/opencode"
cat "$tapes/permissions.mjs" > "$work/check.mjs"
sed '/^      traces.push({ index, name, queries, events, exit })$/r '"$here"'/compare.mjs' "$here/../oracle.mjs" >> "$work/check.mjs"
grep -q "native host comparisons matched" "$work/check.mjs"
cd "$oracle/packages/core"
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" TAPES="$tapes" ROOT="$work/root" \
  NATIVE="$work/native" BINARY="$work/compare" OUT="$work/trace.jsonl" timeout 120 bun --no-install run - < "$work/check.mjs"
cat "$tapes/permissions.mjs" "$here/shell.mjs" |
  env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" ROOT="$work/root" NATIVE="$work/native" \
    timeout 90 bun --no-install run -
python3 "$here/../confined.py" "$work"
