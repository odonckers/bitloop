# Isolated coding evaluation

The Linux code example runs a single Bitloop turn against a local chat completions socket. It takes a snapshot of two explicit files, solution.py and test_solution.py. Both must be small, regular UTF-8 files in the selected folder. Do not select files containing credentials or private data. No repository mount, history, tools from the daemon or memory are available to the model. Read operations see only that snapshot. Edits replace exactly one occurrence in the in-memory solution. Tests are fixed Python unit tests inside a fresh Bubblewrap namespace. The host never runs a model-selected shell command.

Review the files, task, endpoint and model before starting. Confirm each edit and test on a trusted terminal. All model text, test results and proposed changes are untrusted. Only a changed solution with a successful test of the current bytes may become a candidate in a new private output folder. Never modify the input folder. Keep the conversation and test evidence in that output folder, including on failure. No automatic resume, retry of tool actions or application to the source repository. This is an isolated evaluation. Guests and daemons have no authority to launch it.

## Local prerequisites

Use an unprivileged Debian 13 account with working user namespaces, Bubblewrap 0.12, Python 3.13 at `/usr/bin/python3.13`, the matching libraries in `/usr/lib` and `/usr/lib64`, host procfs and the repository Rust toolchain. The test runner fails closed if these facilities are unavailable. Other layouts and operating systems remain unverified.

Choose a trusted, already-running local inference service with streaming tool calls at `/v1/chat/completions`. Use a canonical absolute Unix socket path owned by your account, mode 0600 or 0700, directly under a user-owned 0700 directory. Verify independently that the endpoint is local, has no forwarding, additional tools or private context, and handles the selected data appropriately. The client sends no API key. Selecting `mistral` or `openai` chooses request formatting. Neither choice configures a public provider.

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

The host checks the current stage on every call. An edit bundled with an earlier test cannot use that test as approval. The result must first reach the model in a new request. Every test and edit still requires terminal confirmation. A failure includes the current solution and test output as untrusted tool data. Stop if the model gives up or the output cannot be verified independently.
