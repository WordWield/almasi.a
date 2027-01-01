# Async invariants

## Purpose and status

Derive a minimal, exhaustive, symmetrical and understandable architecture for
Thread, Future and asynchronous execution. Intent determines necessity.
Preserve every required capability and essential distinction; introduce no
new operation, state, class or registry without demonstrated necessity.

This is a living architectural research document. Accepted invariants and
API decisions are recorded separately from proposals awaiting owner approval.
It describes the target contract, not a claim that the current implementation
already satisfies it. See [the current Thread contract](architecture.thread.md)
for implemented behavior.

## Accepted invariants

### I1. Future is independent of execution

A Future represents an outcome that may not yet be available. It can exist
without an associated scheduled operation or Thread. A producer publishes
the outcome; a consumer obtains it, synchronously or asynchronously.

An execution may produce a Future's outcome, but an execution is not a
necessary condition for the existence of a Future.

### I2. Symmetry of result retrieval

Synchronous and asynchronous consumers have equivalent result retrieval
capabilities, including a bounded wait. Synchronous waiting may block the
calling OS thread; asynchronous waiting suspends the current execution
without blocking its event loop.

Approved names and call forms:

```python
value = future.get_result(timeout=5)
value = await future.aget_result(timeout=5)
value = await future
```

The asynchronous form uses the same verb-led name with the prefix `a`,
as required by the canonical Knowledge code style. Both forms express the
same intent, take equivalent parameters and yield the same outcome or error.
The timeout limits the consumer's wait, not the producer's execution.

Direct `await future` is owner-approved and delegates to the unbounded
`aget_result()` operation, with the same outcome and independent observation.
The explicit method remains necessary for bounded waiting.

### I3. Waiting and cancellation are independent

A wait belongs to its consumer; the Future's outcome belongs to the Future.
Multiple independent consumers may wait for the same Future.

Expiration of a wait timeout or cancellation of an awaiting coroutine must
not itself cancel the Future or its producer. Other consumers may still
require the outcome. Explicit Future cancellation expresses a distinct
intent and is not implicit in abandoning a wait.

The pre-migration implementation used `asyncio.wrap_future(self)`, which
could propagate observer cancellation. The restored `Future.__await__`
uses only `aget_result()` and must preserve I3.

### I4. One lifecycle status, six possible values

A Future has exactly one authoritative public lifecycle status, initially
FREE. The status describes its associated execution commitment, not
the scheduler's internal phases.

Approved public constants on `a.Future`:

| Constant | Meaning |
| --- | --- |
| `FREE` | No execution commitment is associated with the Future. |
| `ENGAGED` | An execution commitment has been accepted, whether queued, delayed, running or suspended. |
| `CANCELLING` | Cancellation has been requested and its outcome is not yet terminal. |
| `CANCELLED` | Terminal cancellation. |
| `FAILED` | Terminal failure. |
| `SUCCEEDED` | Terminal success. |

Approved public observation API:

- `status`: a read-only property containing one of the six constants.
- `is_done() -> bool`: true exactly for CANCELLED, FAILED and SUCCEEDED.

The predicate is derived from the authoritative lifecycle status, not
maintained independently. Terminal outcomes are immutable. Once terminal, both public result publication
and cancellation leave the outcome unchanged. No separate
public execution status or per-status predicates are required.
ENGAGED deliberately unifies scheduled and executing work; Thread still
owns and distinguishes its internal scheduling phases when necessary.

```python
if future.status == a.Future.SUCCEEDED:
	value = future.get_result()
```

The approved states supersede the earlier four-state result-only model.
The diagram reproduces the owner's reference diagram in editable Mermaid.
Solid arrows represent principal paths; dashed arrows are additional
candidate paths. The exact cancellation transitions are not yet exhaustive
or fully approved.

```mermaid
flowchart TD
    FREE["FREE"] -->|Accept commitment| ENGAGED["ENGAGED"]
    ENGAGED -->|Request cancellation| CANCELLING["CANCELLING"]
    ENGAGED --> SUCCEEDED["SUCCEEDED"]
    ENGAGED --> FAILED["FAILED"]
    CANCELLING --> CANCELLED["CANCELLED"]
    FREE -.-> SUCCEEDED
    FREE -.-> CANCELLED
    FREE -.-> FAILED
    CANCELLING -.-> FAILED
    classDef free fill:#e9edf2,stroke:#64748b,color:#18212d
    classDef engaged fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef cancelling fill:#ffedd5,stroke:#d97706,color:#431407
    classDef succeeded fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef failed fill:#fee2e2,stroke:#dc2626,color:#450a0a
    class FREE,CANCELLED free
    class ENGAGED engaged
    class CANCELLING cancelling
    class SUCCEEDED succeeded
    class FAILED failed
```

