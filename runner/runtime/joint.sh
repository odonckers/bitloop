#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
chat=413b54ada6a7f8ea773f967f8b939796db901df1
tools=8d92421a4a5e648f651605d3aa3013bb2bc01472
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git archive HEAD runner ':(exclude)runner/acp' | tar xf - -C "$work"
git archive "$chat" runner/provider/chat | tar xf - -C "$work"
git archive "$tools" runner/tools/native runner/permission/shell.blood | tar xf - -C "$work"
cd "$work/runner"
cp runtime/joint.blood.in runtime/joint_test.blood
cp runtime/retry_test.blood.in runtime/retry_test.blood
blood check
blood test --engine vm -k "run host chat"
blood test --engine native -k runner.runtime
