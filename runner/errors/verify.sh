#!/usr/bin/env bash
# From the runner directory, pass a disposable fork checkout with locked deps.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
fork=$(cd "$1" && pwd)
test "$(git -C "$fork" rev-parse HEAD)" = 1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test -z "$(git -C "$fork" status --porcelain)"
cmp "$here/../LICENSE.opencode" "$fork/LICENSE"
test "$(bun --version)" = 1.4.4
blood --version | grep '^blood 0\.0\.22 '
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
mkdir -p "$work/home" "$work/errors"
cp "$here"/*.blood "$work/errors/"
cd "$work"
cat > package.blood <<'PKG'
Package {
    name: "runner"
    version: "0.1.0"
    entry: "runner.main"
}
PKG
cat > main.blood <<'DRIVER'
namespace runner

pub fn main() needs { std.sys.Env, std.sys.Stdio } fails { std.json.Bad, errors.Unsupported, std.sys.IoError } {
    let result = errors.classify(std.os.args()[0])?
    std.sys.Stdio.write_out("${result.error}\n${result.retryable}\n")?
}
DRIVER
blood build -o "$work/classifier"
cd "$fork/packages/core"
env -i PATH="$PATH" HOME="$work/home" CLASSIFIER="$work/classifier" bun --no-install run - < "$here/oracle.mjs"