### I5. Terminal outcome implies actual completion

For a Future representing an admitted execution, a terminal outcome is
published only after that execution and its owned cleanup have ended, or
after admission has been irrevocably withdrawn before execution begins.
CANCELLING is nonterminal. An independent Future with no associated
execution may resolve directly.

Individual and group completion observers can observe the same terminal
event. A separate completion notification is not required by this
contract. A wait timeout remains independent of cancellation (I3).

### I6. Cancellation of an engaged Future is cancellation of its execution

An engaged Future cannot be cancelled independently of the execution it
represents. Explicit cancellation must request termination of the associated
execution through its owner, without requiring the consumer to know that
owner. CANCELLED may only be published once cancellation is confirmed and
the execution has ended, including its owned cleanup, or has been
irrevocably prevented from starting. A standalone FREE Future has no
associated execution to cancel and may be cancelled directly.

The Future transports cancellation intent; its producer owns execution and
its termination. Engagement must establish a reliable cancellation route
before exposing ENGAGED. No cancellation request can be lost in the interval
between admission and native Task creation.

This does not imply that arbitrary running synchronous code can be forcibly
interrupted or that every cancellation request necessarily succeeds. The
outcome of cancellation suppression, concurrent success and cleanup failure
remains to be established. No new public transition method or signature
is approved yet.

### I7. Cancellation has no wait timeout parameter

The owner approved removal of `timeout` from the cancellation API.
Timeout remains a parameter of result retrieval under I2. The cancellation
exception parameter, return value, blocking semantics, asynchronous form
and group cancellation contract are not finalized by this decision.

### I8. Unified group waiting

The owner approved extending `a.await_all(*operations)` and
`a.await_first(*operations)` to accept existing Futures and coroutine
objects, including mixed inputs and coroutine calls such as
`future.acancel()`. The owner subsequently approved `a.cancel_all(*futures)` as the composition of these operations.
Asyncio is an implementation dependency of Future and Thread, not an API
that Almasi consumers must use. Existing native Future/Task interoperability
is not removed by this decision. Waiting must preserve I3 and I5.

The exact returned handle representation, coroutine execution ownership,
abandoned group lifetime and duplicate handling are specified as a proposal
in H9, pending owner approval.

### I9. Result values are independent of their types

The owner rejected public `set_exception()`. The producer publishes an
ordinary successful value through `set_result(value)`, including when
that value is an exception object. The value's type does not determine
the lifecycle status. Explicit cancellation uses the cancellation API,
which may carry a reason; an actual exception raised by owned execution
is published internally by its execution owner as FAILED. No public
failure-publication method or exception keyword on set_result is required.
The exact cancellation signature, reason semantics and publication
authority for engaged Futures remain to be finalized.

### I10. Approved minimal public API

The owner approved the complete target surface below. This decision
supersedes earlier candidate signatures and pending API decisions in I6-I9
and the research history, but does not approve unspecified implementation
details.

Future:
- `Future()`: independent FREE result.
- `status`: read-only lifecycle coordinate with the six I4 constants.
- `is_done()`: derived terminal predicate.
- `set_result(value)`: publish a successful value of any type (I9) from FREE,
  return None; a terminal Future ignores subsequent publication attempts.
  ENGAGED and CANCELLING reject external publication with RuntimeError.
  Competing publication and cancellation of a standalone Future establish
  one immutable terminal outcome; later attempts do not raise solely because
  the outcome is already terminal.
- `get_result(timeout=None)`, `aget_result(timeout=None)`: equivalent
  synchronous/asynchronous result retrieval (I2-I3). `await future` is the
  native spelling of unbounded asynchronous retrieval; it is not execution
  admission or cancellation.
- `cancel(exception=None)`, `acancel(exception=None)`: request cancellation
  and wait for actual terminal outcome, return None. The optional exception
  is a cancellation reason, not arbitrary exception injection into execution.
  No timeout parameter. Status reports actual outcome, not intent.

Thread:
- `Thread(daemon=False)`: independent execution destination. The owner approved
  the optional boolean daemon parameter: a created worker with daemon=True
  does not keep the interpreter alive. False remains the default. Adopted
  native threads retain their existing daemon status. Explicit stop/astop
  still drain work; daemon status alone does not guarantee cleanup. Resource
  owners requiring cleanup must arrange it before interpreter finalization.
