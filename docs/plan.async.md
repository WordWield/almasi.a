# Async implementation and migration plan

Authority: [invariants.async.md](invariants.async.md), I1-I10. I10 is the
owner-approved public surface. This plan is not runtime implementation
or approval of additional public APIs.

## 0. Establish baseline and resolve remaining semantics

Read canonical Knowledge AGENTS.md, code_style.md, almasi_style.md and
arch_style.md, repository instructions, current contracts, tests and active
PR heads. Pin exact baseline commits. Inventory usages across WordWield,
including branch-only consumers; code search returned no matches despite
known references, so use repository trees and source inspection.

Resolve before affected implementation: cancellation reason retrieval and
default exception, cancelled vs failed vs successful races and suppressed
cancellation, self-wait rejection, producer-only publication, withdrawal
before start (even without a running event loop), shutdown before start,
native task aliases, group coroutine admission/ownership on the current
loop, existing native interoperability. Retain H9 as a proposal until
its detailed semantics are accepted. No new public method/class without
demonstrated necessity and explicit approval.

## 1. Core implementation in a review branch

Future owns one authoritative status, one terminal outcome and one
terminal notification; Thread owns admission, execution, cancellation
delivery and cleanup. Evaluate native inheritance against I10; do not
retain inherited public mutation methods or parallel authoritative states.
Remove the separate execution completion marker/notification only after
the unified terminal invariant holds. Reuse native primitives privately.
Do not hold locks across user callbacks, blocking waits or awaits.
Protect waiters independently, release cancelled/timed-out waiters and
route cancellation from admission onward. Preserve direct synchronous
execution without a Task. No operation registry or extra class without
proof of necessity.

Implement external stop/astop without blocking the calling event loop
in the async path. Internal shutdown requests cannot wait for themselves.
Group waiting shares one normalization and terminal observation path;
retain admitted coroutines until completion even if their observer exits.
Document all approved usage, exceptions and constraints for agents.
Do not expose asyncio in consumer examples.

## 2. Native Almasi Tester invariant matrix

- I1/I9: standalone result, None and exception-as-value identity;
  executed raised exception is FAILED; no public set_exception.
- I2: equivalent sync/async success, failure and cancellation retrieval;
  zero/finite/unbounded waits; timeout does not change state.
- I3: several waiters on different threads/loops; cancel or time out one;
  remaining waiters and producer survive; no abandoned observer leaks.
- I4: all allowed transitions and rejected illegal publications; one
  terminal transition; status read-only; is_done derived.
- I5/I6: cancellation before native task creation, before start without
  starting Thread, delayed, active coroutine, running sync callable,
  cleanup barrier, suppression, failure during cleanup, concurrent
  success/cancel, repeated cancel from multiple consumers, self-wait.
  No early terminal observation; owner confirms irrevocable withdrawal.
- I7: no cancellation timeout; cancellation reason and return None.
- I8/H9: empty, duplicate, mixed, cross-thread Future, coroutine,
  first/all, failures, pending survival, cancelled group observer,
  identity and native boundary compatibility. No implicit cancellation.
- I10: exact approved surface; main/current identity, local/remote
  admission, start and stop races, external stop/astop, internal shutdown,
  no owned work or OS thread leak; nonblocking caller loop.
- Stress with controlled barriers and repeated interleavings, not sleeps
  as evidence of ordering. Verify real integration using native Tester
  on supported Python versions (currently CI 3.11 and 3.13); report gaps.

## 3. Consumer migration, with special priority for Code and Do

Code runtime review: Annotation and CodeRenderer use async agent calls;
Representation awaits Annotation; tree/clustering modules are synchronous.
Parallel annotation, speculative variants, first completion, explicit
cancellation and result collection are expressible with I10. This is
architectural coverage, not an integration test or proof of all future needs.

Do master source audit revealed real dependencies beyond the approved
Future/Thread surface:
- root/services/runner.py uses asyncio.run for coroutine targets;
  root/services/llm.py uses asyncio.run for sync generation. Preserve
  sync direct fast path and coroutine invocation/context/cleanup through
  Thread, without nested loop or per-request redundant thread churn.
- root/services/llm.py retry delay uses asyncio.sleep. Delayed Thread.run
  can express a cancellable scheduled delay; check waiter cancellation
  and ownership rather than leave delayed operations behind.
- root/models/open_ai.py uses asyncio.to_thread for synchronous SDK.
  Thread.run on a separately owned worker can offload blocking calls.
  Investigate native async provider API first; if retaining blocking SDK,
  preserve concurrency/throughput, context, and actual cleanup. No claim
  of forcibly cancelling a running provider call.
- root/base/model.py has class-level asyncio.Semaphore(3) around provider
  generation. Preserve this process-local shared limit across Model
  instances and inherited providers; do not introduce per-provider quotas
  without approval. The bounded admission design below uses existing
  Future and Thread contracts without expanding the Core API.
- Preserve agent context propagation across execution boundaries,
  model retry/fallback, MCP session lifetime, SDK loop affinity,
  provider usage/error reporting and cancellation cleanup.
- Inspect all remaining providers, experiments, scripts, tests and
  active branches; current audit is not exhaustive. Run real Code
  annotation/rendering and parallel fake-provider integration with
  controlled concurrency, failures, cancellation, no extra paid calls
  without owner authorization. Re-run representative research tests;
  do not change research semantics.

Bus onion-transport: migrate standalone reply success/cancellation and
timeouts to the new contract. Replace timer with bounded result wait.
Preserve remote error semantics at exchange boundary (a remote error is
not a successful value accidentally returned to the caller; do not
silently equate FAILED and CANCELLED). Local cancellation does not imply
remote execution cancellation without a protocol. Drain owned requests
and responses before deleting O state. Test response/error/timeout,
mount/unmount and races.

