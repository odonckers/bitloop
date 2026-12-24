#!/usr/bin/env bash
# Linux only. Stage the poll/read test capabilities outside the runner package.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
fork=$(cd "$1" && pwd)
reference=$(cd "$2" && pwd)
test "$(git -C "$fork" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$fork" status --porcelain)"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
cmp "$fork/LICENSE" "$here/../LICENSE.opencode"
lab=$(mktemp -d)
trap 'rm -rf -- "$lab"' EXIT
mkdir "$lab/home"
export HOME="$lab/home" TMPDIR="$lab/home"
for prefix in "" pump_; do
  package="$lab/${prefix}runner"
  mkdir "$package"
  (cd "$here/.." && find . -type f -name '*.blood' ! -path './.blood/*' ! -path './acp/*' -exec cp --parents {} "$package/" \;)
  cp "$here/${prefix}main.blood.txt" "$package/provider/main.blood"
  if [ "$prefix" = pump_ ]; then
    sed -i 's/runner.main/runner.provider.main/; /version:/a\    ffi: .Some { value: Ffi { symbols: ["poll", "read"] } }' "$package/package.blood"
  fi
  (cd "$package" && blood check && blood build runner.provider.main -o "$lab/driver")
  (cd "$fork/packages/core" && timeout 60 bun --no-install run - "$lab/driver" "$reference" < "$here/${prefix}compare.mjs")
done