- `get_main()`, `get_current()`: class methods returning canonical main
  and current destinations respectively.
- `start()`: launch a new destination once; subsequent calls while started
  are no-ops. Starting a stopping or stopped destination raises an error.
  Preserve worker and adopted-thread behavior on initial start.
- `run(operation, *args, delay=0, **kwargs)`: admit callable and return
  its Future, preserving pre-start admission, finite nonnegative delay,
  thread affinity, and direct synchronous execution. A returned Almasi Future
  remains an ordinary result value, not a transferred execution. Valid submissions after
  shutdown admission closes return terminal CANCELLED Futures, without
  execution. Invalid arguments still raise synchronously. Owner approved
  after the native baseline/candidate experiment in PR #74.
- `stop()`, `astop()`: request shutdown and wait for completion externally;
  when invoked on the destination itself, request shutdown and return,
  because an operation cannot await its own termination.

Group operations: `a.await_all(*operations)`, `a.await_first(*operations)`
accept Futures and coroutines (I8). Preserve the done/pending result shape.
Both accept keyword-only `timeout=None` (seconds), limiting observation only.
Expiration returns the current done/pending partition without raising
or cancelling operations. Neither cancellation option is triggered by expiration;
an explicitly authorized drain after first completion or observation failure
still waits for actual termination. None preserves indefinite waiting.
Both accept keyword-only `cancel_on_error=False` to cancel and drain unfinished
handles when observation raises, then propagate its original exception.
First additionally accepts `cancel_others=False` to cancel and drain remaining
handles after first completion; its returned partition then contains all
handles in done and none pending. Individual operation failures remain
outcomes, not observation errors. Default independent observation is unchanged.
Only pass handles the caller is authorized to cancel; invalid groups are
rejected before cancellation. Repeated observer cancellation cannot abandon
an authorized cancellation drain.
H9 remains the detailed normalization proposal; native handle interoperability
requires consumer audit. `await a.cancel_all(*futures) -> None` composes await_all over acancel
coroutines. Pass only authorized Almasi Futures, excluding self and cyclic dependencies.

No public on_cancel constructor parameter, engage, add_done_callback,
set_exception, exception, running, cancelled, done, or other native protocol aliases.
Producer-only completion of engaged executions must be enforced internally.
No public asyncio dependency in Almasi consumers; Future and Thread own
asyncio mechanisms. Existing uses must be migrated rather than concealed.

The precise cancellation exception retrieval behavior, cancellation races,
self-cancellation wait behavior, coroutine admission on foreign loops and
native task alias identity remain implementation-contract questions.
Resolve before coding the affected path; obtain owner approval for any
additional public capability or changed public semantics.

### I11. Canonical handle of the current execution

Owner-approved addition to I10: `a.Future.get_current() -> a.Future | None`.
Return the same engaged (or cancelling) Future already representing the
current Core operation. If the current native Task has no Core Future,
associate it lazily with one using the existing Thread ownership mechanism.
Return None if neither a Core callable nor a native Task is executing.
No new execution is scheduled. A Future can still exist independently of
execution (I1). The existing terminal, observer and cancellation contracts
(I2-I9) apply to adopted Tasks; an external event loop retains responsibility
for its lifetime. Identity covers the whole native Task, not its individual
awaited coroutines. Existing native handle group interoperability is unchanged.

## Research history and open decisions

H6 and H7 through H7.5 preserve the derivation of I4-I6. Earlier candidate
status names and statements of pending state-model approval are historical
and superseded by the accepted invariants. Unresolved transition and
implementation questions remain open.

### H5. Future as the canonical bidirectional operation reference

A Future returned by Thread.run should allow the consumer to request
cancellation without knowing the Thread or the native execution mechanism.
Thread retains ownership of scheduling and execution. Future communicates
the outcome to consumers and cancellation intent to the producer. A standalone
Future has no necessarily associated scheduled execution (I1).

Prefer one canonical Future for the final outcome of each independently
scheduled operation, shared by any number of consumers. Independent
intermediate or external results may require their own standalone Futures.
The exact cancellation API, publication authority and handling of an already
existing native Task returned by several operations remain under discussion.

### H6. Unify terminal outcome with actual execution completion

