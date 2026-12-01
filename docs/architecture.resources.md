# Architecture: Resources and data tracking

**Status:** Core implementation in PR #42, based on PR #41. The corresponding O migration is under review in O #26; its full integration is not yet verified. MCP and Web migration is subsequent work.

## Intent and ownership

Observation is independent of data access. A Resource is a set of observed data identities, not a container for the value, a cursor, a cache, or a source-specific subscriber. There is no universal Resource.read() or write() method.

| Component | Responsibility |
| --- | --- |
| a.Resource | Observed identity set, one callback, membership and observation lifetime |
| a.DataManager | One active Resource list, dispatch and tracking lifecycle fan-out |
| a.services.FileManager | Physical filesystem observation and matching |
| a.services.Tracker | Scoped read/write identity collection |
| a.installers.FileReadTracking | Temporary file-read instrumentation |
| a.File / a.Directory | Data access and namespace identity |
| a.Stream / a.Log | Temporary byte storage / timestamped reads |
| a.ChangeQueue | Independent batching; see [contract](architecture.change_queue.md) |

O supplies its own ObjectManager and ObjectChangeQueue; Core does not import O. Loaded direct DataManager subclasses participate through the same base contract. No additional source registry is required.

## Resource contract

Import with `from almasi import a`. Core automatically calls `a.start()` on import. Calling it again takes no arguments, returns None and reuses the loaded FileManager. The watcher loop starts lazily on the first nonempty filesystem subscription.

- `a.Resource(observed_ids=None)`: construct an inactive observation with a copied set of IDs, empty by default. IDs are canonical physical path strings or O integer IDs. No source-specific key wrapper is introduced.
- `observed_ids`: current set. Treat this as observation state; use Tracker to replace dependencies rather than mutating it while subscribed.
- `callback`: current callable or None. Manage it through subscribe/unsubscribe.
- `subscribe(callback) -> None`: register one callable; non-callable raises TypeError, a second active subscriber raises RuntimeError. Source initial mappings are merged and delivered synchronously to this Resource only if nonempty. An empty Resource can be subscribed without an initial callback.
- `unsubscribe() -> None`: release the callback and registration, idempotently. It does not erase the identity set or wait for a callback already in progress.
- `receive_updates(changes) -> None`: framework delivery method, receiving a nonempty mapping of identities to `a.DataManager.ADDED` ('added'), `REMOVED` ('removed') or `CHANGED` ('changed'). ADDED includes an ID, REMOVED excludes it, CHANGED preserves membership. If the resulting set is empty, unsubscribe before the final callback. The callback receives the mapping after membership is updated.

Independent Resources may observe the same identity. They have independent callback lifetimes. Physical observation is released when no remaining Resource needs an ID. Active registration holds a strong reference; callers must unsubscribe when finished. There are no subscription IDs, generic Writable, generic Resource[T], or a.resources namespace in the new contract.

Initial delivery is synchronous in the subscribing caller. Native filesystem callbacks run on FileManager's event loop. Source notification batches may coalesce or repeat; callbacks reread the owning data source. There is no per-write delivery guarantee or atomic read-to-subscription boundary. Do not block the observer. Resource logs and suppresses Exception raised by its callback, including initial delivery, without undoing membership changes or retrying the callback. Other Resource errors propagate. Concurrent subscription changes are not serialized: a last-unsubscribe racing with a new subscription for the same ID can stop physical observation despite a remaining registration. This limitation is explicitly deferred by the owner.

## DataManager extension contract

A direct subclass of a.DataManager is a singleton source adapter. Framework methods are `subscribe(resource)`, `unsubscribe(resource)`, `receive_updates(changes)`, `start_read_tracking(record)`, `end_read_tracking()`, `start_write_tracking(record)`, and `end_write_tracking()`. Resource owns subscription calls; Tracker owns the tracking lifecycle. Source adapters call inherited receive_updates with their native batch, not a parallel subscription path.

Implement the private hooks `_subscribe(ids)` (return an initial mapping or None), `_unsubscribe(ids)` (release unused physical identities), and `_match(ids, changes)` (return the matching canonical change mapping). Each hook must recognize its own identity domain. Optional tracking hooks `_start_read_tracking(record)`, `_end_read_tracking()`, `_start_write_tracking(record)`, `_end_write_tracking()` default to no-op. Recording accepts a single int/string or an iterable of IDs; None is ignored. Loaded direct subclasses are discovered by Python inheritance, not by registration.

Global identity uniqueness is a required invariant. Different O forks can currently contain equal integer IDs; correct combined observation across independent O stores is not established. The owner explicitly deferred this issue until the resource migration is complete. Do not silently qualify IDs or introduce a new registry.

## Files and directories

File and Directory inherit FilesystemItem, not Resource. A carrier's get_path() is its real, absolute physical path. get_lib(), get_route() and get_namespace() preserve supplying library, logical route and effective namespace. These coordinates are not alternative observation IDs.

