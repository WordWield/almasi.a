# Architecture: Resources and data tracking

**Status:** Core implementation in PR #42, based on PR #41. The corresponding O migration is under review in O #26; its full integration is not yet verified. MCP and Web migration is subsequent work.

## Intent and ownership

Observation is independent of data access. A Resource is a set of observed data identities, not a container for the value, a cursor, a cache, or a source-specific subscriber. There is no universal Resource.read() or write() method.

| Component | Responsibility |
| --- | --- |
| a.Resource | Observed identity set, one callback, membership and observation lifetime |
| a.DataManager | One active Resource mapping, stream delivery, dispatch and tracking lifecycle fan-out |
| a.services.FileManager | Physical filesystem observation and matching |
| a.services.Tracker | Scoped read/write identity collection |
| a.installers.FileReadTracking | Temporary file-read instrumentation |
| a.File / a.Directory | Data access and namespace identity |
| a.Stream / a.Log | Passive typed channel / timestamped text records |
| a.ChangeQueue | Independent batching; see [contract](architecture.change_queue.md) |

O supplies its own ObjectManager and ObjectChangeQueue; Core does not import O. Loaded direct DataManager subclasses participate through the same base contract. No additional source registry is required.

## Resource contract

Import with `from almasi import a`. Core automatically calls `a.start()` on import. Calling it again takes no arguments, returns None and reuses the loaded FileManager. The shared observation Thread starts lazily on the first access, normally the first nonempty filesystem subscription.

- `a.Resource(observed_ids=None)`: construct an inactive observation with a copied set of IDs, empty by default. IDs are canonical physical path strings or O integer IDs. No source-specific key wrapper is introduced.
- `observed_ids`: current set. Treat this as observation state; use Tracker to replace dependencies rather than mutating it while subscribed.
- `callback`: current callable or None. Manage it through subscribe/unsubscribe.
- `subscribe(callback) -> None`: register one callable; non-callable raises TypeError, a second active subscriber raises RuntimeError. Source initial mappings are merged and delivered synchronously to this Resource only if nonempty. An empty Resource can be subscribed without an initial callback.
- `unsubscribe() -> None`: release the callback and registration, idempotently. It does not erase the identity set or wait for a callback already in progress.
- `receive_updates(changes) -> None`: framework delivery method, receiving a nonempty mapping of identities to `a.DataManager.ADDED` ('added'), `REMOVED` ('removed') or `CHANGED` ('changed'). ADDED includes an ID, REMOVED excludes it, CHANGED preserves membership. If the resulting set is empty, unsubscribe before the final callback. The callback receives the mapping after membership is updated.

Independent Resources may observe the same identity. They have independent callback lifetimes. Physical observation is released when no remaining Resource needs an ID. Legacy callback registration holds a strong Resource reference; callers must unsubscribe when finished. Stream registrations use weak Stream keys and strong Resource values in the same mapping. There are no subscription IDs, generic Writable, generic Resource[T], or a.resources namespace in the new contract.

Initial delivery is synchronous in the subscribing caller. Native filesystem callbacks run on FileManager's event loop. Source notification batches may coalesce or repeat; callbacks reread the owning data source. There is no per-write delivery guarantee or atomic read-to-subscription boundary. Do not block the observer. Resource logs and suppresses Exception raised by its callback, including initial delivery, without undoing membership changes or retrying the callback. Other Resource errors propagate. Concurrent subscription changes are not serialized: a last-unsubscribe racing with a new subscription for the same ID can stop physical observation despite a remaining registration. This limitation is explicitly deferred by the owner.

## DataManager extension contract

`a.DataManager.get_thread() -> a.Thread` takes no arguments and returns the same shared daemon execution destination, starting it on first access. All subclasses inherit this contract. Callers may submit operations using `run()` but must not stop this borrowed Thread. Startup failures propagate from Thread.start(); no separate restart policy is provided.

A direct subclass of a.DataManager is a singleton source adapter. Framework methods are `subscribe(resource)`, `unsubscribe(resource)`, `receive_updates(changes)`, `start_read_tracking(record)`, `end_read_tracking()`, `start_write_tracking(record)`, and `end_write_tracking()`. Resource owns subscription calls; Tracker owns the tracking lifecycle. Source adapters call inherited receive_updates with their native batch, not a parallel subscription path.

