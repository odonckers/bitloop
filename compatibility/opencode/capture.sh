#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
source_dir=$(cd "$1" && pwd)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
test "$(git -C "$source_dir" rev-parse HEAD)" = "$pin"
test -z "$(git -C "$source_dir" status --porcelain)"
test "$(bun --version)" = 1.4.4
cmp "$source_dir/LICENSE" "$here/LICENSE.opencode"
mkdir "$2"
out=$(cd "$2" && pwd)
scratch=$(mktemp -d "$out/.work.XXXXXXXX")
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch" GIT_CONFIG_NOSYSTEM=1
mkdir "$scratch/repo"
git init -q "$scratch/repo"
printf 'export default 1\n' > "$scratch/repo/value.js"
printf 'import value from "./value.js"\nif (value !== 2) throw Error("wrong value")\nconsole.log("ok")\n' > "$scratch/repo/test.js"
mkdir -p "$scratch/packages/core"
cp "$here/permissions.mjs" "$here/attempt.mjs" "$scratch/packages/core/"
cd "$source_dir/packages/core"
python3 "$here/fixture.py" "$scratch"
for case in read edit test stop denied last; do
  mkdir -p "$out/$case"
  env -i PATH="$PATH" HOME="$scratch" CASE="$case" OUT="$out/$case" bun run "$scratch/packages/core/attempt.mjs"
done
printf 'export default 2\n' | cmp - "$scratch/repo/value.js"
for flow in approved rejected; do
  initial=1
  if [ "$flow" = rejected ]; then initial=2; fi
  printf "export default %s\n" "$initial" > "$scratch/repo/value.js"
  env -i HOME="$scratch" PATH="$PATH" TMPDIR="$scratch" REPO="$scratch/repo" OUT="$out" FLOW="$flow" bun test --timeout 30000 "$scratch/packages/core/test/turn.test.ts"
  printf "export default 2\n" | cmp - "$scratch/repo/value.js"
done