`File.read()` invokes its loader on each explicit read; a carrier without a loader returns None. `Directory.read(name)` reads an exact filename; `Directory.read()` returns the directory face. Namespace attribute access may reuse realized values, including None. Native mutations invalidate affected namespace bindings, but observation does not promise automatic cache refresh for external edits. Explicit reads of ordinary data files retrieve current contents; Python module identity remains governed by its loader and sys.modules. File.load() is removed. The built-in Bytes, Json and Text plugins expose read() rather than load(); their bound read callbacks are passed to File. Their argument and result semantics are unchanged.

`Directory.list(mask='*', recursive=False)` returns discovered carriers matching the basename glob, optionally traversing descendants even when a directory name itself does not match. Iteration and listing discover physical entries across the supplying library's inherited directory layers using native resolution. A directory name or a file basename without its extension in a higher layer hides the same name in lower layers, including across file formats and carrier types. Distinct exact filenames within the winning layer remain discoverable. A resolved carrier must correspond to the physical entry being enumerated; extensionless lookup aliases do not introduce extra entries. Explicit exact-filename reads retain their existing resolution contract. External directories retain physical listing. Iterating a library itself and running the tests of one library layer retain their local-only discovery contracts. Initial subscription discovery uses the same effective listing; inherited files retain their physical observation IDs. `File.subscribe(callback)` and `Directory.subscribe(callback)` return a newly subscribed Resource. A File observes its own path; a Directory initially observes its path and discovered descendants. Directory owns listing. Independent subscriptions may be created by calling subscribe again on the carrier.

```python
from almasi import a

# directory is an existing a.Directory with settings.json.
with a.services.Tracker.track_reads() as dependencies:
	settings = directory.read('settings.json')

dependencies.subscribe(print)
try:
	# Application work; callbacks report IDs, not values.
	current = directory.read('settings.json')
finally:
	dependencies.unsubscribe()
```

FileManager uses one lazy daemon asyncio loop and watchfiles.awatch with native event batches. It shares covering watcher roots, starting and stopping tasks as registrations change. Initial filesystem IDs are ADDED; existing paths reported as native additions become CHANGED. Modified paths match exact observed IDs. New regular files under an observed directory can be added; deletion of an ancestor removes all affected observed descendant IDs, leaving unrelated IDs intact. When a root disappears before native registration, a missing-root error is translated to a deletion batch. Other errors are not silently swallowed. A native watcher failure can terminate observation while Resources remain registered; automatic recovery is explicitly deferred by the owner.

The startup gap remains: writes before native observation begins may be missed. Directory membership is intentionally physical observation after initial effective discovery. The owner accepts this contract: existing effective inherited files are observed by their physical IDs; newly created files are admitted only under a physical directory that is already observed. A new file in an unobserved inherited layer is not delivered solely because of namespace inheritance. Changes in override visibility do not automatically recompute effective membership. Consumers must not assume a live logical namespace catalog. Admission of newly added subtrees, symlink traversal/cycles, and concurrent cancellation/delivery require further verification. An individually removed terminal identity does not automatically revive.

## Tracker

`a.services.Tracker.track_reads(resource=None)` and `track_writes(resource=None)` are context managers, yielding a new Resource or the supplied one. The observed IDs are replaced on successful exit only; during the scope the Resource retains its preceding IDs. Matching nested scopes collect into separate sets, including reads/writes within nested scopes in their enclosing matching scopes. Execution contexts are isolated by thread and asyncio task. Read and write scopes are independent.

```python
from almasi import a

with a.services.Tracker.track_reads() as resource:
	value = directory.read('settings.json')

resource.subscribe(print)
try:
	with a.services.Tracker.track_reads(resource):
		value = directory.read('other.json')
finally:
	resource.unsubscribe()
```

If successful collection changes dependencies, Tracker unsubscribes, replaces the set and resubscribes the same callback when the new set is nonempty. This may produce a new initial ADDED mapping. An unchanged set preserves the registration. An exception in the computation leaves previous dependencies unchanged, and normal scope cleanup restores instrumentation. Installer.install(record) and Installer.uninstall() call their source-specific private _install(record) and _uninstall() hooks through a.__succeed_or_fail__(operation, *args). Any BaseException from either hook is logged at CRITICAL with its traceback and terminates the process with exit status 1, without rollback or ordinary shutdown. This applies to direct Installer calls and tracking scopes alike. Application exceptions inside a tracking scope are not fatal by this policy. Source hooks outside Installer (including O write tracking) are not covered by this guarantee.

FileReadTracking installs temporary properties for cached data-file namespace attributes and intercepts cold namespace and explicit File.read() access. Executable Python components (.py) are excluded from automatic read tracking, for both cached and cold access. Explicit File.subscribe(callback) and path-based Resource observation remain available for Python files. Last scope exit restores the native methods and removes installed properties. Inactive reads avoid persistent tracking descriptors. FileManager implements read tracking; filesystem write tracking is not implemented. O write tracking must collect successful local commits in the originating execution context, not remote invalidations or aborted writes; its full verification belongs to O. Handling writes committed before a subsequently failed scope remains unresolved. Computed value caching and MCP read integration are not responsibilities of Tracker.

