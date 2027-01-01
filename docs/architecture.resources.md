# Architecture: Resources and data tracking

**Status:** Working Core migration in PR #101. The O adapter and downstream protocols require coordinated migration. Native integration verification is pending.

## Intent and ownership

Observation is independent of data access. A Resource is a set of observed data identities, not a container for the value, a cursor, a cache, or a source-specific subscriber. There is no universal Resource.read() or write() method.

| Component | Responsibility |
| --- | --- |
| a.Resource | Observed identity set and membership-change signal |
| a.DataManager | One weak Stream registration mapping, delivery, dispatch and tracking lifecycle fan-out |
| a.services.FileManager | Physical filesystem observation and matching |
| a.services.Tracker | Scoped read/write identity collection |
| a.installers.FileReadTracking | Temporary file-read instrumentation |
| a.File / a.Directory | Data access and namespace identity |
| a.Stream / a.Log | Passive typed channel / timestamped text records |
| a.ChangeQueue | Independent batching; see [contract](architecture.change_queue.md) |

O supplies its own ObjectManager and ObjectChangeQueue; Core does not import O. Loaded direct DataManager subclasses participate through the same base contract. No additional source registry is required.

## Resource contract

Import with `from almasi import a`. Core automatically calls `a.start()` on import. Calling it again takes no arguments, returns None and reuses the loaded FileManager. The shared observation Thread starts lazily on the first live subscription, including an empty Resource, or on explicit access.

- `a.Resource(observed_ids=None)` constructs an independent description of canonical physical path strings and O integer IDs.
- `observed_ids` exposes the sole immutable authoritative membership set, including during tracking.
- `update_ids(ids, replacement=True) -> None` replaces committed IDs and signals changed membership. Explicit replacement may produce a new initial mapping; native additions/removals use replacement=False and are delivered once as the original change batch.
- `callback` is a framework-owned membership-change signal, not a data callback. Do not assign it from application code.
- `receive_updates(changes) -> None` applies native ADDED/REMOVED changes to committed membership.

Use `a.stream(resource, values=False)` to receive change mappings. Independent Streams may share a Resource or observe overlapping IDs. Physical observation follows the union of committed membership; an empty Resource does not end a live Stream. Drop the consumer's Stream and iterator references to retire observation. There is no public subscription or unsubscription method. Initial mappings and subsequent native events are admitted into the consuming event loop; event batches may coalesce or repeat. No per-write delivery guarantee or atomic read-to-observation boundary exists.

## DataManager extension contract

`a.DataManager.get_thread() -> a.Thread` takes no arguments and returns the same shared daemon execution destination, starting it on first access. All subclasses inherit this contract. Callers may submit operations using `run()` but must not stop this borrowed Thread. Startup failures propagate from Thread.start(); no separate restart policy is provided.

A direct subclass of a.DataManager is a singleton source adapter. The common public entry is `a.stream(source, once=False, values=True)`. Source adapters call inherited receive_updates with their native batch; Tracker uses the existing tracking lifecycle methods.

The private hook `_subscribe(ids, initial_ids, affected_ids)` applies desired physical observation for its identity domain and returns the requested initial mapping or None. ids=None means finite initial delivery without observation. affected_ids describes the relevant old/new membership for avoiding unnecessary filesystem startup. The default hook is a no-op; sources with no physical observation need no override. `_match(ids, changes)` returns the matching canonical mapping. Optional tracking hooks retain their previous no-op defaults. Recording accepts a single int/string or an iterable of IDs; None is ignored. Direct subclasses are discovered by Python inheritance, not by an additional registry.

Global identity uniqueness is a required invariant. Different O forks can currently contain equal integer IDs; correct combined observation across independent O stores is not established. The owner explicitly deferred this issue until the resource migration is complete. Do not silently qualify IDs or introduce a new registry.

## Files and directories

File and Directory inherit FilesystemItem, not Resource. A carrier's get_path() is its real, absolute physical path. get_lib(), get_route() and get_namespace() preserve supplying library, logical route and effective namespace. These coordinates are not alternative observation IDs.