Proposed: for an operation scheduled through Thread.run, the Future becomes
terminal only after the operation has ended, including its owned cleanup,
or its admission has been irrevocably withdrawn before it begins.
A cancellation request is not itself a terminal outcome. While cancellation
and cleanup are in progress the result remains PENDING. Standalone Futures
without an associated execution can be resolved directly.

If accepted, this would remove the need for a second execution-completion
notification, its lazy allocation and synchronization, and the result-versus-
completion selection mechanism in the current Future implementation.
A cancellation request still needs an internal representation and reliable
delivery, including cancellation before start and concurrent cancellation
and publication. Group waiting (all/first) remains a necessary capability;
it can observe the same terminal outcome signal as individual waiting.

Source review: current Core tests explicitly require immediate result
cancellation even while cleanup continues and before Thread.start. These
are existing contract tests, not proof that early terminal publication is
an essential application requirement. Bus needs cleanup before releasing
its communication state; Server needs actual transport completion; HTTP
needs completion of the delivery/disconnect race; MCP requires completion
of its owned lifetime. No independent application requirement for premature
terminal publication was established in the inspected code. The search is
not exhaustive across all repositories or unmerged branches.

Open decisions: nonblocking cancellation request versus blocking/async
cancellation that waits for confirmation; cancellation that loses a race
with successful completion; exceptions during cleanup; noninterruptible
synchronous operations; cancellation before a Thread starts; and migration
of existing callers. No new public methods or semantic changes are approved
by this hypothesis.

### H7. Unified lifecycle status

Owner proposal following H6: use one public status coordinate to express
the lifecycle of a Future and its associated execution, rather than only
the presence of a terminal result.

Candidate constants:

| Status | Meaning |
| --- | --- |
| PENDING | Awaiting execution admission/start or a standalone outcome. |
| EXECUTING | Associated operation is executing, including suspended awaits. |
| CANCELLING | Cancellation has been accepted/requested; termination is not yet confirmed. |
| CANCELLED | Cancellation is the terminal outcome and owned execution has ended or been irrevocably withdrawn. |
| FAILED | Terminal failure. |
| SUCCEEDED | Terminal successful outcome. |

Retain the single read-only status property and is_done() predicate.
The latter is true exactly for CANCELLED, FAILED and SUCCEEDED.
A standalone Future can transition directly from PENDING to a terminal
outcome without an execution. A queued operation may be cancelled before
it starts. No separate public execution-state predicates are proposed.

This proposal would supersede the result-only status model of I4 if
accepted together with H6. EXECUTING must justify its public necessity:
does a real consumer need to distinguish queued from active operations,
or is that distinction only needed by the internal scheduler?
CANCELLING likewise exposes the accepted cancellation request without
implying completed cleanup. Resolve cancellation races, cleanup failures,
and the effect of cancellation suppression before finalizing transitions.
No runtime changes have been made.

### H7.1. Necessity of public EXECUTING

A standalone Future starts in PENDING and never enters EXECUTING.
PENDING therefore necessarily means awaiting an outcome, not exclusively
awaiting execution start. A standalone Future without a cancellation
acknowledgment obligation may also cancel directly to CANCELLED.

Source review of Core Thread, Bus Request/Response, HTTP StreamResponse,
MCP SDK, Server/Uvicorn and Do Runner/Agent/Flow did not establish a
consumer requirement to distinguish queued from started operations.
Application readiness is distinct from execution start and cannot be
represented by EXECUTING. Scheduler admission still requires internal
knowledge of whether execution has started.

Candidate simplification: omit public EXECUTING and let PENDING represent
every unresolved outcome before cancellation is accepted, regardless of
whether the operation has started. Preserve the necessary internal
admission/cancellation distinction. This is a proposal, not an approved
change to the lifecycle model. The source review is focused, not exhaustive;
diagnostic and scheduling-observation use cases remain to be considered.

### H7.2. Interpret status through the represented operation

Owner observation: all lifecycle statuses describe the operation represented
by the Future, not merely the Future as an isolated result container.
EXECUTING should not be rejected solely because it describes the producer:
the same objection would apply to the other operation lifecycle statuses.
The meaningful distinction is between an operation awaiting start, an
operation in progress, and an operation undergoing cancellation.

A standalone Future remains a valid means of communicating an independently
produced outcome (I1), such as a Bus reply. It need not own or know a local
Task. Its producer may not expose the start or cancellation acknowledgment
of the represented operation. Do not invent an execution to represent it.
Whether standalone Futures need explicit lifecycle transitions beyond
PENDING and terminal outcomes remains under discussion.

