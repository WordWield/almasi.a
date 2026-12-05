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

## Under discussion

### I4. Terminal outcomes and state

Proposed: a Future is pending until it acquires one of three immutable
terminal outcomes:

- succeeded: a value;
- failed: an exception;
- cancelled: cancellation.

A terminal outcome cannot subsequently change. Multiple consumers can read
the same outcome. Running is an execution state, not a result state; a Future
can exist without an execution (I1).

The proposed state-changing operations are `set_result(value)`,
`set_exception(error)` and `cancel()`. Candidate predicates are
`is_pending()`, `is_succeeded()`, `is_failed()`, `is_cancelled()` and
`is_done()`. Their individual necessity has not been established, and no
new predicate API is approved yet. The invariant itself awaits explicit
owner acceptance.

## Research procedure

Record each newly accepted invariant and public API decision here as the
discussion proceeds. Keep unapproved proposals separate. Establish
necessity before implementation; verify existing capabilities, correctness
and performance before replacing the current contract.
