#!/usr/bin/env bash
set -euo pipefail
out=$(cd "$(dirname "$1")" && pwd)/$(basename "$1")
cd "$(dirname "$0")/../.."
chat=413b54ada6a7f8ea773f967f8b939796db901df1
tools=8d92421a4a5e648f651605d3aa3013bb2bc01472
frontend=78797acf45f490bbacde7c647669aab6f3596f9b
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git archive HEAD runner ':(exclude)runner/acp' | tar xf - -C "$work"
git archive "$chat" runner/provider/chat | tar xf - -C "$work"
git archive "$tools" runner/tools/native runner/permission/shell.blood | tar xf - -C "$work"
git archive "$frontend" acp | tar xf - -C "$work"
cp "$work/runner/runtime/stdio.blood.in" "$work/acp/entry.blood"
cd "$work"
echo 'Workspace { members: ["runner", "acp"] }' > workspace.blood
sed 's/^extern service Curl/pub extern service Curl/' runner/provider/chat/transport.blood.in > runner/provider/chat/native.blood
sed -i.bak '/version:/a\
    ffi: .Some { value: Ffi { symbols: ["heme_chat_*"], common: Link { c_sources: ["provider/chat/curl.c"], libs: ["curl"] } } }
' runner/package.blood
sed -i.bak 's/Dep { name:/Dep { allow_ffi: true, name:/' acp/package.blood
blood check
blood build acp.main -o "$out"
