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
external stop waits for cleanup. A coroutine must cooperate with cancellation
and must not indefinitely suppress it. The Future represents the result,
not the callable's execution state; its inherited running() does not indicate
whether the callable is executing.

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
The Future adds only asynchronous waiting; result state and cancellation
belong to the native Future.
Every accepted operation has one result publisher. Its direct native Future
completion tolerates `InvalidStateError` when concurrent cancellation wins;
there is no extra running-state transition or publication lock. The shared
native `suppress` context is reentrant and stores no per-operation state.
Cancellation is delivered directly on the owning thread and scheduled only
across threads.

This is the initial implementation, not a measured performance guarantee.
Benchmark equivalent result-bearing native operations for all four paths
(sync/async × local/remote) before migrating consumers. Preserve O's
synchronous fast paths and compare its baseline performance separately.
