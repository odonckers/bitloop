#!/usr/bin/env bash
# Compare real request, permission, and filesystem callbacks in one run.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
package=$(cd "$here/.." && pwd)
source_dir=$(cd "$1" && pwd)
test "$(git -C "$source_dir" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$source_dir" status --porcelain)"
cmp "$source_dir/LICENSE" "$package/LICENSE.opencode"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
pin=5b75f284d622fc70b12a3e6889317ff896b01575
git -C "${2:-$package/..}" archive "$pin" compatibility/opencode | tar xf - -C "$work"
mkdir "$work/home" "$work/root" "$work/runner"
export HOME="$work/home" TMPDIR="$work/home"
(cd "$package" && find . -type f -name '*.blood' ! -path './.blood/*' ! -path './acp/*' -exec cp --parents {} "$work/runner/" \;)
cd "$work/runner"
cp "$here/driver.blood.in" tools/driver.blood
cp "$package/request/file_driver.blood.in" request/compare.blood
cp "$package/permission/file_driver.blood.in" permission/probe.blood
blood check
blood build runner.tools.main -o "$work/compare"
blood build runner.request.main -o "$work/requests"
blood build runner.permission.main -o "$work/permissions"
tapes="$work/compatibility/opencode"
python3 "$package/permission/file_fixture.py" "$tapes/permissions.mjs" "$here/oracle.mjs" > "$work/compare.mjs"
# The alias/save probes change the host configuration. Restore the original
# ask policy before the model request comparison creates a fresh location.
cat >> "$work/compare.mjs" <<'JS'
configured = [{ action: "*", resource: "*", effect: "ask" }]
savedRules = []
savedInput = undefined
JS
cat "$package/request/file-oracle.mjs" >> "$work/compare.mjs"
cd "$source_dir/packages/core"
env -i PATH="$PATH" HOME="$HOME" TMPDIR="$TMPDIR" TAPES="$tapes" ROOT="$work/root" \
  BINARY="$work/compare" PROBE="$work/permissions" REQUEST="$work/requests" \
  OUT="$work/trace.jsonl" timeout 120 bun --no-install run - < "$work/compare.mjs"
python3 "$here/confined.py" "$work"
