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
  generation. This is a distinct bounded admission requirement, not
  equivalent to await_all. Establish whether limit is shared by all
  models or per provider, preserve existing effective policy and test
  max three concurrent calls, fairness as required, cancellation while
  queued, no leaked slots and loop/thread ownership. Consider natural
  owner (Model/Llm admission) and existing facilities before proposing
  any additional primitive. This is an explicit unresolved coverage gap
  for the no-asyncio consumer rule.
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
