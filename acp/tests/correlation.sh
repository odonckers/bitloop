#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
bash runner/runtime/stage.sh "$work" worker
cd "$work"
cp acp/tests/peer.blood.in acp/peer.blood
sed -i.bak 's/runner.provider.chat.Curl, runner.provider.chat.Native(host.endpoint, host.token, host.cancel, host.fiber)/runner.provider.chat.Loopback, Synthetic/' acp/entry.blood
blood check
blood test --engine vm -k acp.
blood test --engine native -k acp.
blood build acp.main -o heme-test
python3 -B acp/tests/correlation.py "$work/heme-test"
