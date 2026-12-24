#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
dest=$1
mkdir "$dest"
(cd "$here/../.." && tar --exclude=.blood --exclude=.git -cf - .) | tar -C "$dest" -xf -
cd "$dest"
cp provider/chat/transport.blood.in provider/chat/native.blood
cp provider/chat/driver.blood.in provider/chat/driver.blood
sed -i.bak 's/runner.main/runner.provider.chat.main/; /version:/a\
    ffi: .Some { value: Ffi { symbols: ["heme_chat_*"], common: Link { c_sources: ["provider/chat/curl.c"], libs: ["curl"] } } }
' package.blood
