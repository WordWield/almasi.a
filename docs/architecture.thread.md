# Architecture: Thread

`a.Thread` is an independent execution destination, owning exactly one OS
thread and one asyncio event loop. It is a native Core primitive in
`lib/thread.py`, exported directly by `a.py`. There is no service, registry
of workers or dependency on an active application.

## Public contract

- `Thread()` creates a worker destination without launching it. Its optional
  thread argument is reserved for internal creation of the canonical main
  destination; consumers obtain it through `get_main()`. The canonical main
destination is constructed once with the existing native main thread;
  callers use `get_main()` instead of constructing another main destination.
  No event loop is allocated until the first `run()` or `start()`.
- `Thread.get_main()` returns the canonical destination for the process's
  existing main OS thread. It does not select the calling thread.
- `Thread.get_current()` returns the destination for the calling OS thread.
  It returns `get_main()` on the main thread, the owning destination inside a
  worker, and lazily creates one wrapper for a foreign Python thread. It never
  launches an OS thread or allocates an event loop. Thread-local storage owns
  this association; there is no shared thread registry.
- `start() -> None` launches the worker and returns immediately; queued work
  runs when its loop starts. On an adopted destination, including the main
  thread, it must be called on that existing OS thread and blocks there until
  shutdown. Start is single-use.
- `run(operation, *args, delay=0, **kwargs) -> a.Future` schedules a callable
  on the destination, including before start. The callable's returned
  awaitable, if any, is awaited there. Delay is a finite nonnegative number
  of seconds measured from submission; actual execution may be later.
  The name `delay` is reserved for scheduling. Bind an operation's own
  `delay` argument with `functools.partial` when necessary.
- `stop() -> None` stops accepting operations, cancels scheduled and active
  asynchronous work, waits for cleanup, and closes the owned event loop.
  It requires start. External callers wait for shutdown; a caller on the
  destination itself requests shutdown and returns, since it cannot join
  itself. Repeated stop after start is harmless. A stopped Thread cannot
  restart. Synchronous work already executing cannot be interrupted.

`a.Future` extends the standard concurrent.futures.Future with asynchronous
waiting. Consumers use `result(timeout=None)` from synchronous code,
`await future` from asynchronous code, and `cancel()`, `done()`,
`cancelled()`, `exception(timeout=None)` and `add_done_callback(callback)`.
It intentionally does not implement the `concurrent.futures.wait()` or
`as_completed()` protocols.
Do not block an event loop on an incomplete result. Completion callbacks
may execute in the thread that completes or cancels the result, or immediately
in the calling thread when the result is already complete.

Cancellation marks the result cancelled immediately, requests cancellation
of any underlying asynchronous operation, and prevents a pending callable
from starting. It does not interrupt an already executing synchronous
callable. Cancellation of the result does not prove cleanup has finished;
external stop and the explicit completion-waiting operations below wait for cleanup. A coroutine must cooperate with cancellation
and must not indefinitely suppress it. The Future represents the result,
not the callable's execution state; its inherited running() does not indicate
whether the callable is executing.

## Completion waiting

`await a.Future.await_all(*futures)` and
`await a.Future.await_first(*futures)` return two sets
`(done, pending)` of the original handles, partitioned by execution completion.
`a.await_all` and `a.await_first` are direct aliases of these static methods,
not forwarding functions. Each returns the shared private completion coroutine.

- All mode waits until every supplied execution has ended; first mode returns
  once at least one has ended and can report several completed handles.
  Duplicate handles are observed once; empty input returns two empty sets.
- Accepts Almasi Future instances from any Thread and native asyncio Future/Task
  instances bound to the calling event loop. Raw coroutines are not accepted.
- For a Thread.run result, completion means the operation returned or raised,
  its coroutine cleanup finished, or a cancelled queued operation was skipped
  by its owner. An operation queued before start requires that Thread to start
  before its execution can be observed as finished, even if its result was
  cancelled. A running synchronous operation must return before it completes.
- For a standalone Future or a native Future/Task, completion is its own native
  terminal state. The caller owns the contract of a manually resolved result.
- Waiting does not cancel operations, including when the waiter is cancelled,
  and does not raise their result exceptions. Read results or exceptions from
  the original handles using their existing APIs. Do not wait on the current
  operation itself or on a dependency that cannot finish until the waiter exits.
- The execution completion guarantee covers the submitted operation, not
  arbitrary detached child tasks it may spawn. The operation owns its children.
- Only unfinished executions observed by a completion waiter allocate a separate
  completion notification. Future owns the synchronization of installation and
  release; its shared lock is acquired only when observers need a notification.
  Thread's admission lock is never used by Future. No Task is created for
  immediate synchronous work.

Thread marks a scheduled result with the protected
`future.__track_execution__()` before exposing or scheduling it. At the end of
the operation, it calls `future.__finish_execution__(value, error)` exactly once
to publish its outcome and release any completion observers. Thread only
extracts the result of a native awaitable; Future owns result publication,
cancellation tolerance and completion notification.

The execution marker becomes false before result publication. A new observer
can then wait on the result itself: its operation has already ended, including
cleanup. An observer installing a completion notification rechecks the marker
after installation, while holding Future's shared completion lock. If the
publisher has already passed the notification slot, the observer discards its
unpublished notification and uses the result. Otherwise the publisher observes
the notification, detaches it under the same lock and signals it outside the
lock. Existing observers retain their notification until it is signalled.
The handoff uses ordinary reference reads and writes on supported CPython
builds; the normal synchronous path acquires no additional lock.
No private implementation attributes of the native Future are accessed.

```python
from almasi import a

async def finish_requests(futures):
    for future in futures:
        future.cancel()
    await a.await_all(*futures)
    # Every submitted operation has now finished, including its finally blocks.
```

The main destination owns its event loop. Do not nest start inside another
running event loop on the same OS thread or run its loop externally.

```python
from almasi import a

worker = a.Thread()
worker.start()
try:
    assert worker.run(pow, 2, 3).result(timeout=5) == 8
finally:
    worker.stop()

main = a.Thread.get_main()
main.run(main.stop, delay=1)
main.start()
```

## Execution paths and performance

Same-thread scheduling uses call_soon; cross-thread scheduling uses one
call_soon_threadsafe. Both paths hold the same short admission lock so stop
cannot overtake an accepted submission. Immediate synchronous operations do
not allocate a Task. Delayed operations and returned awaitables do. The Thread
retains strong references to unfinished awaitables because asyncio keeps
weak references, and uses native task discovery to include child tasks during
shutdown. There is no operation-to-handle registry. `asyncio.Runner` owns loop closure, asynchronous generator cleanup and
default executor shutdown.
The Future adds asynchronous result and execution-completion waiting; result
state and cancellation belong to the native Future.
Every accepted operation has one result publisher. Its direct native Future
completion tolerates `InvalidStateError` when concurrent cancellation wins.
The shared native `suppress` context is reentrant and stores no per-operation
state. Immediate synchronous operations publish directly through Future,
without passing through the native awaitable publisher. The execution marker
does not change the native result state; no additional lock is acquired for
completion without observers.
Cancellation is delivered directly on the owning thread and scheduled only
across threads.

This is the initial implementation, not a measured performance guarantee.
Benchmark equivalent result-bearing native operations for all four paths
(sync/async × local/remote) before migrating consumers. Preserve O's
synchronous fast paths and compare its baseline performance separately.
