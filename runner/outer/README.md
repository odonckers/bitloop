# Recorded OpenCode session drain

Use [whole-session comparison](#whole-session-comparison) to check the requests and final exit for one prompt. Use the [drain tests](#reproduce) to isolate transitions between steps. Each logical step owns a retry policy shared by its attempts.

Both the [fork](https://github.com/odonckers/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
and [upstream](https://github.com/anomalyco/opencode/tree/1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac)
are pinned to `1df3dca34ca83a4894fb6c1bf90c84ebbb2cf3ac`.
[MIT notice](../LICENSE.opencode). Paths below are relative to `packages/core/src/session/`.

| Source | Blood surface in `runner.outer` |
| --- | --- |
| `runner/index.ts:25–45`, `inbox.ts` | Position, DrainResult, reach, Promotable, Reach |
| `runner/llm.ts:97–265` | startDrain, advanceToStep, drain |
| `runner/llm.ts:46–58,308–547`, `runner/step.ts:22–36` | lastStepPrompt, recentRows, runStep, Recovery |
| `runner/llm.ts:459–477`, `runner/retry.ts` make.wait | wait, interruptedWait |
| `runner/llm.ts:89–95,580–604`, `history.ts:436–456` | settleStaleToolCalls |

## Contract

Call `drain(at, promotable, preflight, boundaries, attempts)`. Use
`Position.Fresh { forced: false }` and `Promotable.Input` for the upstream
defaults. Only unforced Fresh reads preflight. Empty or Parked ends it.
An active drain rechecks the inbox after activation and stale settlement.

- Supply one Boundary per advanceToStep iteration. Record the observation
  at `reach(state.at, state.entering, state.promotable)`. Closed precedes
  inbox access. Control effects have already run. For Promote, steer is
  the first item's delivery. Use Some(count) for promotion, None when a
  control preempted preparation. inputAfterIdle records the post-hook inbox
  check. A recheck consumes another Boundary. Ready exposes first, scope
  and step. A positive count resets the allowance.
- Supply one Tape per attempt. input holds the original oracle input.json
  string, including actual IDs, provider stream, recorded tool results and
  lastStep. Maintain session identity and upstream assistant IDs. The caller
  supplies the next ID after synthetic continuation, compaction or a retry
  with freshAssistant. Use validated unique-key inputs. For OutputLimit pass
  the latest user/assistant database rows in chronological order as Recent
  values. For EmptyResponse use the context projection. Include the current
  response. recentRows accepts decoded full message arrays and ignores
  synthetic rows. Other includes user input and visible stop responses.
- Each Ready allocates one runner.retry.make() policy shared across all
  runner.attempt_with_policy calls for that logical step. Only a Retry
  requires Tape.clock. Replay.events includes session.retry.scheduled in
  publication order. Each Sleep records the event count immediately after
  that publication and milliseconds left after bus latency, including zero.
  Replay advances over recorded waits without sleeping. interruptedWait
  returns the separate step failure due on interruption unless shutting
  down or switching assistants.
- Replay.decisions preserves runStep results in order. Exit.Done carries
  Complete, Moved or Reloaded. Exit.Failed preserves the last Step.Failed
  (original failure JSON) or Step.StepFailed (session error JSON).
  InvalidRecording covers missing continuation history, missing or unused observations and unsupported
  terminals. JSON, UTF-8 and runner.Unsupported failures propagate.
- For individual transitions use startDrain, advanceToStep and runStep.
  The latter accepts the two terminal strings directly. Exactly one must
  be nonempty. For stale settlement pass settleStaleToolCalls the session ID
  and compact JSON from incompleteAssistants, ascending after the latest
  compaction. Apply the returned tool and step failures in order, after
  stale compactions and before the first advance. This is a separate replay
  operation. Metadata bytes are retained as supplied.

## Reproduce

Complete the [OpenCode setup](../differential/README.md#prepare-opencode). In the same shell, from the Heme root, run the following. The extra Heme commit supplies isolated attempts.

```sh
git fetch --depth=1 https://github.com/odonckers/heme.git d362cc39e9054618e461de89175671d80e6c054f
(cd "$lab" && python3 -B "$root/runner/outer/compare.py" "$fork")
```

The outer comparison runs 13 TestLLM scenarios and tests on each Blood
engine including parent and generated checks. It compares all 16 reach
combinations, final-step prompts, continuation messages and errors, the
rate-limit wait payload, and stale failure data. It checks six recorded
terminals and both drain request counts and dispositions. For full-turn
inputs it uses the parent comparator's fixture IDs, model, clock and tool
metadata. All five step publication spans are checked as original JSONL
bytes with event counts. The isolated denial's interrupt and the enclosing
runPrompt exit belong to different fibers. Only the isolated cause is
checked byte for byte. No full-session exit equivalence is claimed.

## Qualification and rollback

- Qualify live inbox serialization, delivery, moves, transport closure,
  plugin hooks, title generation and context loading. The replay takes
  their observations as input. It does not generate those publications.
- Qualify real model requests, context estimates, compaction, media and
  signature recovery, ID allocation, stale-row selection and crash recovery.
  Recovery flags and final-step text are exposed separately from effects.
- Qualify provider and tool concurrency, actual clocks, interruption during
  publication and sleep, hook errors and cancellation. The wait replay
  assumes successful publication. No provider, permission or transport
  is invoked by the outer module.
- Qualify the enclosing execution, usage and inbox events separately.
  botd retains scheduling, grants, decisions and durable history. Discard an invalid recording and restart with a complete set of observations.

## Single-prompt session boundary

Call
`admit(sessionID, inboxID, text, created, delta)?` once with the trusted
initial instruction delta as compact JSON and the admission time in ISO
format. Read new `session.replay.events` in order. While `session.exit`
is empty, call `nextRequest(mut session, context)?` and pass the returned
LLMRequest to the provider boundary. The prepared context contains model,
system, tools, maxTokens, http and affinity. It must omit messages. This
module projects user text, settled local calls and single text results.

After provider and authorized tool settlement, call
`acceptAttempt(mut session, tape, interruptor)?` with that request's tape.
On denial the tape's fiberId is the session owner. Supply the coordinator
interruptor separately as Some(id) when observed, otherwise None. Use None
on success. The call preserves the policy across retries and creates a new
policy at the next logical step. Observe scheduled waits before retrying.
Stop on a nonempty exit or adapter failure. Discard state after an adapter
error. A rejected attempt cannot request another completion.

This implements the one-steer, empty-following-inbox path in
`session/inbox.ts` admit, plan and promoteUnlocked, `instruction-state.ts`
prepare, `runner/to-llm-message.ts` toolCall and completedResult,
`session/execution.ts` drain, `run-coordinator.ts` interrupt and
`packages/core/test/session-runner.test.ts:665–669` runPrompt. A successful
exit returns the admitted item. The two interrupt IDs are runtime inputs.
This API does not allocate Effect fibers, perform I/O, authorize calls,
or support arbitrary concurrent inbox arrivals, hosted tools, attachments
or recovery during this session path. The general recorded drain remains
available separately.

### Whole-session comparison

Complete the [OpenCode setup](../differential/README.md#prepare-opencode). In the same shell, from the Heme root, run

```sh
(cd "$lab" && python3 -B "$root/runner/outer/session_compare.py" "$fork")
```

The native driver reads one line of test setup. It emits each complete request
before reading the corresponding recorded stream, decision and tool outcome.
The comparison checks the entire byte sequence, including final LF, against
both original captures at `5b75f284d622fc70b12a3e6889317ff896b01575`.
Approved has four requests, 62 lines and 41,567 bytes. Rejected has one
request, 20 lines and 10,878 bytes. The comparison reads the expected file
only after the process terminates. The executable is test-only.

The same command also pairs the pinned read and denied tapes in one
rejected flow. A fresh upstream run supplies the expected bytes and a
separate prompt supplies the runtime observations. The fixture starts
with value 1 and checks that the denied edit leaves it unchanged. Only
the tape whose decision reply is reject receives the owner fiber ID and
coordinator interruptor. A successful earlier read must reach request two.

A separate TestLLM run uses a different prompt and observes the initial
instruction delta, the six non-history fields of the first prepared request
and the Effect owner and cancelling fiber IDs. The probe forwards the
original interrupt unchanged. These are external inputs. No messages or
exit values from the probe feed Blood. Fixture IDs, time, tool metadata
and model ref follow the pinned turn.ts and parent comparator. This checks
the session boundary with supplied prepared settings and local effects.
It does not qualify independent prompt generation, provider transport,
coordinator scheduling, live permissions or tool execution. CI passes a second argument for the clean, pinned Heme reference checkout. Only the current package is built.
