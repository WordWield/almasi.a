# Architecture: Thread and Future

The owner-approved public contract is defined by
[invariants.async.md](invariants.async.md), I1-I11. Thread owns execution
admission and termination; Future owns one immutable terminal outcome and
independent observation. Neither consumer needs to use asyncio directly.

## Future

`a.Future()` constructs an independent, initially FREE outcome. The public
status constants are FREE, ENGAGED, CANCELLING, CANCELLED, FAILED and
SUCCEEDED. The read-only `status` property is authoritative; `is_done()`
is true exactly for the last three terminal outcomes.

- `set_result(value)` publishes a successful value from a FREE Future,
  including None and exception objects, and returns None. A terminal Future
  ignores later publication attempts, just as it ignores cancellation.
  Competing publishers and cancellation of a standalone Future establish
  one terminal outcome atomically; later attempts do not change it or raise
  solely because it is terminal. ENGAGED and CANCELLING reject external
  publication with RuntimeError: only the execution owner may publish its
  actual outcome. This operation is safe across threads.
- `get_result(timeout=None)` and `await aget_result(timeout=None)` return
  the same successful value or raise the terminal exception. Timeout is a
  consumer-local duration in seconds; expiration raises TimeoutError and
  does not cancel or change the producer. None waits indefinitely. Use
  asynchronous retrieval for a pending result in an event loop. `await future`
  delegates to `aget_result()` without a timeout and preserves independent
  observation.
- `cancel(exception=None)` and `await acancel(exception=None)` request
  cancellation and wait until the actual outcome is terminal, returning
  None. Cancellation of an asynchronous cancellation caller propagates only after the actual terminal outcome. Ordinary result observation remains independently cancellable. The optional exception is a BaseException instance, not injection
  into the operation. The first cancellation request supplies the reason.
  A CANCELLED outcome raises that reason on retrieval, or the native
  cancellation exception if none was supplied. Repeated cancellation of
  terminal outcomes leaves them unchanged. A synchronous operation that
  finishes successfully despite a cancellation request is SUCCEEDED;
  an exception raised by its execution is FAILED unless it is native
  cancellation. A coroutine can suppress cancellation and succeed or
  raise a failure during cleanup.
- Cancelling an individual waiting coroutine is not cancellation of its
  producer. Explicitly request cancellation to terminate an execution.
  Direct self-wait and self-cancellation that would await the same
  operation are rejected. Do not create cyclic dependencies between
  operations. A running synchronous callable cannot be forcibly stopped.

```python
from almasi import a

future = a.Future()
future.set_result(ValueError('ordinary value'))
assert isinstance(future.get_result(), ValueError)
```

- `a.Future.get_current() -> a.Future | None` returns the canonical handle
  of the current Core callable or native asynchronous Task. A Task created
  outside Core is associated with an engaged Future on the first call, without
  scheduling another Task. Further calls in the same execution return that
  object, including across awaits. An ordinary synchronous caller or unmanaged
  loop callback returns None. The returned Future observes the entire native
  Task, not just the calling coroutine or function. Use it from another
  execution to cancel or await actual termination; waiting on or cancelling
  oneself is rejected. The native loop remains responsible for its lifetime
  and must drain its tasks before closure.

```python
from almasi import a

async def operation():
	current = a.Future.get_current()
	assert current is a.Future.get_current()
	return 1
```

## Thread

`Thread(daemon=False)` creates a destination without launching it. A created
worker with `daemon=True` does not keep the Python process alive. The default
is non-daemon. Adopted OS threads retain their native daemon status. Daemon
workers have the same explicit `stop()` / `astop()` contract, but process exit
alone does not drain their operations. Resource owners must explicitly stop
them before interpreter finalization. `get_main()`
returns the canonical main OS thread destination; `get_current()` returns
the calling OS thread's canonical destination, adopting an external OS
thread lazily. Neither getter starts a thread or allocates an event loop.