Server onion-transport: migrate run/result and stop/astop; drain
transports and ASGI lifetimes before closing owned Thread. Test startup
failure, active requests, shutdown and cleanup ordering.
HTTP: delivery/disconnect race via group observation and explicit
cancellation; preserve subscription and stream cleanup.
MCP sdk-controller-integration: preserve task-affine session entry/exit,
SSE/subscription cancellation and native SDK boundary semantics. Audit
other applications and O for inherited Future and asyncio usages.
Use coordinated review branches with pinned dependencies; no merge
before integration checks and owner review. No compatibility aliases
without separately justified approval.

## 3.1. Bounded Model admission using existing Futures

Decision: Model owns the provider admission policy. Code and its agents
submit work without knowing the model concurrency limit. Preserve the
current global class-level limit of three, within one process. This is
not a provider requests-per-minute rate limit or a guarantee about
remote execution after a local transport disconnect.

Use the actual engaged Futures representing owned provider operations
as the active set. Do not create a second completion signal, semaphore,
pool, public admission API, or parallel counter. The set represents
admission, not the number of waiting consumers. Share one short native
lock (not an asyncio lock) over the same scope as the set and limit.

Admission protocol (design, not runtime code):
1. Under the shared lock discard terminal handles. If fewer than three
   remain, admit the provider operation using Thread.run and retain its
   Future before releasing the lock. Admission and insertion are one
   serialized decision; if submission fails no place is consumed.
2. Otherwise take a nonempty immutable snapshot of active handles,
   release the lock, await a.await_first over the snapshot, and retry
   admission. A completion between snapshot and waiting is observable
   through the immutable terminal state. Never wait while holding the
   lock. Do not assume notification reserves a place.
3. After admission await the owned operation's aget_result. If its owner
   abandons the request, explicitly request cancellation and arrange
   cleanup; cancellation of an ordinary result observer is not itself
   cancellation of execution. A cancelled queued caller has no admitted
   operation. The active set retains any admitted operation until its
   Future is terminal, regardless of caller lifetime. A repeated
   cancellation during cleanup must not release its place prematurely.

The existing execution destination must preserve provider loop affinity,
request context and actual completion, including any underlying blocking
SDK call. Do not move provider calls onto an arbitrary different loop.
If blocking SDK work is offloaded, the provider operation must own and
drain that work even on cancellation; merely cancelling an await on it
does not stop the native call. Never wait for a dependency requiring
the held admission place recursively. Implementation must resolve
current-loop admission and ownership under I10/H9 without a new API.
No promise of FIFO or starvation freedom follows from await_first;
measure contention and preserve necessary fairness. If FIFO is required,
prove the need for a private waiting order rather than change Core.
Prune completed handles on admission and at shutdown, with bounded
retention (at most three registered handles). Retry backoff is outside
the admitted provider call.

Abstract safety proof: let A be retained nonterminal admitted operations.
Only the atomic admission decision adds an operation when |A| < 3.
Completion removes membership only after actual owned completion (I5).
Cancellation request and observer abandonment do not remove membership.
Inductively |A| <= 3. Actual provider invocations are a subset of
admitted operations, so concurrent local invocations cannot exceed three,
assuming the provider lifetime is correctly represented.

Executed finite abstract state exploration: five labelled requests,
limit three, states waiting/running/cancelling/blocking-SDK-draining/done,
atomic admission, arbitrary eligible transition ordering. Explored
2072 reachable states and 12560 directed transitions, no limit violation.
An early-release mutation allowing cancelled-but-still-running SDK work
to lose its place produced a counterexample: admit 0, cancel 0, release
0 early, admit 1, 2, 3; four actual calls with three registered places.
This is a model check of safety only, not a real Future/Thread test,
fairness proof, or validation of lock implementation. It assumes the
approved terminal-completion contract, not the current runtime.

Native integration acceptance: simultaneous last-place competition
across multiple OS threads and loops; completion between snapshot and
wait; cancellation before admission; admission failure; active
cancellation with held cleanup barrier; noninterruptible SDK call;
provider failure; repeated cancellation; retry without holding a place;
shutdown and no leaks; mixed providers sharing the three places;
contention/fairness and request context; compare throughput against the
current semaphore. Use barriers and fake providers, not paid requests.
Also audit mutable per-model usage reporting under concurrent calls;
admission alone does not guarantee per-request usage identity.

## 4. Benchmarks and acceptance

Reuse root/tests/benchmark_thread.py (3000 operations per path, no startup
in timed region) for local sync/local async/remote sync/remote async.
Adapt only API calls to compare identical outcomes and actual completion.
Measure baseline and candidate on same Mac runner, Python/version,
dependencies and settings; warm up, alternate at least five paired runs,
report all raw samples, median, spread, absolute microseconds and percent.
Separate startup/shutdown, standalone creation/publication/wait, delayed
admission, cancellation request-to-terminal latency with cleanup, group
first/all over existing handles and coroutines, throughput under contention,
memory/allocation and retention, and Do bounded provider concurrency.
Compare O synchronous fast paths separately using existing benchmarks.
Do not compare old early cancellation latency with new actual cleanup
as equivalent operations. Use synthetic provider for deterministic overhead;
separate real API latency from framework cost. Avoid simultaneous runner
jobs and unrequested paid calls. No arbitrary performance threshold is
approved: report repeatable regressions and investigate before merge.

Acceptance: every I1-I10 test passes, no lost capability or false terminal
state, Code/Do admission and cancellation requirements satisfied, no
consumer-level asyncio dependency within the migrated scope, actual
integration checks and benchmark evidence, agent-ready documentation,
owner approval of any necessary API change. Runtime unchanged at plan
publication.