Implement the private hooks `_subscribe(ids)` (return an initial mapping or None), `_unsubscribe(ids)` (release unused physical identities), and `_match(ids, changes)` (return the matching canonical change mapping). Each hook must recognize its own identity domain. Optional tracking hooks `_start_read_tracking(record)`, `_end_read_tracking()`, `_start_write_tracking(record)`, `_end_write_tracking()` default to no-op. Recording accepts a single int/string or an iterable of IDs; None is ignored. Loaded direct subclasses are discovered by Python inheritance, not by registration.

Global identity uniqueness is a required invariant. Different O forks can currently contain equal integer IDs; correct combined observation across independent O stores is not established. The owner explicitly deferred this issue until the resource migration is complete. Do not silently qualify IDs or introduce a new registry.

## Files and directories

File and Directory inherit FilesystemItem, not Resource. A carrier's get_path() is its real, absolute physical path. get_lib(), get_route() and get_namespace() preserve supplying library, logical route and effective namespace. These coordinates are not alternative observation IDs.

Physical access and format interpretation are separate operations. See the
[File access and View contract](future.view.md) for signatures, examples and
lifecycle constraints. Namespace attributes still expose interpreted ordinary
objects and live File/Log carriers for .stream/.log formats. Native mutations invalidate affected
namespace bindings; external edits do not guarantee refresh of ordinary cached
attributes. Use a View to observe the current effective namespace.

`Directory.list(mask='*', recursive=False)` returns discovered carriers matching the basename glob, optionally traversing descendants even when a directory name itself does not match. Iteration and listing discover physical entries across the supplying library's inherited directory layers using native resolution. A directory name or a file basename without its extension in a higher layer hides the same name in lower layers, including across file formats and carrier types. Distinct exact filenames within the winning layer remain discoverable. A resolved carrier must correspond to the physical entry being enumerated; extensionless lookup aliases do not introduce extra entries. Explicit exact-filename reads retain their existing resolution contract. External directories retain physical listing. Iterating a library itself and running the tests of one library layer retain their local-only discovery contracts. Initial subscription discovery uses the same effective listing; inherited files retain their physical observation IDs. `File.subscribe(callback)` and `Directory.subscribe(callback)` return a newly subscribed Resource. A File observes its own path; a Directory initially observes its path and discovered descendants. Directory owns listing. Independent subscriptions may be created by calling subscribe again on the carrier.

```python
from almasi import a

# directory is an existing a.Directory with settings.json.
with a.services.Tracker.track_reads() as dependencies:
	settings = directory.load('settings.json')

dependencies.subscribe(print)
try:
	# Application work; callbacks report IDs, not values.
	current = directory.load('settings.json')
finally:
	dependencies.unsubscribe()
```

FileManager uses DataManager's shared daemon Thread and watchfiles.awatch with native event batches. Watcher execution and asynchronous cancellation use Thread.run and Future.acancel; registration topology remains serialized in that Thread. It shares covering watcher roots, starting and stopping tasks as registrations change. Initial filesystem IDs are ADDED; existing paths reported as native additions become CHANGED. Modified paths match exact observed IDs and descendants of observed directories. Newly added files and directories under observed directories can be admitted; deletion matches affected observed descendants and removed paths under observed directories. When a root disappears before native registration, a missing-root error is translated to a deletion batch. Other errors are not silently swallowed. A native watcher failure can terminate observation while Resources remain registered; automatic recovery is explicitly deferred by the owner.

The startup gap remains: writes before native observation begins may be missed. Directory membership is intentionally physical observation after initial effective discovery. The owner accepts this contract: existing effective inherited files are observed by their physical IDs; newly created files are admitted only under a physical directory that is already observed. A new file in an unobserved inherited layer is not delivered solely because of namespace inheritance. Changes in override visibility do not automatically recompute effective membership. Consumers of raw Resource subscriptions must not assume a live logical namespace catalog. Directory.view() and Directory.view_modules() provide the effective logical projection separately. Admission of newly added subtrees, symlink traversal/cycles, and concurrent cancellation/delivery require further verification. An individually removed terminal identity does not automatically revive.

## Tracker

`a.services.Tracker.track_reads(resource=None)` and `track_writes(resource=None)` are context managers, yielding a new Resource or the supplied one. During the scope, `resource.observed_ids` is the live collection of accessed IDs and may be edited in place before exit. The previous set is restored on failure and used to release the previous registration on successful replacement. `Resource.is_paused` suppresses incoming updates during tracking; updates received while paused are discarded, not buffered. Do not concurrently track or change subscriptions on the same Resource. Matching nested scopes collect into separate sets, including reads/writes within nested scopes in their enclosing matching scopes. Execution contexts are isolated by thread and asyncio task. Read and write scopes are independent.