- `start(operation=None) -> Future` launches a new destination once and returns its canonical lifetime. An optional zero-argument callable may return a value or an awaitable. It is the root operation, admitted using the Thread's own Future, not a separate operation Future. Normal return or failure initiates retirement; cancellation requests termination of the root first, leaving the destination available for its cleanup. Remaining work is retired only after the root ends. The root result, failure or cancellation is published after loop closure. A running destination accepts repeated parameterless `start()` only. The handle becomes terminal after the owned loop drains and closes. Cancelling it requests the same graceful shutdown as `stop()`; successful shutdown yields `None`. A created worker launches its
  owned loop and returns; an adopted OS thread serves its own loop until
  shutdown. Repeated calls while started return immediately without
  launching another loop, including calls from the destination itself.
  A stopping or stopped destination cannot be restarted. The initial start
  of an adopted destination must occur on its own OS thread outside a
  running event loop.
- `run(operation, *args, delay=0, **kwargs)` returns a Future. An admitted
  operation is engaged unless already terminal. If the destination is
  stopping or stopped, a valid submission returns a terminal CANCELLED
  Future without invoking the callable or scheduling work. Invalid callable
  or delay arguments still raise synchronously. A returned Future alone
  does not establish admission.
  It accepts a callable returning a value or awaitable; work can be queued
  before start. Delay is a finite nonnegative duration in seconds measured
  from submission. The name delay is reserved; use functools.partial to
  bind an operation's own delay argument.
- `defer(operation, /, *args) -> None` schedules a synchronous callable on
  the already started Thread's owned loop, including from a weakref callback.
  It does not acquire Thread's admission lock, allocate a Future, or register
  a managed operation. The callable must not return an awaitable. Exceptions
  from execution are reported by the native loop's exception handler. Before
  startup or after admission stops it raises RuntimeError; concurrent shutdown
  can discard a queued callback. Use `run()` for managed completion,
  cancellation, delayed work, or pre-start admission. Do not wait for callback
  execution while holding resources it requires.
- `stop()` and `await astop()` stop accepting work, cancel admitted
  operations, drain owned cleanup and close the owned loop. The destination
  must have started. External callers wait; a caller inside the destination
  requests shutdown and returns, as it cannot await its own termination.
  Repeated stop after start is harmless. External asynchronous shutdown drains and joins the worker before propagating cancellation of its caller. Synchronous work already running
  must return or raise. Stop never closes an externally owned loop.

A local submission on an adopted OS thread with an already running foreign
loop uses that loop, not a dormant new one. This is borrowed execution, not
a transfer of loop ownership. The external loop owner must keep its loop
alive until its admitted operations have completed or been explicitly
cancelled; closing an arbitrary external loop without draining work is
outside Core's control. Remote submissions use the destination's owned
loop, including pre-start queuing. Use a managed Thread for cross-thread
scheduling; do not assume a foreign loop is a remotely started destination.

An Almasi Future returned by a callable remains an ordinary result value,
even though it is awaitable. Its existing identity and producer are retained.
A returned native Future/Task on the destination loop transfers execution
ownership to the submitted operation while active. A native Task already
associated with an engaged Future (including by get_current()) cannot be
claimed by another submission; the second fails without cancelling the first. A raw coroutine must be fresh and exclusively transferred, not
already submitted to another Task or loop. Generic awaitables must obey
their native execution and cleanup contract. Explicitly supplied native
handles in group waiting are observed, not adopted.

```python
from almasi import a

worker = a.Thread()
worker.start()
try:
	assert worker.run(pow, 2, 3).get_result(timeout=5) == 8
finally:
	worker.stop()

main = a.Thread.get_main()
main.run(main.stop, delay=1)
main.start()
```

## One-shot execution

`await a.run_in_thread(method, /, *args, **kwargs)` is a direct alias of
`a.Thread.run_in_thread`, a classmethod. It creates one independent worker,
executes the callable (including a returned fresh awaitable), and returns its
value or raises its exception after stopping and joining that worker.
All operation arguments, including `delay` and `method` keywords, are forwarded.
The method itself is supplied positionally. The operation must not depend on
the caller's loop or thread-local state. No executor pool or persistent worker
is exposed.

Caller cancellation requests shutdown and waits for actual worker retirement,
even if cancellation is repeated during shutdown. Running synchronous code
cannot be interrupted and must finish before cancellation is propagated.
This does not cancel arbitrary remote or detached work.

```python
from almasi import a

async def calculate():
	return await a.run_in_thread(pow, 2, 3)
```

