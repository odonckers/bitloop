#!/usr/bin/env bash
set -euo pipefail
out=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")/../.."
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
bash runner/runtime/stage.sh "$work"
cp "$work/runner/runtime/stdio.blood.in" "$work/acp/entry.blood"
cd "$work"
cp runner/runtime/followup.blood.in acp/followup.blood
# Bind the staged dispatcher to the process-local history slot.
sed -i.bak '
  /let phase = Phase.Start/a\
  let history = History {}
  s/run_prompt(config, session, text)/supervised_prompt(config, session, text, mut history)/
  s/phase = .Done/if history.rows.is_empty() { phase = .Done }/
' acp/main.blood
echo 'Workspace { members: ["runner", "acp"] }' > workspace.blood
sed 's/^extern service Curl/pub extern service Curl/' runner/provider/chat/transport.blood.in > runner/provider/chat/native.blood
sed -i.bak '/version:/a\
    ffi: .Some { value: Ffi { symbols: ["heme_chat_*"], common: Link { c_sources: ["provider/chat/curl.c"], libs: ["curl"] } } }
' runner/package.blood
sed -i.bak 's/Dep { name:/Dep { allow_ffi: true, name:/' acp/package.blood
blood check
blood build acp.main -o "$out"
