# Isolated coding evaluation

The Linux code example runs a single Bitloop turn against a local chat completions socket. It takes a snapshot of two explicit files, solution.py and test_solution.py. Both must be small, regular UTF-8 files in the selected folder. Do not select files containing credentials or private data. No repository mount, history, tools from the daemon or memory are available to the model. Read operations see only that snapshot. Edits replace exactly one occurrence in the in-memory solution. Tests are fixed Python unit tests inside a fresh Bubblewrap namespace. The host never runs a model-selected shell command.

Review the files, task, endpoint and model before starting. Confirm each edit and test on a trusted terminal. All model text, test results and proposed changes are untrusted. Only a changed solution with a successful test of the current bytes may become a candidate in a new private output folder. Never modify the input folder. Keep the conversation and test evidence in that output folder, including on failure. No automatic resume, retry of tool actions or application to the source repository. This is an isolated evaluation. Guests and daemons have no authority to launch it.

## Local prerequisites

Use an unprivileged Debian 13 account with working user namespaces, Bubblewrap 0.12, Python 3.13 at `/usr/bin/python3.13`, the matching libraries in `/usr/lib` and `/usr/lib64`, host procfs and the repository Rust toolchain. The test runner fails closed if these facilities are unavailable. Other layouts and operating systems remain unverified.

Choose a trusted, already-running local inference service with streaming tool calls at `/v1/chat/completions`. Use a canonical absolute Unix socket path owned by your account, mode 0600 or 0700, directly under a user-owned 0700 directory. Verify independently that the endpoint is local, has no forwarding, additional tools or private context, and handles the selected data appropriately. The client sends no API key. Selecting `mistral` or `openai` chooses request formatting. Neither choice configures a public provider.

## Check the packaged example

Run `python3 .github/scripts/check-packages.py` from a clean checkout on Linux. This packages both crates locally and checks the extracted examples against the matching tools archive. The tools dependency is needed for development and examples only. The release version script updates it with the workspace version. Always test the intended pair before releasing.

## Run one evaluation

Use a trusted terminal for both input and output. Set `MODEL` to the local model identifier, `SOCKET` to its socket, `SOURCE` to the canonical project path and `OUTPUT` to a new directory outside the project under a private, trusted parent. Use absolute paths. The input folder must contain two UTF-8 regular files with no additional hard links. Each is limited to 16 KiB. Keep the model and input under your control.

```sh
cargo build --locked -p botd-loop --example code
target/debug/examples/code openai "$MODEL" "$SOCKET" "$SOURCE" "$OUTPUT"
```

1. Enter one line describing the task. Inspect the displayed model, paths and files. Type `start` only if both files and all resulting test output may be sent to this model.
2. Inspect each replacement of a single unique match. Type `edit` to stage it in memory. The tests are immutable.
3. Type `test` to authorize the fixed Python test run on the displayed snapshot. Failed results return to the model for correction. Empty input at a confirmation cancels. Ctrl-C interrupts the process.
4. A normal model finish exports `solution.py` only when it differs from the original and the last test passed on the current bytes. A subsequent edit invalidates the passing state. Compare the files manually.

```sh
diff -u "$SOURCE/solution.py" "$OUTPUT/solution.py"
```

The output directory contains `conversation.jsonl` with model messages and tool results, and `reviews.jsonl` with decisions, reviewed text and test evidence. These contain unredacted material. Keep them private. After interruption inspect the logs before a new run in a fresh directory. Never automatically install or execute a candidate on the host.

## Scope and limits

The test process receives only the two selected file contents on standard input. Its private namespaces have no host project mount, user home, procfs or external network interface. The host runtime libraries and interpreter are mounted read-only. It has an 8 MiB temporary filesystem, 192 MiB address-space limit, three CPU seconds, six seconds of wall time and 32 KiB of combined output. The example offers no shell, arbitrary path, package installation or delegation tool. It caps each turn at 24 model steps and 32 tool calls. Provider transport retries can result in additional inference requests.

The solution and tests run in the same interpreter. A malicious solution can misreport test success. Verify results independently before accepting a change. This evaluation does not establish containment for hostile workloads. The local model service and the host-side Rust process remain trusted.

Run the opt-in isolation and timeout tests on a compatible Linux host.

```sh
cargo test --locked -p botd-loop --example code
cargo test --locked -p botd-loop-tools --lib sandbox::tests::real_ -- --ignored
```

A test approval covers one execution. Repeated test calls without an intervening edit report the previous verdict without prompting or starting another process. Each accepted edit invalidates the verdict.

## Repair in stages

Append `--staged` after the output directory to require a failing baseline test before editing. The model first receives only the read tool. Once it reads both selected files, the next request offers only test. A failing result unlocks edit on the next request. One accepted edit requires a new test before another edit. A pass leaves no tools available for the final reply. Passing the baseline without a change produces no candidate.

For a first task try “Use the read tool on solution.py and test_solution.py. Run the tests, fix the implementation to satisfy them, then retest. Do not change the tests.” The example sends the task you review, without adding instructions to it.

In staged mode, the terminal shows the review prompts and test results while the model works. It shows model text only once a changed solution passes the latest tests. If the model finishes early, check the reported stage and the private review log. The conversation may contain unverified claims even when no candidate was exported. A passing result still requires independent verification.

The host checks the current stage on every call. An edit bundled with an earlier test cannot use that test as approval. The result must first reach the model in a new request. Every test and edit still requires terminal confirmation. A failure includes the current solution and test output as untrusted tool data. Stop if the model gives up or the output cannot be verified independently.

## Recover an interrupted staged edit

For a new staged run interrupted after the approved edit, use the same trusted account and the original absolute paths. Keep the output directory private, outside the repository and on a local filesystem supporting file locks and directory sync. Never recover downloaded, restored or untrusted state.

```sh
cargo run --locked -p botd-loop --example code -- recover "$SOURCE" "$OUTPUT"
```

Inspect both paths, the original file, edited bytes, tests and recorded verdict. Type `recover` only to authorize exporting this exact changed snapshot if it passed or passes its test. A test without a recorded start requires a separate fresh `test` confirmation. Recovery runs offline. It sends no model request and leaves conversation.jsonl untouched. It never executes tool calls from a conversation. An interrupted test with no durable verdict, a failed test without a later edit, a declined action, malformed records, changed inputs, a busy output or a prior publication blocks automatic continuation. Reconcile uncertain work manually. Do not delete a publication claim to retry.

Version 1 of the staged review log adds the source path, source contents, immutable tests and output directory identity to the start record. An edit carries the exact replacement arguments. The owner-only log records test approval before launch and a separate outcome after completion. A recovery decision is recorded in the same log. The publication claim is persisted before export. A crash between claim and export can leave the output unavailable. No records are signed. A trusted owner, private local storage and intact history are required. Older runs and the default mode are ineligible. Recovery does not resume the model or apply a change to the source.
