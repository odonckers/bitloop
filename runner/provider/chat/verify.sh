#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
fork=$(cd "$1" && pwd)
test "$(git -C "$fork" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$fork" status --porcelain)"
cmp "$here/../../LICENSE.opencode" "$fork/LICENSE"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
lab=$(mktemp -d)
trap 'rm -rf -- "$lab"' EXIT
bash "$here/stage.sh" "$lab/runner"
(cd "$lab/runner" && blood check && blood build -o "$lab/driver")
(cd "$fork/packages/ai" && timeout 45 bun --no-install run - "$lab/driver" < "$here/oracle.mjs")
# A second, test-only build adds a trust anchor for the synthetic loopback
# server. Both builds require a valid chain and the correct host name.
sed -i '/SET(CURLOPT_URL, url);/a\  SET(CURLOPT_CAINFO, "fixture.pem");' "$lab/runner/provider/chat/curl.c"
(cd "$lab/runner" && blood build -o "$lab/tls-driver")
python3 "$here/negative.py" "$lab/driver" "$lab/tls-driver"