Physical access and format interpretation are separate operations. See the
[File access and View contract](future.view.md) for signatures, examples and
lifecycle constraints. Namespace attributes still expose interpreted ordinary
objects and live File/Log carriers for .stream/.log formats. Native mutations invalidate affected
namespace bindings; external edits do not guarantee refresh of ordinary cached
attributes. Use a View to observe the current effective namespace.

`Directory.list(mask='*', recursive=False)` returns discovered carriers matching the basename glob, optionally traversing descendants even when a directory name itself does not match. Iteration and listing discover physical entries across the supplying library's inherited directory layers using native resolution. A directory name or a file basename without its extension in a higher layer hides the same name in lower layers, including across file formats and carrier types. Distinct exact filenames within the winning layer remain discoverable. A resolved carrier must correspond to the physical entry being enumerated; extensionless lookup aliases do not introduce extra entries. Explicit exact-filename reads retain their existing resolution contract. External directories retain physical listing. Iterating a library itself and running the tests of one library layer retain their local-only discovery contracts. Initial observation uses the same effective listing. `File.get_resource()` and `Directory.get_resource()` describe their own path and (for Directory) discovered descendants without starting observation. Use `a.stream(file)` or `a.stream(directory, values=False)` for independent consumers.

```python
from almasi import a

# directory is an existing a.Directory with settings.json.
with a.services.Tracker.track_reads() as dependencies:
	settings = directory.load('settings.json')

async for changes in a.stream(dependencies, values=False):
	print(changes)
```

FileManager uses DataManager's shared daemon Thread and watchfiles.awatch with native event batches. Watcher execution and asynchronous cancellation use Thread.run and Future.acancel; registration topology remains serialized in that Thread. It shares covering watcher roots and stores only root-to-Future, starting and stopping tasks as the desired Resource membership changes. Initial filesystem IDs are ADDED; existing paths reported as native additions become CHANGED. Modified paths match exact observed IDs and descendants of observed directories. Newly added files and directories under observed directories can be admitted; deletion matches affected observed descendants and removed paths under observed directories. When a root disappears before native registration, a missing-root error is translated to a deletion batch. Other errors are not silently swallowed. A native watcher failure can terminate observation while Resources remain registered; automatic recovery is explicitly deferred by the owner.

The startup gap remains: writes before native observation begins may be missed. Directory membership is intentionally physical observation after initial effective discovery. The owner accepts this contract: existing effective inherited files are observed by their physical IDs; newly created files are admitted only under a physical directory that is already observed. A new file in an unobserved inherited layer is not delivered solely because of namespace inheritance. Changes in override visibility do not automatically recompute effective membership. Consumers of raw Resource streams must not assume a live logical namespace catalog. Directory.view() and Directory.view_modules() provide the effective logical projection separately. Admission of newly added subtrees, symlink traversal/cycles, and concurrent cancellation/delivery require further verification. A removed File source ends its stream; an empty Resource can receive a replacement membership without a new Stream.

## Tracker

`a.services.Tracker.track_reads(resource=None)` and `track_writes(resource=None)` are context managers, yielding a new Resource or the supplied one. Tracker collects candidate IDs locally; `resource.observed_ids` always describes actual observation, never the candidates. Successful outermost collection for that Resource in the execution context replaces the observed set without replacing the Stream. Failed collection does not publish candidates. Native updates continue to match committed membership during tracking; they are not suppressed. A failed computation discards only its candidate dependencies, not real native membership changes. Do not concurrently track or change membership on the same Resource. Matching nested scopes collect into separate sets, including reads/writes within nested scopes in their enclosing matching scopes. Execution contexts are isolated by thread and asyncio task. Read and write scopes are independent.

```python
from almasi import a

with a.services.Tracker.track_reads() as resource:
	value = directory.load('settings.json')

stream = a.stream(resource, values=False)
with a.services.Tracker.track_reads(resource):
	value = directory.load('other.json')

async for changes in stream:
	print(changes)
```

