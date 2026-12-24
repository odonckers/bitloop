#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
oracle=$(cd "$1" && pwd)
test "$(git -C "$oracle" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$oracle" status --porcelain)"
cmp "$oracle/LICENSE" runner/LICENSE.opencode
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
runtime=3f9bca78d4972806349f71d9fc3031c810c7c5ee
tools=8d92421a4a5e648f651605d3aa3013bb2bc01472
chat=e04728daa84e368493fe58528680078f5eee914d
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git archive "$runtime" runner ':(exclude)runner/acp' | tar xf - -C "$work"
git archive "$tools" runner/tools/native runner/permission/shell.blood | tar xf - -C "$work"
git archive "$chat" runner/provider/chat | tar xf - -C "$work"
mkdir "$work/acp"
cp acp/*.blood "$work/acp/"
cp acp/tests/loopback.blood.in "$work/acp/entry.blood"
echo 'Workspace { members: ["runner", "acp"] }' > "$work/workspace.blood"
(
  cd "$work"
  blood check
  blood test --engine vm
  blood test --engine native -k acp.
  blood build acp.main -o heme-test
)
timeout 90 python3 -B acp/tests/direct.py "$work/heme-test" "$oracle"
