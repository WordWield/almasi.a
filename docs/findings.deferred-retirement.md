# Deferred Stream retirement findings

- Current Thread.start creates the owned event loop before launching its native worker. Thread.run takes the non-reentrant admission lock even with a delay; this cannot safely be called from a weakref callback triggered under that lock.
- DataManager weakref retirement previously mutated the observation dictionary synchronously under its RLock, permitting reentrant mutation. The approved defer delegates to the native loop without locking or allocating Future. The shared daemon observation Thread now starts on the first live subscription; finite one-shot subscriptions are unchanged.
- Native regression tests exercise GC under both critical sections, deferred execution under the Thread lock, and immediate rejection outside the running lifecycle. Registry release assertions use a barrier on the existing worker. Verification pending.