```python
from almasi import a

with a.services.Tracker.track_reads() as resource:
	value = directory.load('settings.json')

resource.subscribe(print)
try:
	with a.services.Tracker.track_reads(resource):
		value = directory.load('other.json')
finally:
	resource.unsubscribe()
```

If successful collection changes dependencies, Tracker unsubscribes, replaces the set and resubscribes the same callback when the new set is nonempty. This may produce a new initial ADDED mapping. An unchanged set preserves the registration. An exception in the computation leaves previous dependencies unchanged, and normal scope cleanup restores instrumentation. Installer.install(record) and Installer.uninstall() call their source-specific private _install(record) and _uninstall() hooks through a.__succeed_or_fail__(operation, *args). Any BaseException from either hook is logged at CRITICAL with its traceback and terminates the process with exit status 1, without rollback or ordinary shutdown. This applies to direct Installer calls and tracking scopes alike. Application exceptions inside a tracking scope are not fatal by this policy. Source hooks outside Installer (including O write tracking) are not covered by this guarantee.

FileReadTracking installs temporary properties for cached data-file namespace attributes and intercepts cold namespace access and explicit File.read() and File.load() calls. Semantic loading of executable Python components (.py) is excluded, for both cached and cold namespace access; explicit raw reads of Python source are tracked. Explicit File.subscribe(callback) and path-based Resource observation remain available for Python files. Last scope exit restores the native methods and removes installed properties. Inactive reads avoid persistent tracking descriptors. FileManager implements read tracking; filesystem write tracking is not implemented. O write tracking must collect successful local commits in the originating execution context, not remote invalidations or aborted writes; its full verification belongs to O. Handling writes committed before a subsequently failed scope remains unresolved. Computed value caching and MCP read integration are not responsibilities of Tracker.

## Stream, File and Log

`a.Stream(element_type=bytes)` is a passive, unbounded typed channel, independent of
filesystem identity. All operations for one Stream must run in the same event loop
(thread-safe delivery from external producers belongs to the source boundary).
Construction accepts a runtime type. `stream(value)` admits a matching value by
reference and returns None; it does not block or start execution. Wrong element
types raise TypeError, and writes after completion raise RuntimeError. Do not
mutate admitted mutable values while delivery is outstanding.

`async for value in stream` consumes values in FIFO order, exactly once.
The first advancement claims the sole iteration; any additional iteration raises
RuntimeError on advancement. An idle consumer waits asynchronously without polling.
`stream.end(error=None)` completes the channel and returns None. The first accepted
completion wins; repeated calls are ignored. The error must be None or a BaseException
instance other than StopIteration or StopAsyncIteration (including subclasses).
Invalid first completion raises TypeError without closing the channel. Pending values
are drained before normal exhaustion or the original exception. Stream owns no
execution or consumer lifetime; the consuming function owns its reference. No
custom lock, Future, thread or Lifecycle is part of Stream.

```python
from almasi import a

async def consume():
	stream = a.Stream(str)
	stream('first')
	stream.end()
	async for value in stream:
		assert value == 'first'
```

File remains the physical storage carrier; Log inherits File. Neither is a Resource.
Use `directory.touch('output.stream')` or `lib.touch('output.log')` to reopen or create
persistent files. Namespace access returns live carriers for these formats.

File.read(binary=False, position=None, length=None) reads text or bytes; position
and length are nonnegative integers or None. Binary ranges use absolute byte offsets;
text offsets must start at a valid UTF-8 character boundary and length counts
characters. The default reads UTF-8 text. File.write(data, binary=False, position=0, truncate=True) writes at an absolute
byte offset (None means EOF) and truncates the remaining suffix by default.
Text mode accepts str; binary=True accepts bytes. File.append(data, binary=False)
delegates to File.write at EOF with truncate=False. Both return None. Invalid
content raises TypeError; invalid ranges raise ValueError. Text offsets must
be valid UTF-8 boundaries. Empty appends are no-ops. Each operation opens and
closes its own handle. Directory.write retains its signature and delegates
physical writing to File; namespace invalidation remains in Directory.

