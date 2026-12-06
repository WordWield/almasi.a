# Lock: exclusive ownership

Approved 2026-12-05 for Onion. Construct a.Lock() without arguments. Use
with lock or async with lock. Both return the same Lock and protect the same
critical section. No acquire/release methods, queue or timeout API.
Non-reentrant: acquiring twice from the same execution raises RuntimeError.
The owner is the current native Task when present, otherwise the OS thread.
Only that owner may release. Synchronous acquisition is allowed on a running
event loop only if immediately available; a contended acquisition raises
RuntimeError rather than block its loop. Use async with for suspending work.
The lock is not FIFO and does not guarantee fairness. Do not hold one lock
while waiting for work that needs it. Exiting a context releases ownership
even on exception or cancellation. Asynchronous acquisition can be cancelled
without cancelling other waiters or the owner.

## Conservation argument

The guard serializes the pair (owner, released). An unowned lock has owner
None and no release notification. A claim sets exactly one owner under the
guard. Contended claims obtain the same independent Future for that ownership
interval and do not alter owner. Release checks owner identity, clears both
fields under the guard, then publishes the old notification exactly once.
Observers retry the claim; waking does not grant ownership. Thus cancelling
before notification, after notification, or during independent waiting cannot
leave a reservation. After a successful async claim, there is no suspension
before entering the context body. Exit contains no suspension. There is no
queue, waiter reservation, or cancellation-specific ownership rollback.
A stale notification can only cause another claim, never release or grant
a subsequent ownership interval. The guard is never held during a wait.

Native tests exercise recursive entry, ownership, exception exit, mixed
sync/async acquisition, cancellation before and after release, holder
cancellation, and multiple competing event loops. This argument assumes
ordinary Python context-manager and asyncio cancellation semantics, not
arbitrary asynchronous OS interruption or a forcibly terminated holder.