## Current execution pause

`await a.sleep(delay, result=None)` directly aliases the native asyncio sleep
coroutine. It suspends only the calling asynchronous execution for a duration
in seconds, without blocking its OS thread or creating another Core operation.
It works inside a managed Thread or an existing native event loop. Zero delay
(and native nonpositive delay) yields control to the loop. Use finite
nonnegative durations for portable code; native argument handling is preserved.
The optional result is returned unchanged, defaulting to None. Cancellation
interrupts the pause in the current execution; it does not cancel unrelated
operations. Use `Thread.run(operation, delay=...)` for independently scheduled
work or a deadline that needs a separate Future.

```python
from almasi import a

async def pause():
	await a.sleep(0.05)
```

## Group waiting

`await a.await_all(*operations)` and
`await a.await_first(*operations)` return sets `(done, pending)` of
handles. Existing Almasi Futures retain identity across threads. Fresh
coroutines are admitted on the calling loop and represented by engaged
Futures. Native Future/Task handles on the calling loop retain identity.
Duplicate inputs in one call are normalized once. Empty input returns
two empty sets.

Group waiting does not raise individual result errors. First mode waits
for at least one terminal result. All mode waits for every result.
Both accept keyword-only `timeout=None`, a duration in seconds. None waits
without a deadline; zero or a negative duration checks the current partition
without waiting for completion. Expiration returns the actual `(done, pending)`
partition without raising TimeoutError or cancelling operations. Fresh
coroutines are still admitted and their handles remain available in the result.
An expired wait does not trigger either cancellation option. If first
completion occurs before the wait expires, an explicitly authorized
`cancel_others=True` still drains actual termination, even past the deadline.

Both accept keyword-only `cancel_on_error=False`: by default cancellation
of the observer leaves the operations independent. When enabled, an
exception during observation of a validated group requests cancellation
of unfinished handles, waits for actual termination and raises the original
exception. Invalid input is rejected before admission or cancellation.
First mode additionally accepts `cancel_others=False`. When enabled,
after first completion it cancels unfinished handles and drains them before
returning the final terminal partition `(all handles, empty set)`. Cancellation
of the observer during this drain is propagated only after termination.
A terminal handle's outcome is never changed; cancellation may be suppressed
by execution or finish with failure. Supply only handles you are authorized
to cancel, including native handles on the current loop. Neither option
changes how operation failures are retrieved.
Read each result separately. `await a.cancel_all(*futures) -> None` composes `await_all` and `acancel()`.
Supply only Almasi Futures you are authorized to cancel, excluding your own
Future and executions depending on your completion. If the caller is cancelled,
admitted cancellation operations continue independently.

```python
from almasi import a

async def finish_requests(futures):
	await a.cancel_all(*futures)
	# Actual outcomes are terminal, including owned cleanup.
```

The completion contract covers the admitted operation and cleanup it owns,
not arbitrary detached work, remote requests continuing beyond their local
transport, or a foreign event loop that is closed without draining work.

## Implementation and performance

Thread retains the admitted operation and its queued handle or native
awaitable until retirement. Admission and terminal publication share one
lock with an engaged Future. Independent Futures have their own lock.
An operation withdrawn before execution is terminal immediately, even
before the destination starts. Running work publishes only after return,
raise or actual native completion. CANCELLING is not terminal. One
terminal publication wakes independent synchronous and asynchronous
observers. Synchronous wait conditions and asynchronous observers are
allocated only when needed; ready results do not allocate observers.
Direct synchronous execution creates no Task.

Normal native coroutines use the destination loop's create_task; generic
awaitables use native adaptation. With a custom task factory, the original
coroutine temporarily supplies execution identity before Task creation
returns, so eager execution cannot create a second handle. Cancellation delivery and execution run
outside the admission lock. Native callbacks belong to their owning loop.
Thread's asyncio.Runner owns closure of its managed loop and its native
shutdown. External loop lifetimes remain external.

Use the native CI suite and paired benchmark-thread runs to verify changes.
The approved API is intentionally incompatible with the previous inherited
concurrent.futures.Future public methods. Downstream consumers must migrate
their retrieval, cancellation and shutdown before adopting this revision;
see [plan.async.md](plan.async.md).