File has no asynchronous iterator, retained descriptor, polling, lock, queue,
or platform-specific branch. Use `a.stream(file, once=False, values=True)` for
streaming; every successful call returns a.Stream. In this stage File (including
Log as raw physical bytes) is the supported source; other source types raise
TypeError until their source contracts are migrated. By default, the Stream
delivers existing bytes and subsequent appended bytes, with an independent
offset per consumer. With values=False it delivers native change dictionaries,
including the initial ADDED mapping. With once=True it delivers the initial
data or mapping and ends without starting an observation. Live calls require
a running asyncio event loop, and source callbacks schedule delivery in that
loop. Normal file deletion ends the stream; read failures end it with the
original exception. Native watcher startup and coalescing limitations above
also apply to live streams; streams do not promise a record per write.
The consumer owns the Stream reference; dropping its last strong reference
retires the corresponding Resource through DataManager's weak-reference key.
The existing callback API remains for consumers migrated in later stages.

```python
async for chunk in a.stream(file, once=True):
	print(chunk)
```

`Log.write(data: str)` appends a timestamp, tab and JSON-escaped UTF-8 text terminated
by LF. `Log.read(position=None)` returns (float timestamp, str text) records in file
order, excluding the trailing incomplete line, including an interrupted UTF-8
character. Invalid UTF-8 in a complete record still raises. The time bound is inclusive.
The optional per-carrier `filter` is None or a callable returning str.
Callback exceptions or invalid return values prevent writing. Assign it before
writing; it is not persisted or shared with independently resolved carriers.
Log inherits physical append and uses a textual record API.

```python
file = directory.touch('output.stream')
file.append(b'hello', binary=True)
assert file.read(binary=True, position=1, length=2) == b'el'

log = directory.touch('output.log')
log.write('first\nsecond')
assert log.read()[0][1] == 'first\nsecond'
```

Process retains stdout/stderr Logs and an ordinary JSON state File.
The File source uses the common observation and weak-reference retirement path.
Other source types, Tracker, View and protocol consumers are subsequent stages.

## Verification and remaining work

Core runtime revision 5583371965c2d9a09c9e0436bb01f35f118d647c passed [native Core tests on Python 3.11 and 3.13](https://github.com/WordWield/almasi.a/actions/runs/46440648646): 24 classes, 220 methods on each version, including disappearance before watcher startup. [Stream/Log/Process verification and benchmark](https://github.com/WordWield/almasi.a/actions/runs/46441802071) passed at 0edc017e46b108b2aa798ee00b95d26f633806f1 (same runtime; benchmark-only revision), comparing the old master, migrated native-only Stream and queued metadata variant in six alternating rounds. Median ordinary writes in microseconds: 256 B 3.051 to 3.045; 64 KiB 14.421 to 14.792; 1 MiB 140.297 to 143.185. The largest measured regression against master among all read/write cases was 7.80%. This is a storage benchmark, not a bound on live subscriber throughput or latency. Compared with migrated native-only Stream, small writes incur roughly 11–13.5% overhead. Earlier large regressions were not reproduced in the paired experiment.

O migration, mixed O/file observations, full O performance records, and MCP/Web consumers remain to be verified. Known limitations above must not be mistaken for approved future implementations. The historical design discussion is preserved in Git under the former future.resources.md and architecture.resource.md paths.

## Stream observation migration (working revision)

Use `a.stream(source, once=False, values=True)` for observation. File sources support byte values and change dictionaries. Resource and Directory sources require `values=False`; otherwise TypeError is raised. A finite stream emits available initial filesystem membership (or file bytes) and ends without starting physical observation. A live stream is created in its consuming event loop; a Resource may be shared by independent streams. Its membership can be empty without ending a Resource stream; File streams end on removal. Resource.update_ids(ids, replacement=True) replaces committed IDs and signals a change; Tracker uses Resource.collect_ids(ids) to expose a mutable provisional set during a tracking scope and commits only on normal outermost completion. Outside tracking observed_ids is immutable; committed_ids is authoritative for physical observation. The callback is an internal membership-change signal, not a consumer data callback. Do not modify it from callers. No public subscribe/unsubscribe remains. Drop the Stream and its iterator to retire observation. View and Reloadable perform their initial loading synchronously and consume later notifications on the existing shared observation Thread. This section describes the working implementation, pending integration verification and replacement of superseded subscription documentation.
