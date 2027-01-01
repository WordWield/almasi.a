# Lifecycle

The owner-approved asynchronous lifecycle contract is `await start(...)` returning an owned `a.Future` after readiness; `await stop()` requests termination and waits for release, returning the same Lifetime Future, including on repeated stop after termination. Before the first start there is no lifetime and stop returns None. Stop does not raise the ordinary cancellation outcome; a cleanup failure encountered while stopping propagates. Inspect the returned Future for the actual terminal outcome. Explicit lifetime cancellation uses the same release operation. Terminal lifetime publication follows release. Startup failure is raised to the start caller after cleanup. Repeated start during an admitted lifetime ignores new arguments and observes the same Ready Future and Lifetime Future. If acquisition has not completed, each caller awaits readiness or terminal failure after release. Cancellation of a readiness observer does not cancel the lifetime. Stop during acquisition cancels the same lifetime and waits for release. Failed release preserves admission and is raised on repeated stop. The ordinary Future independent-observation semantics are unchanged. A cancelled serving lifetime may end with CANCELLED, or FAILED when cleanup raises.

Inherit `a.Lifecycle` and implement the existing three phases (synchronous or asynchronous): `__start__(*args, **kwargs)`, `__serve__()` (optional; passive components remain active until cancelled), and `__stop__()`. Release must tolerate partial startup. By default acquisition, serving and release use the admitting Thread. Declare `__thread__ = 'thread'` with a corresponding public property for a dedicated Thread. Its `start(operation)` Future is the Lifecycle Future itself. Descendants without this declaration inherit their current execution destination. The property identifies the destination during the component's acquisition, serving and release; it is cleared after component cleanup, before terminal loop retirement. The base owns readiness and the execution handle. After the complete acquisition hook returns, it verifies that all declared children remain live before publishing readiness. The inherited `_is_starting` marks acquisition and `_is_running` marks readiness until successful release. `__thread_daemon__` defaults to False. Container declares True for independent execution. Readiness observation is independent of lifetime cancellation for every Lifecycle. Use the concrete component's start signature and domain-specific ownership contracts.

Observers of a Lifetime Future do not gain implicit cancellation authority. Only its owner should explicitly cancel it. Do not wait on one's own lifetime, or cancel a lifetime from an execution its cleanup must drain. Dynamic composition owners must withdraw removed components before stopping them. No new scheduler or Future type is introduced.

## Domain updates

A running component can implement `__update__(*args, **kwargs)` to apply a domain change. Call `await component.update(...)` with the arguments of the concrete component's documented hook. The hook may be synchronous or asynchronous. The call returns its result after all explicitly awaited descendant operations complete and propagates its errors. There is no automatic tree traversal.

```python
from almasi import a

class Owner(a.Lifecycle):
	async def __update__(self, name):
		return name

# Inside an Almasi Thread:
owner = Owner()
await owner.start()
try:
	assert await owner.update('example') == 'example'
finally:
	await owner.stop()
```

Updates are admitted only during the active lifetime; otherwise they raise RuntimeError. An active component without an update hook raises NotImplementedError. Calls use the declared dedicated destination, when present, or execute on the caller's inherited destination. The owner may explicitly await child updates or its own register/unregister operations. The existing admission lock serializes updates and prevents release from racing with admitted work; stop waits for active updates and repeated start returns the existing Lifetime Future without waiting for an update. Do not recursively update or stop the same component or an ancestor whose completion depends on the current update. An update failure is propagated, not an automatic rollback of already committed domain effects.

## Recursive composition

Declare `__children__ = 'applications'` (or the actual public collection name). The named mapping is the sole composition. Mutate a running composition through `await register(name, child)` and `await unregister(name)`; direct mutation of an active mapping is not supported. Each admitted child is exclusively owned by its parent. `Lifecycle.__parent__` is None for an unregistered component and refers to the immediate owner after `register(name, child)`, before acquisition. Only Lifecycle registration assigns it; use registration rather than direct mapping mutation when parent identity is required. `stop()` retains the relationship; unregister and replacement clear the retired child's parent after cleanup. No additional ownership traversal or rollback mechanism is introduced. While a dedicated destination is present, register and unregister execute the mutation on that destination, including child acquisition, publication and retirement. Calls already on that destination execute directly. Without a dedicated destination declaration, invoke composition operations on the admitting Thread; stopped declarations can be edited from the caller. Remote mutation cancellation drains its admitted operation before returning. A replacement starts before publication; retirement follows withdrawal. Start acquires the declared children in order and rolls back only successful acquisitions. Stop drains the active composition in reverse order, retaining its declaration. `__start__` and `__stop__` delegate to the asynchronous `__start_children__()` and `__stop_children__()` by default. Overrides call these framework methods at the points required by resource dependencies; when an intermediate class has its own acquisition or release, call its inherited hook instead. Each composition is acquired once and released once per lifetime. Both child methods are no-ops for leaf components; release is also a no-op when acquisition did not complete. Keep child rollback, observation and retirement inside Lifecycle. No additional activation phases are required. `__set_child__` validates or specializes a change under the composition lock; `__publish_child__` commits the existing named collection and may extend domain publication. A published change remains committed if subsequent retirement fails; a failed prepublication acquisition does not replace the old child.

Lifecycle automatically observes current child lifetimes and the next membership change using the existing Future wait contract. Explicit withdrawal is not a failure; unexpected terminal completion of an owned child fails its owner, including a clean return. Empty composition remains alive. A custom serving hook provides only its own work; Lifecycle observes the composition alongside it and drains both before resource release. Synchronous serving hooks may return awaitables. Synchronous publication hooks can call the inherited publication directly. Stop owning components before stopping their execution Thread. Cleanup runs on the owning Thread; hooks must not require the native asyncio Task identity to be shared.

## PersistentLifecycle

Inherit `a.PersistentLifecycle` for resources whose existence outlives their
active lifetime. The subclass implements asynchronous `__create__(*args,
**kwargs)` and `__destroy__()` hooks. `await create(*args, **kwargs)` forwards
creation arguments to the former and returns None without starting the
resource. `await destroy()` first awaits the public `stop()`, then invokes
the latter and returns None. An exception from stop prevents destruction;
creation and destruction hook errors propagate. Inherited start and stop
retain their existing signatures and behavior.

Lifecycle owns the retirement of its managed children; each subclass must
release its own runtime resources and propagate release failures. The domain
owner defines persistent identity, existence checks, creation and destruction
semantics and serializes conflicting operations. No new state or scheduler
is introduced. A serving error after successful release remains inspectable on the returned terminal Future. A release error is raised again by stop; no destruction follows failed release.
