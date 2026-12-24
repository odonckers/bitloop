# Rehearse an OpenCode update

Run `bash runner/update/rehearse.sh` from Heme's root. Use Linux with Bash,
Git, tar, sha256sum, Python 3, Bun 1.4.4, Blood 0.0.22 and Clang 19 on PATH
(or set BLOOD_CC). Set WORK to an existing writable directory to put the
temporary checkouts outside the current directory. Only Git fetches and
locked dependency installation need network access. No provider or botd
is required.

| Input | Commit |
| --- | --- |
| odonckers/opencode and anomalyco/opencode | `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac` |
| anomalyco/opencode [#75991](https://github.com/anomalyco/opencode/commit/bc98fa3fa68e8170820212a71ef5143066416459) | `bc98fa3fa68e8170820212a71ef5143066416459` |
| odonckers/heme [PR #8](https://github.com/odonckers/heme/pull/8), compatibility/opencode | `5b75f284d622fc70b12a3e6889317ff896b01575` |
| odonckers/heme, runner | `5a0bc47a94d505488716623694fca4e3c7c7ef72` |

The candidate is a direct child of the fork pin. It changes three files
under `packages/core` (+62/−40). The query implementation in
`src/session/search.ts` treats uppercase operators literally. The description
in `src/tool/plugin/session-search.ts` drops operator support.
`test/session-search.test.ts` covers the changed behavior. The script
checks the [OpenCode MIT notice](../LICENSE.opencode) and changes only the
expected SHA in a disposable copy of the candidate capture script.

## What the checks establish

- The PR #8 oracle runs six attempts and two turns on each revision. Compare
  all 68,864 trace bytes and the input tapes to the published reference.
  The pinned native Blood runner compares six complete attempts and five
  publication spans within those turns.
- `fixture.py` appends `search.ts` to the upstream search test setup and
  adapts PR #8's `attempt.mjs`. With SQLite FTS enabled, the registered
  plugin searches two synthetic messages, “ember OR cobalt” and “ember”.
  The identical query “ember OR cobalt” returns both sessions at the pin
  and only the first at the candidate. Check the description separately.
- The adapter passes the actual plugin output as JSON text after streaming
  to `src/session/runner/step.ts` through the deferred tool callback. Only
  `session.tool.success` changed in the 13-line trace, from 3,194 total bytes
  to 2,943. Compare raw JSONL including the final LF to Blood and the
  recorded SHA-256 for each version. Blood consumes the recorded tool result.
  Live tool dispatch, permissions, formatting, search in Blood and botd
  supervision remain unqualified.

The clean run took 111 seconds including setup, with 15 seconds for baseline,
18 for the candidate and 15 for rollback. The script fails on any
unexpected difference. Rollback checks out the original SHA in the disposable
tree and repeats the captures, including byte comparisons of the search
description, result, input and traces. The temporary directory is removed on
exit. No production pin, registration or Rust fallback changes. To undo this
test addition, revert its commit.