## Stream

`a.Stream(max_bytes=None)` inherits Resource. Its private temporary directory contains one real byte file, whose canonical path is its only observed identity. By default it retains the whole history. A positive integer max_bytes bounds retained bytes through circular file locations (booleans and nonpositive values rejected).

- `write(data: bytes) -> None`: append nonempty bytes; other types raise TypeError. Writes after close raise ValueError. Empty writes do not change the stream.
- `read(position=None, length=None) -> bytes`: read a finite available range without consuming it or waiting for future data. Position defaults to zero; length defaults to available bytes. Nonnegative integers or None, excluding bool. Reads at/beyond end return empty bytes. Expired positions raise ValueError, including default zero after it expires.
- `start_position`, `end_position`: earliest retained inclusive and latest exclusive absolute byte positions, never wrapping. Separate property observations are not a joint atomic snapshot.
- `close() -> None`: mark input finished, touch metadata, retain all remaining bytes and identity. Repeated close is harmless. `closed` distinguishes EOF from temporarily absent data.

Readers own independent coordinates. Read/write operations share a storage lock. On macOS, writes to a permanently open descriptor can fail to produce native change notifications. Stream compensates privately: one lazily created shared ChangeQueue batches paths with the existing 100 ms window and calls os.utime once per distinct path per batch, after byte and Log index updates. A released path is ignored; the queue retains neither Stream nor descriptor. Close touches metadata directly. Other platforms do not enqueue write-time metadata updates. All notifications use ordinary FileManager observation; no publish API or direct callback path exists. Additional latency includes the batching and native watcher windows. No exactly-once or per-write callback contract is implied.

```python
from almasi import a

stream = a.Stream(max_bytes=1024 * 1024)
stream.subscribe(print)
try:
	stream.write(b'hello')
	assert stream.read(0, 5) == b'hello'
	stream.close()
	assert stream.closed
finally:
	stream.unsubscribe()
```

Temporary storage is not durable or crash-transactional. Files are released with their owner, not on logical close.

## Log

`a.Log(max_bytes=None)` specializes Stream and inherits its write, close, byte coordinates and subscription contract. Each nonempty write adds one 16-byte index entry (Unix capture timestamp and exclusive byte end) to a second temporary file. Bounded retention also bounds the index to at most max_bytes entries. Timestamps are nondecreasing within the Log, even if the clock moves backward.

`read(position=None, length=None)` returns bytes. Explicit `read(since=None)` returns all retained timestamped chunks; `read(since=timestamp)` selects chunks at or after a finite Unix timestamp (inclusive). Boolean timestamps are rejected. Byte and timestamp coordinates cannot be combined. The result is `{'log': [{'timestamp': float, 'text': str}, ...], 'last_timestamp': float | None}`. With no matches, last_timestamp is the supplied since. Equal timestamps can repeat on incremental reads; callers must account for that. Each write is one chunk, not necessarily a line or complete UTF-8 character. Text decoding uses replacement; bytes remain unchanged. A partially retained first chunk returns only surviving bytes. Timestamp selection uses binary search and reads selected bytes once under the Stream lock.

```python
from almasi import a

log = a.Log()
log.write(b'hello\n')
result = log.read(since=None)
assert result['log'][0]['text'] == 'hello\n'
```

Process exposes stdout/stderr as Logs and state as an ordinary JSON File. See [Process](architecture.process.md).

## Verification and remaining work

Core runtime revision 5583371965c2d9a09c9e0436bb01f35f118d647c passed [native Core tests on Python 3.11 and 3.13](https://github.com/WordWield/almasi.a/actions/runs/46440648646): 24 classes, 220 methods on each version, including disappearance before watcher startup. [Stream/Log/Process verification and benchmark](https://github.com/WordWield/almasi.a/actions/runs/46441802071) passed at 0edc017e46b108b2aa798ee00b95d26f633806f1 (same runtime; benchmark-only revision), comparing the old master, migrated native-only Stream and queued metadata variant in six alternating rounds. Median ordinary writes in microseconds: 256 B 3.051 to 3.045; 64 KiB 14.421 to 14.792; 1 MiB 140.297 to 143.185. The largest measured regression against master among all read/write cases was 7.80%. This is a storage benchmark, not a bound on live subscriber throughput or latency. Compared with migrated native-only Stream, small writes incur roughly 11–13.5% overhead. Earlier large regressions were not reproduced in the paired experiment.

O migration, mixed O/file observations, full O performance records, and MCP/Web consumers remain to be verified. Known limitations above must not be mistaken for approved future implementations. The historical design discussion is preserved in Git under the former future.resources.md and architecture.resource.md paths.
