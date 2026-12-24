#!/usr/bin/env bash
# Run with env -i and an absolute Heme path. Only approve this synthetic project.
set -euo pipefail
[[ ${1:-} = /* && -x $1 ]] || exit 2
root=$(mktemp -d)
export HOME="$root"
export XDG_RUNTIME_DIR="$root/run" XDG_CONFIG_HOME="$root/config"
export XDG_DATA_HOME="$root/data" XDG_STATE_HOME="$root/state" XDG_CACHE_HOME="$root/cache"
mkdir -m700 "$XDG_RUNTIME_DIR" "$XDG_CONFIG_HOME" "$XDG_CONFIG_HOME/botd"
cd "$root"
cat > "$XDG_CONFIG_HOME/botd/config.toml" <<EOF
[threads]
permission_mode = "approval_required"
[profiles.heme]
harness = "acp"
binary = "$1"
EOF

botd serve >daemon.log 2>&1 &
pid=$!
cleanup() {
  kill -TERM "$pid" 2>/dev/null || true
  wait "$pid" || true
  if [[ $1 != 0 ]]; then cat "$root/daemon.log" >&2; fi
  rm -rf -- "$root"
}
trap 'cleanup $?' EXIT
for n in {1..150}; do
  kill -0 "$pid"
  [[ -S "$XDG_RUNTIME_DIR/botd/server.sock" ]] && break
  sleep 0.1
done
[[ -S "$XDG_RUNTIME_DIR/botd/server.sock" ]]

for action in reject_once allow_once loss; do
  mkdir "$root/$action"
  cd "$root/$action"
  git init -q
  session=$(botd new --project "$PWD" --model heme/default "heme edit")
  for n in {1..100}; do
    request=$(botd decide | awk '/Create heme-proof.txt/ {print $1}')
    [[ -n "$request" ]] && break
    sleep 0.1
  done
  [[ -n "$request" && ! -e heme-proof.txt ]]
  if [[ $action = loss ]]; then
    # Pin the process before checking its executable and unique disposable cwd.
    python3 - "$1" <<'PY'
import os
from pathlib import Path
import signal
import sys

for proc in Path("/proc").glob("[0-9]*"):
    try:
        if not (proc / "cwd").samefile(Path.cwd()):
            continue
        fd = os.pidfd_open(int(proc.name))
        if (proc / "exe").samefile(sys.argv[1]) and (proc / "cwd").samefile(Path.cwd()):
            signal.pidfd_send_signal(fd, signal.SIGKILL)
            break
        os.close(fd)
    except (FileNotFoundError, ProcessLookupError, PermissionError):
        continue
else:
    raise SystemExit("no Heme worker in disposable project")
PY
  else
    botd decide "$request" "$action"
  fi
  for n in {1..100}; do
    botd log --session "$session" >turn.log
    grep -q 'event.turn_settled' turn.log && break
    sleep 0.1
  done
  [[ $(grep -c 'event.turn_settled' turn.log) = 1 ]]
  if [[ $action = loss ]]; then
    grep -q 'event.request_resolved.*expired' turn.log
    grep -q 'event.turn_finishing.*failed' turn.log
    if botd decide "$request" allow_once; then exit 1; fi
    [[ ! -e heme-proof.txt ]]
    echo "worker loss passed"
    continue
  fi
  grep -q 'event.usage_recorded' turn.log
  if [[ $action = allow_once ]]; then
    grep -q 'reply.received.*edit ok' turn.log
    printf 'approved\n' | cmp - heme-proof.txt
  else
    grep -q 'reply.received.*Denied' turn.log
    [[ ! -e heme-proof.txt ]]
  fi
  echo "$action passed"
done
