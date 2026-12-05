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
```

The asynchronous form uses the same verb-led name with the prefix `a`,
as required by the canonical Knowledge code style. Both forms express the
same intent, take equivalent parameters and yield the same outcome or error.
The timeout limits the consumer's wait, not the producer's execution.

The names are approved for the target API; the implementation and migration
of existing inherited methods are not yet performed.

### I3. Waiting and cancellation are independent

A wait belongs to its consumer; the Future's outcome belongs to the Future.
Multiple independent consumers may wait for the same Future.

Expiration of a wait timeout or cancellation of an awaiting coroutine must
not itself cancel the Future or its producer. Other consumers may still
require the outcome. Explicit Future cancellation expresses a distinct
intent and is not implicit in abandoning a wait.

The current implementation of `Future.__await__` uses
`asyncio.wrap_future(self)`, which can propagate cancellation to the underlying
Future. This is a known mismatch with the accepted target invariant.
The migration must address all result-waiting paths and verify the effect
on existing callers that rely on cancellation propagation.

### I4. One result status, four possible values

A Future has exactly one result status, initially `PENDING`. It can
transition once to one of three immutable terminal outcomes. Execution
state (including running and cleanup) is independent of result status.

Approved public constants on `a.Future`:

| Constant | Meaning |
| --- | --- |
| `PENDING` | No terminal outcome yet. |
| `SUCCESS` | A value has been published. |
| `FAILURE` | An exception has been published. |
| `CANCELLATION` | The result has been cancelled. |

Approved public observation API:

- `status`: a read-only property containing the current result status,
  one of the four constants.
- `is_done() -> bool`: a predicate returning whether the status is
  terminal, equivalent to `status != a.Future.PENDING`.

The predicate is derived from the authoritative outcome state, not
maintained as independent state. Do not introduce separate predicates
for each status.

```python
if future.status == a.Future.SUCCESS:
	value = future.get_result()

if future.is_done():
	# The result has a terminal outcome, not necessarily a successful value.
	...
```

The existing outcome-producing operations are `set_result(value)`,
`set_exception(error)` and `cancel()`. Their detailed target contracts
remain to be established. Constant representation and migration of inherited
native methods remain implementation questions; no compatibility aliases or
additional public predicates are approved by this decision.

## Under discussion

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

## Research procedure

Record each newly accepted invariant and public API decision here as the
discussion proceeds. Keep unapproved proposals separate. Establish
necessity before implementation; verify existing capabilities, correctness
and performance before replacing the current contract.
