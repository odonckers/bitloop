#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
bash runner/runtime/stage.sh "$work"
cd "$work/runner"
cp runtime/joint.blood.in runtime/joint_test.blood
cp runtime/retry_test.blood.in runtime/retry_test.blood
blood check
blood test --engine vm -k "run host chat"
blood test --engine native -k runner.runtime