The six-state model remains a candidate pending final owner approval.
No additional status coordinate, public predicates, or runtime changes
are introduced by this observation.

### H7.3. Distinguish creation from scheduling

Owner observation: PENDING is misleading for a newly constructed standalone
Future when no execution has been assigned or scheduled.

Candidate names: CREATED for a Future without an assigned execution,
SCHEDULED for an operation accepted for future execution but not yet
started, and EXECUTING for an operation that has started. Retain CANCELLING
and the terminal outcomes CANCELLED, FAILED and SUCCEEDED.

Whether CREATED and SCHEDULED both require public representation remains
open. A standalone Future may be awaiting an external result even without
a local Task; creation does not imply that an external producer is idle.
Do not infer an unobserved producer's execution state. These names and the
seven-state model are proposals, not approved changes to I4.

### H7.4. Necessity of CREATED versus SCHEDULED

Thread.run accepts an operation before Thread.start and supports delayed
execution. Therefore admission and actual invocation are independently
observable lifecycle facts. A newly constructed standalone Future has no
such admission commitment, while a scheduled Future does. The distinction
also identifies whether cancellation must withdraw an admitted operation
or merely resolve a standalone outcome. Cancellation of a queued operation
may reach CANCELLED directly if admission has been irrevocably withdrawn.

SCHEDULED describes admission to an execution destination, not creation
of the Future or the native Task used to implement a delay. EXECUTING
begins when the represented operation actually starts, not when its
delay wrapper starts. CREATED describes only the absence of an associated
scheduling commitment known to the Future; it does not assert that an
external producer is idle.

The existing Thread contract establishes that these facts differ. No
current consumer requiring a public distinction between CREATED and
SCHEDULED was established in the focused source review. If the target
status is intended to faithfully communicate the represented lifecycle,
retaining both states is coherent and avoids calling an unassigned Future
scheduled. No separate status coordinate is required. Whether the public
distinction is necessary remains for owner approval.

### H7.5. FREE and ENGAGED: lifecycle of the commitment

Owner proposal: FREE replaces CREATED, and ENGAGED unifies SCHEDULED
and EXECUTING. This models the commitment to produce an outcome instead
of exposing the scheduler's internal phases.

Candidate statuses:

| Status | Meaning |
| --- | --- |
| FREE | No execution commitment is associated with the Future. |
| ENGAGED | An execution commitment has been accepted, whether queued, delayed, running or suspended. |
| CANCELLING | Cancellation has been requested/accepted and its outcome is not yet terminal. |
| CANCELLED | Terminal cancellation. |
| FAILED | Terminal failure. |
| SUCCEEDED | Terminal success. |

A standalone Future can initially be FREE and transition directly to a
terminal outcome. A Future returned by Thread.run is engaged upon
admission unless it has already reached a subsequent state. FREE does not
assert that an external producer is idle. Whether an external producer
can explicitly engage a standalone Future, and which component owns that
transition, remain open questions.

The existing source review (H7.1, H7.4) established no concrete consumer
requirement for a public distinction between queued and started execution.
Thread must still preserve the internal admission/start distinction to
prevent cancelled work from starting, deliver cancellation to active
awaitables, and avoid treating noninterruptible synchronous work as
finished. Delays and pre-start scheduling remain supported.

This removes a public lifecycle distinction without removing the
underlying capability. Keep one authoritative public status and derive
is_done() from the three terminal states. The exact cancellation
transitions, including cancellation suppression, cleanup errors and
withdrawal before start, are not yet approved. The six-state model is
a candidate, not a replacement of accepted I4 until owner approval.
No runtime changes have been made.

### H8. FREE to ENGAGED: accepting the producer commitment

Thread.run currently constructs a Future, marks it tracked, and schedules
the callable. The native cancellation callback is attached later, when
the awaitable is adopted. The accepted contract requires a cancellation
route from admission onward, even before a native Task exists.

The transition must establish the producer commitment and its cancellation
route atomically with respect to cancellation and outcome publication.
The producer retains responsibility for scheduling, withdrawal, cancellation
delivery and terminal publication. A Future must not need a Thread or
native Task reference specifically.

Candidate minimal mechanism: the producer supplies a cancellation callable
at engagement; Future delivers cancellation intent through that callable.
Thread.run could perform engagement internally. The callable must address
the admitted operation even before the operation starts and be released
when no longer needed. Do not add a second execution registry or separate
Execution class without demonstrated necessity. This is a candidate
mechanism, not an approved API.