If successful collection changes dependencies, Resource signals replacement of its committed set; DataManager retains the same Stream. This may produce a new initial ADDED mapping. An unchanged set preserves observation. An exception in the computation leaves observed membership unaffected by candidate collection, and normal scope cleanup restores instrumentation. Installer.install(record) and Installer.uninstall() call their source-specific private _install(record) and _uninstall() hooks through a.__succeed_or_fail__(operation, *args). Any BaseException from either hook is logged at CRITICAL with its traceback and terminates the process with exit status 1, without rollback or ordinary shutdown. This applies to direct Installer calls and tracking scopes alike. Application exceptions inside a tracking scope are not fatal by this policy. Source hooks outside Installer (including O write tracking) are not covered by this guarantee.

FileReadTracking installs temporary properties for cached data-file namespace attributes and intercepts cold namespace access and explicit File.read() and File.load() calls. Semantic loading of executable Python components (.py) is excluded, for both cached and cold namespace access; explicit raw reads of Python source are tracked. Explicit File change streams and path-based Resource observation remain available for Python files. Last scope exit restores the native methods and removes installed properties. Inactive reads avoid persistent tracking descriptors. FileManager implements read tracking; filesystem write tracking is not implemented. O write tracking must collect successful local commits in the originating execution context, not remote invalidations or aborted writes; its full verification belongs to O. Handling writes committed before a subsequently failed scope remains unresolved. Computed value caching and MCP read integration are not responsibilities of Tracker.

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
streaming; every successful call returns a.Stream. File (including Log as raw physical bytes), Directory and Resource are supported sources. Directory and Resource require values=False; otherwise TypeError is raised. By default, the Stream
delivers existing bytes and subsequent appended bytes, with an independent
offset per consumer. With values=False it delivers native change dictionaries,
including the initial ADDED mapping. With once=True it delivers the initial
data or mapping and ends without starting an observation. Live calls require
a running asyncio event loop, and source callbacks schedule delivery in that
loop. Normal file deletion ends the stream; read failures end it with the
original exception. Native watcher startup and coalescing limitations above
also apply to live streams; streams do not promise a record per write.
The consumer owns the Stream reference; dropping its last strong reference
schedules retirement of the corresponding Resource through DataManager's weak-reference key on the shared Thread. The Stream is not retained; registry and physical observation cleanup are asynchronous. Closed consumer-loop delivery also schedules retirement there. Explicit terminal delivery still retires directly. Finite one-shot reads do not start the shared Thread.
View and Reloadable retain synchronous initial loading and use ordinary Stream consumers for subsequent asynchronous updates on the existing shared Thread. No public callback subscription API remains.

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
Tracker, View and Reloadable use the same observation mechanism; O and protocol compatibility require coordinated verification.

## Historical verification and remaining work

Core runtime revision 5583371965c2d9a09c9e0436bb01f35f118d647c passed [native Core tests on Python 3.11 and 3.13](https://github.com/WordWield/almasi.a/actions/runs/46440648646): 24 classes, 220 methods on each version, including disappearance before watcher startup. [Stream/Log/Process verification and benchmark](https://github.com/WordWield/almasi.a/actions/runs/46441802071) passed at 0edc017e46b108b2aa798ee00b95d26f633806f1 (same runtime; benchmark-only revision), comparing the old master, migrated native-only Stream and queued metadata variant in six alternating rounds. Median ordinary writes in microseconds: 256 B 3.051 to 3.045; 64 KiB 14.421 to 14.792; 1 MiB 140.297 to 143.185. The largest measured regression against master among all read/write cases was 7.80%. This is a storage benchmark, not a bound on live subscriber throughput or latency. Compared with migrated native-only Stream, small writes incur roughly 11–13.5% overhead. Earlier large regressions were not reproduced in the paired experiment.

The historical results above do not verify PR #101. Current Core CI, coordinated O migration, mixed O/file observations, full O performance records, and downstream consumers remain to be verified. Known limitations above must not be mistaken for approved future implementations. The historical design discussion is preserved in Git under the former future.resources.md and architecture.resource.md paths.
