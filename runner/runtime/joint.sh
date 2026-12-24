#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
chat=e04728daa84e368493fe58528680078f5eee914d
tools=fb9d0054d09108731f7a44851af9971b0992dc04
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git archive HEAD runner | tar xf - -C "$work"
git archive "$chat" runner/provider/chat | tar xf - -C "$work"
git archive "$tools" runner/tools/native | tar xf - -C "$work"
cd "$work/runner"
cp runtime/joint.blood.in runtime/joint.blood
blood check
blood test --engine vm -k "run host chat"
blood test --engine native -k runner.runtime
