# Architecture: ChangeQueue

`a.ChangeQueue` is an ordinary `a.Module`, not a Singleton. Each instance
starts one daemon worker in its constructor and owns an independent queue.
The class lives in `lib/change_queue.py` and is exported by `a.py`.
It has no `initialize()` method, registry, dependency index or source-specific
knowledge. DataManager and Resource retain ownership of observation.

## Approved public contract

- `ChangeQueue(on_change, interval_ms=100)`: start one worker. `on_change`
  must be callable and accepts `(changes, group)`. `interval_ms` is a finite,
  nonnegative int or float in milliseconds; booleans are rejected. The default
  is 100 milliseconds, not the previous O window of 100 microseconds. An O
  integration can select `interval_ms=0.1` to retain its previous window.
- `submit(changes, group=None, accumulate=True) -> None`: enqueue a dictionary mapping opaque
  IDs to change-kind strings, a list/set/frozenset of IDs, or None for full
  invalidation. Empty batches do nothing; other input types raise TypeError.
  `group` is an opaque, equality-comparable value.
  Adjacent groups compare by equality; the queue does not interpret them.
  Callers supply a boolean accumulate flag. True starts the configured wait
  if this submission begins a burst; False skips that wait. No additional
  flag validation, copying or wake operation occurs on the producer path.

```python
from almasi import a

queue = a.ChangeQueue(on_change=print, interval_ms=100)

queue.submit({42: 'changed'}, group='source-one')
queue.submit({42: 'changed', 57: 'changed'}, group='source-one')
queue.submit({80: 'changed'}, group='source-two', accumulate=False)
```

## Coalescing and ordering

The worker blocks on SimpleQueue.get() while idle. After the first event it
waits the configured window once only if the first submission has
accumulate=True, captures the queue size and drains that finite burst.
A False submission does not interrupt an existing wait or bypass earlier
submissions. All captured events use the same coalescing and delivery path;
later accumulate=True events in a ready-first burst may be delivered early. Continuous producers do not extend this window or the captured
drain indefinitely. Actual latency also includes scheduling and receiver work.

Within a burst, dictionaries from adjacent equal groups are combined when
their overlapping IDs have equal change kinds. Distinct IDs and repeated
identical changes merge. A different group or conflicting change kind flushes
the accumulated dictionary first. For example, removal followed by addition
of the same ID produces two ordered callbacks. The queue does not interpret
the change-kind strings or reduce changes to a final state.

Identifier batches are unioned on the worker and delivered as frozenset.
None absorbs adjacent batches of its group and is delivered as None. A
dictionary/identifier representation change also starts a new batch, so
different input representations are not silently converted into each other.
The callback is synchronous and accepts `(dict | frozenset | None, group)`.

The producer performs no ID traversal, copying, set union or callback. Passing
an input batch transfers its read-only use to the queue: callers must not
mutate submitted batches or group values afterward. The worker builds its
own dictionary or set and never modifies input batches. Disjoint dictionary
ID sets skip the per-ID conflict comparison. No subscriber matching or
sparse/dense index is duplicated here. The worker drains the captured count
directly instead of allocating an intermediate list of queued events.

Callbacks run sequentially on the instance's worker, outside producer locks.
A callback may submit more work; that work enters a later burst. A callback
Exception is logged and subsequent batches are still delivered; failed
batches are not retried. Slow callbacks delay delivery, not producer enqueueing.

The daemon worker lives until `stop()` or process exit. There is no persistence or replay API. Queued work may be lost at process exit if the owner does not stop or flush the queue.

`flush() -> None` inserts an ordered barrier, wakes the accumulation wait and blocks until the worker has completed callbacks for all preceding submissions. Calling flush from the queue's own worker raises RuntimeError. It is not a durability guarantee and does not wait for downstream asynchronous watchers. Concurrent submissions after the barrier may be delivered later. A logged callback failure is not retried or re-raised by flush.
### Stop

`stop() -> None` completes the existing ordered flush barrier, terminates the
worker and joins it. The owner must first quiesce all submissions (including
callback-generated submissions) and other lifecycle calls; concurrent
`submit()` / `flush()` / `stop()` during stopping are outside the contract.
Do not submit or flush after stop. Flush after stop raises RuntimeError.
A repeated sequential stop is harmless. Calling stop from the delivery worker
raises RuntimeError rather than joining itself. The operation does not add
producer-side state checks, locks, copying or traversal. Callback exceptions
retain the existing logging semantics; stop is not a durability or retry
guarantee. O retains its existing flush-based lifecycle because Transport
can still produce remote events.

## Source integrations

O's ObjectChangeQueue uses one independent worker with the inherited 100 ms window and an explicit local/remote group. The O integration may skip a new accumulation wait for already coalesced incoming changes; the Core queue does not interpret their origin. FileManager consumes native watchfiles batches directly; there is no FileChangeQueue service. On macOS Stream uses one private shared ChangeQueue with the default window to coalesce backing-file metadata updates. These updates trigger native filesystem observation; the queue never dispatches Resource callbacks. Tracker collects IDs synchronously, not through ChangeQueue. See [Resources](architecture.resources.md).