Bus demonstrates the boundary: the local request exchange scheduled by
Thread can have an engaged Future. The standalone reply Future currently
does not have a remote cancellation protocol. It must not claim to control
remote execution until the corresponding cancellation capability exists.
The current reply timeout merely stops waiting for the remote result.

Open question: whether engagement should be exposed as a general producer
operation for external producers, or remain an internal Thread operation
until such producers need it. Establish publication authority and the
precise cancellation API before implementation.

### H9. Normalize coroutine inputs to canonical Future handles

Candidate: group waiting returns the existing pair (done, pending) of
sets of Almasi Future handles. An existing Almasi Future is preserved by
identity; a coroutine is admitted once on the calling execution loop and
represented by one engaged Future. Repeated references to the same coroutine
within one call are normalized once; a coroutine already consumed elsewhere
cannot be submitted again. Existing native handles remain accepted on their
own loop; preserving their identity in the returned sets is the preferred
compatibility rule, so those sets may also contain native handles when
explicitly supplied. No coroutine is returned as a result handle.

Both functions share normalization and terminal observation. All waits for
all; first waits for at least one, and returns every handle terminal at the
partition observation point. Empty input returns two empty sets. Neither
raises an individual operation's outcome error nor implicitly cancels
pending work. Outcomes are retrieved from the returned handles. The group
wait's cancellation does not cancel admitted operations; the execution
destination retains them until terminal publication, even if the group
waiter disappears. This requires an explicit owner for coroutine admission
on the calling loop, including foreign-loop interoperability; do not
silently run them on a different thread or invent a registry before
examining existing ownership. Validate the whole input group before
admitting work where possible. A caller needing handles after abandoning
a group wait should submit operations explicitly with Thread.run first.

Open implementation questions: native handle adoption and duplicate
execution identity across groups, loop shutdown, callback errors, and
avoiding additional tasks for existing Future observation. No new public
class or API is proposed. The proposal preserves existing done/pending
shape rather than adopting gather-style ordered result lists. The exact
cancellation API, publication authority and constructor engagement remain
separate decisions. No runtime changes have been made.

## Research procedure

Record each newly accepted invariant and public API decision here as the
discussion proceeds. Keep unapproved proposals separate. Establish
necessity before implementation; verify existing capabilities, correctness
and performance before replacing the current contract.

## Accepted one-shot Thread execution

Owner-approved addition to I10: `await a.Thread.run_in_thread(method, /, *args, **kwargs)`
(classmethod), directly aliased as `a.run_in_thread`. The operation owns one
fresh worker and its full shutdown. All callable arguments are forwarded;
results and errors propagate only after actual worker termination. Cancellation,
including repeated cancellation during shutdown, cannot abandon that worker.
Running synchronous code must finish naturally. Existing Thread and Future
contracts remain unchanged; no executor pool or new lifecycle object is required.

## Accepted asynchronous pause

Owner-approved addition to I10: `await a.sleep(delay, result=None)`, a direct
alias of asyncio.sleep. Suspension belongs to the current asynchronous
execution, not a Thread instance or a separate Future. Preserve native delay,
result, cancellation and zero-delay yielding semantics; introduce no additional
scheduler, operation or lifecycle. Thread.run retains independent delayed
execution. See architecture.thread.md for usage and constraints.

## Lifetime Future: Thread

A successful `Thread.start()` returns the existing canonical lifetime Future. Repeated starts of a running Thread return the same handle. For an adopted Thread, the initial start retains its blocking serving contract and returns the handle after retirement. Cancellation of the lifetime requests the same loop shutdown as stop; terminal success follows cleanup and loop closure. Waiting on one's own Thread lifetime from inside its execution is rejected. Ordinary operation Future semantics remain unchanged.

### Root operation identity

The owner-approved `Thread.start(operation=None)` uses the existing Thread lifetime as the optional root's canonical Future. The root remains able to execute and await dependent work during its cancellation cleanup. Its terminal outcome is published after the remaining owned operations drain and the loop closes. The existing external stop and join behavior is retained. `run_in_thread()` uses this same root operation contract.

## Accepted unmanaged synchronous callback

The owner approved `Thread.defer(operation, /, *args) -> None` on 2027-01-01. It posts a synchronous callback on the already started owned event loop without a Future, admission lock, or new queue. It is safe for weak-reference callbacks within critical sections. It raises RuntimeError when not serving and provides no shutdown completion guarantee. Use run for managed execution. DataManager's weakref and closed-loop retirement use this operation; committed Resource updates remain synchronous.
