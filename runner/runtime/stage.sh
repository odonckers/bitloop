#!/usr/bin/env bash
set -euo pipefail
dest=$1
cd "$(dirname "$0")/../.."
adapters=f05a57bcebe495b85ec9500093af8f3f9d2c9d0a
frontend=042ec1bbdc73f48ce9fb74da200833e7ab344cd6

for pin in "$adapters" "$frontend"; do
  if ! git cat-file -e "$pin^{commit}" 2>/dev/null; then
    git fetch --no-tags --no-write-fetch-head https://github.com/odonckers/heme.git "$pin"
  fi
done
git archive HEAD runner ':(exclude)runner/acp' | tar xf - -C "$dest"
git archive "$adapters" runner/provider/chat runner/tools/native runner/permission/shell.blood | tar xf - -C "$dest"
git archive "$frontend" acp | tar xf - -C "$dest"
