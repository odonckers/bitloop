#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(cd "$1" && pwd)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
test "$(bun --version)" = 1.4.4
cmp "$source_dir/LICENSE" "$here/LICENSE.opencode"
mkdir -p "$2"
out=$(cd "$2" && pwd)
scratch=$(mktemp -d "$out/.work.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch" GIT_CONFIG_NOSYSTEM=1
mkdir "$scratch/repo"
git init -q "$scratch/repo"
printf 'export default 1\n' > "$scratch/repo/value.js"
printf 'import value from "./value.js"\nif (value !== 2) throw Error("wrong value")\nconsole.log("ok")\n' > "$scratch/repo/test.js"
cd "$source_dir/packages/core"
for case in read edit test stop denied last; do
  mkdir -p "$out/$case"
  env -i PATH="$PATH" HOME="$scratch" CASE="$case" OUT="$out/$case" bun run - < "$here/attempt.mjs"
done
printf 'export default 2\n' | cmp - "$scratch/repo/value.js"
