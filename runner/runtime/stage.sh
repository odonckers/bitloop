#!/usr/bin/env bash
set -euo pipefail
work=$1
cd "$(dirname "$0")/../.."
git archive HEAD runner acp ':(exclude)runner/acp' | tar xf - -C "$work"
if [[ ${2:-} != worker ]]; then exit 0; fi
cp "$work/runner/runtime/stdio.blood.in" "$work/acp/entry.blood"
cd "$work"
cp runner/runtime/followup.blood.in acp/followup.blood
# Bind the staged dispatcher to the process-local history slot.
sed -i.bak '
  /let phase = Phase.Start/a\
  let history = History {}
  s/run_prompt(config, session, text, turn_id)/supervised_prompt(config, session, text, turn_id, mut history)/
  s/phase = .Done/if history.rows.is_empty() { phase = .Done }/
' acp/main.blood
echo 'Workspace { members: ["runner", "acp"] }' > workspace.blood
