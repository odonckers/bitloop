#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
pin=1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac
candidate=bc98fa3fa68e8170820212a71ef5143066416459
reference=5b75f284d622fc70b12a3e6889317ff896b01575
port=5a0bc47a94d505488716623694fca4e3c7c7ef72
original_hash=07152e850677c0116b17279ca3fc61ea91e1a8d3a284d3fb20ac36111a9fcb8c
fixed_hash=e4ef182a22d4395af056fa24c7e44999517f19793853ee63b1c5a7ef44bc0c78

parent=$(cd "${WORK:-$PWD}" && pwd)
lab=$(mktemp -d "$parent/runner-update.XXXXXXXX")
trap 'rm -rf -- "$lab"' EXIT
cd "$lab"
export HOME=$lab/home TMPDIR=$lab/tmp GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
mkdir "$HOME" "$TMPDIR"
test "$(bun --version)" = 1.4.4
blood --version | grep -F 'blood 0.0.22 '

git init -q heme
git -C heme fetch --depth=1 https://github.com/odonckers/heme.git "$reference" "$port"
git -C heme checkout -q --detach "$port"
git -C heme archive "$reference" compatibility/opencode | tar xf -
oracle=$lab/compatibility/opencode
git init -q source
git -C source fetch --depth=1 https://github.com/odonckers/opencode.git "$pin"
test "$(git -C source rev-parse FETCH_HEAD)" = "$pin"
git -C source fetch --depth=2 https://github.com/anomalyco/opencode.git "$candidate"
test "$(git -C source rev-parse FETCH_HEAD^)" = "$pin"
git -C source diff --stat "$pin" "$candidate"
git -C source checkout -q --detach "$pin"
cmp source/LICENSE heme/runner/LICENSE.opencode
(cd source && bun install --frozen-lockfile --ignore-scripts --filter @opencode/core)
(cd heme/runner && blood check && blood test --engine vm && blood build -o "$lab/replay")

core=$lab/source/packages/core
target=$lab/fixture/packages/core
(cd "$core" && python3 "$oracle/fixture.py" "$lab/fixture")
python3 "$here/fixture.py" "$oracle" "$core" "$target"

# Keep the oracle's clean-tree and exact HEAD checks for both snapshots.
cp -R "$oracle" candidate-oracle
sed "s/^pin=$pin$/pin=$candidate/" "$oracle/capture.sh" > candidate-oracle/capture.sh

capture_stage() {
  local stage=$1 revision=$2 capture=$3 digest=$4
  local out=$lab/$stage start=$SECONDS
  echo "Testing $stage at $revision"
  git -C source checkout -q --detach "$revision"
  mkdir -p "$out/home"
  bash "$capture" "$lab/source" "$out/base"
  python3 "$oracle/verify.py" "$out/base"
  python3 heme/runner/compare.py "$lab/replay" "$out/base"
  (
    cd "$core"
    local clean=(env -i PATH="$PATH" HOME="$out/home" TMPDIR="$out/home" OUT="$out" STAGE="$stage")
    "${clean[@]}" bun test --timeout 30000 "$target/test/search.test.ts"
    "${clean[@]}" CASE=search bun run "$target/attempt.mjs"
  )
  "$lab/replay" < "$out/input.json" > "$out/blood.jsonl"
  cmp "$out/trace.jsonl" "$out/blood.jsonl"
  printf '%s  %s\n' "$digest" "$out/trace.jsonl" | sha256sum -c -
  wc -lc "$out/trace.jsonl"
  echo "$stage took $((SECONDS - start)) seconds"
}

capture_stage baseline "$pin" "$oracle/capture.sh" "$original_hash"
capture_stage candidate "$candidate" "$lab/candidate-oracle/capture.sh" "$fixed_hash"
cmp baseline/call candidate/call
diff -r baseline/base candidate/base
(cd "$core" && env -i HOME="$HOME" TMPDIR="$TMPDIR" PATH="$PATH" bun test \
  ./test/session-search.test.ts ./test/session-step.test.ts ./test/session-runner-recorded.test.ts)
capture_stage rollback "$pin" "$oracle/capture.sh" "$original_hash"
diff -r baseline/base rollback/base
for file in call description result input.json trace.jsonl blood.jsonl; do
  cmp "baseline/$file" "rollback/$file"
done
echo "PASS: search changed, Blood matched each attempt and rollback restored the original bytes."
