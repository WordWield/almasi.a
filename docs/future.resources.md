# Future: Unified Resources and Data Tracking

**Status:** Architectural agreement from the discussion of 2026-11-28 and subsequent Core contract decisions. Not implemented.
**Upon implementation:** Rename this document to `docs/architecture.resources.md` and update it to describe the implemented architecture. Reconcile the superseded `docs/architecture.resource.md` and related O documentation so the implemented contract has one authoritative description rather than contradictory old and new contracts.
**Scope:** `almasi.a` and `almasi.o`. MCP and Web are subsequent consumers.
**Baseline:** A master at `bc166d0edf63d202e002abe4dda4df62bc5b882b`; O Changes rename in [PR #25](https://github.com/WordWield/almasi.o/pull/25), head `8aa5f2f533062d9da0d74ea0baa45d428d22e473`.

This document records the architectural decisions made in the discussion, including the alternatives that were rejected and the problems that remain open. Review status (2026-11-29): the latest explicit owner corrections to Resource and DataManager are incorporated. Earlier sections retain their prior wording pending verification against the original full conversation; their presence alone is not evidence of owner approval. It does not describe the current implemented API. Examples below express the intended contract, not executable examples of the current system. The current implementation remains documented in [architecture.resource.md](architecture.resource.md).

## 1. Intent and necessary symmetry

We have multiple observable data systems. Filesystem and O differ in how they read, write, identify and discover their data. They should not differ unnecessarily in how observation is represented, how dependencies are collected, how changes reach a consumer, or how observation ends.

Separate the data from the observation of the data. A Resource represents an observed set of identities, not a particular data type or storage implementation. A Resource can observe files, O entities, or both at once.

The common subscription machinery belongs in Core. Source-specific behavior belongs to the service that owns the source. Preserve the existing behavior and performance of the underlying data systems unless a specific architectural change requires otherwise.

Do not introduce a new entity merely to connect the existing entities.

## 2. Entities and responsibility

| Entity | Responsibility |
| --- | --- |
| `a.Resource` | Own the observed IDs, a single upstream callback and the observation lifecycle; receive changes, maintain membership and propagate changes upstream. |
| `DataManager` | Common base class for observable data services. Own the common observation and matching machinery and exclusively manage one shared list of active Resources. Subclasses operate on IDs only. |
| File-side DataManager subclass (name pending) | Direct integration with watchfiles, file-specific matching and event interpretation, and watcher lifetime. Replaces the existing `a.services.Filesystem`. |
| O-side DataManager subclass (name pending) | O-specific committed changes and matching; source of local write tracking. Existing `o.services.Changes` is the current producer/integration point. |
| `a.services.Tracker` | Common scoped collection of read/write identities and construction or replacement of a Resource's dependencies. |
| `File`, `Directory` | Own file and directory behavior and explicit creation of a Resource for their data. |
| `FilesystemItem` | Common filesystem carrier identity and existing shared File/Directory functionality, independent of Resource. |

DataManager is the common base of the two source-specific managers, not a central service or an intermediary between another observer service and Resource. The existing Filesystem service is to be removed and replaced by a DataManager subclass directly consuming watchfiles events. The O-side subclass integrates with the existing committed-change path. The two managers retain only their necessary source-specific differences. In the rest of this document, references to the future file-side manager mean this replacement, not a retained Filesystem service.

**Naming requirement:** the two subclass names must be symmetric but distinct because O inherits A's namespace. Identical service names would shadow the inherited service. The owner approved `a.services.FileManager`; `o.services.ObjectManager` remains a proposed name. The earlier proposal `a.services.Data` / `o.services.Data` was rejected because of shadowing. Do not interpret the proposed names as a decision to rename the O-side source before agreement.

There is no universal DataItem base class. All observable data need identity, not necessarily a common Python ancestor. O's existing data classes do not have to inherit a new class to participate.

## 3. Identity

All observable data across the system have globally unique IDs:

- Files and directories: canonical absolute physical paths (strings).
- O entities: existing integer IDs.

Paths and integers cannot collide with each other. The agreed design requires that IDs also be unique within each of those domains across the observable system. Under that invariant, the Resource uses one ordinary set containing strings and integers. No composite identity, manager-qualified key, ID wrapper or new identity registry is part of the agreed design.

**Existing-implementation verification, not a new design decision:** O's [Id service](https://github.com/WordWield/almasi.o/blob/8aa5f2f533062d9da0d74ea0baa45d428d22e473/root/services/id.py) hashes prototypes deterministically, while forks have independent O services and stores. The same prototype in two forks can therefore have the same numeric ID. The existing [Tracker documentation](https://github.com/WordWield/almasi.o/blob/8aa5f2f533062d9da0d74ea0baa45d428d22e473/docs/architecture.tracker.md) explicitly warns about aggregating dependencies across forks. The path/int distinction alone does not prove global uniqueness across multiple O forks. The owner explicitly deferred resolution of the cross-fork identity problem until after implementing the Resource architecture. A completion-triggered reminder has been configured. Do not silently add qualified keys, change O's identity scheme or claim that cross-fork observation is already safe; the deferral is not a guarantee of cross-fork correctness.

Directory identity exists independently of the identities of its members. The path of the directory itself is an observable ID.

This is a system invariant: any future observable source must preserve global uniqueness. This document does not introduce an identity allocator or prescribe a new ID representation for future sources.

## 4. Resource

### 4.1. Observed identities

The Resource owns `observed_ids`, a set of the identities it observes. It is the authoritative set, not a copy of a dependency set owned by a DataManager.

The base DataManager owns and exclusively manages one common list of active Resource references. Resource calls the base lifecycle methods rather than modifying that list. The base matches incoming changes against each Resource's own `observed_ids`, passing only IDs to any source-specific matching operation. Global ID uniqueness eliminates the need to register a Resource with individual managers or store source-manager references in Resource. No additional persistent global union of IDs or per-manager dependency set is maintained.

A single Resource may contain IDs from more than one data manager, from more than one directory and from individual files or O entities. No Resource-level collection-specific state is necessary.

The Resource exposes `receive_updates(changes)`, where `changes` is a dictionary mapping an observed or newly admitted ID to a change type: `dict[str | int, str]`. There is no additional metadata, nested event object, or None event value. This is a mapping of changes to identities, not a mapping of new data values or a history of operations. The logical change kinds are:

| Change | Resource action |
| --- | --- |
| `ADDED` | Add the ID to `observed_ids`. |
| `REMOVED` | Remove the ID from `observed_ids`. |
| `CHANGED` | Keep the ID in `observed_ids`. |

The manager supplies only the changes relevant to this Resource, including newly admitted directory members. Apply the membership changes and propagate the resulting change notification to the higher-level subscriber. CHANGED alone does not admit an unknown ID. The Resource does not infer source-specific membership or inspect filesystem paths to decide which additional changes should have occurred. That is the responsibility of the source manager.

The three event types are string constants owned by `a.DataManager`: `ADDED = 'added'`, `REMOVED = 'removed'`, `CHANGED = 'changed'`. No separate Enum or integer encoding is required.

### 4.2. Subscription and lifetime

Intended API:

~~~python
resource.subscribe(callback)
resource.unsubscribe()
~~~

Here "upstream" means the higher-level consumer of Resource notifications (for example MCP), not the data source. Resource holds exactly one callback and invokes it with the relevant `changes` dictionary. No subscriber ID, subscription handle, callback registry, or ID-to-callback routing is required. The upstream layer owns any necessary subscription identities and client fan-out.

Creation of a Resource, including leaving a tracking context that creates a new Resource, does not start observation. A newly constructed Resource may have an empty set while its dependencies are being collected; this is not an active observation. Observation begins when the higher-level subscriber calls `resource.subscribe(callback)`. The Resource must not silently skip subscription or callback registration because its initial `observed_ids` is empty. Resource checks for an empty set when receiving updates.

Initial `ADDED` notification belongs to FileManager, not the common DataManager or Resource. It describes initial file membership, including an observed directory's own ID, rather than a physical creation event. O subscriptions do not generate ADDED. DataManager must retain source-independent registration and delivery; the initial notification must reach the newly subscribed Resource without broadcasting fictitious additions to existing Resources. In the review implementation, `_subscribe(ids)` returns an initial change mapping or None. DataManager combines any returned changes and delivers them through `resource.receive_updates()` to the newly registered Resource only, after all loaded source hooks return. FileManager returns ADDED for every requested string ID, including the directory itself and all recursively listed descendants. O returns None. No extra enumeration or callback registry is needed.

Observation ends in either case:

1. Resource receives updates and detects that its `observed_ids` is empty; it calls its own `unsubscribe()`.
2. The higher-level subscriber calls `resource.unsubscribe()`.

Both cases converge on `Resource.unsubscribe()`, which calls `DataManager.unsubscribe(resource)`. DataManager releases its reference to Resource only in that operation; it does not check for empty IDs in `receive_updates()` or modify Resource's callback or other internal state. The base DataManager removes the Resource from its shared active list and calls `_unsubscribe(ids)` on its subclasses only for IDs not observed by any remaining Resource, allowing sources to release unnecessary observation. Stop only the observation belonging to this Resource: other Resources observing the same data remain valid. A source's underlying shared watcher is needed only while there are active observations requiring it.

Deliver the removal event to the upstream subscriber even when the last ID is removed. Release does not mean deleting the underlying data.

A delivered `REMOVED` event is terminal for an individually observed identity (O does not emit this event): when an item is removed, it leaves the observed set. If it later reappears with the same ID, it is not automatically observed again. An explicit new observation is possible. The directory case is different because a still-observed directory admits newly added members through its own identity.

Notification is a direct invocation of the single callback. On release the Resource must no longer retain that callback as an active subscription. Exact synchronization and release ordering must preserve delivery of the final removal and the lifetime invariants.

### 4.3. Reading is not the common Resource operation

Data observation and data access are different responsibilities. File reading, O computation and stream-range reading do not share a single necessary read signature.

Do not use a single common `read()` signature as a reason to create different observation mechanisms. The old Computed specialization is removed: file and O observations use ordinary Resource. The common observation contract does not itself require a particular read signature.

The exact read/value API of ordinary Resource and the location of the cached computed result remain to be specified. In the existing Computed implementation a matching update invalidates the cached result before notifying consumers; `None` is a valid result distinct from `Undefined`, and the consumer decides when to recompute. Preserve the necessary capability to invalidate, obtain and recompute results with fresh dependencies, without assuming that the old Computed cache implementation must survive or that the new Resource must own the cache. MCP must also retain stream-range reads. This section is not a decision to delete all read/value access from Resource regardless of what the final read boundary requires.

## 5. DataManager

DataManager is the common base for the file-side and O-side managers. The old `a.services.Filesystem` is removed, not retained as a separate service or adapted as an additional intermediary.

The agreed file notification path is:

```text
watchfiles → file-side DataManager subclass → Resource → subscriber
```

The subclass consumes native watchfiles events and calls the inherited **public** `receive_updates(changes)` operation. There is no `_receive_updates(changes)` entry point in the agreed common contract and no separate filesystem observation service between watchfiles, the subclass and Resource. Watchfiles is an asynchronous iterator, not a callable notification interface: the subclass passes its native batches directly to the inherited operation. `_match(ids, changes)` selects relevant events and returns the common change mapping with canonical path IDs and preserved change kinds. Directory-specific matching and removal expansion remain source-specific responsibilities, not another service.

### 5.1. Agreed public interface

| Method | Caller and responsibility | Status |
| --- | --- | --- |
| `subscribe(resource)` | Register the Resource and call source subscription hooks with its full ID set. Initial file notifications originate in FileManager and are delivered only to the new Resource. | Implemented; Core activates FileManager automatically. Native verification pending. |
| `unsubscribe(resource)` | Remove the Resource from the common active list and pass only IDs no longer observed by any remaining Resource to source unsubscription hooks. | Agreed. |
| `receive_updates(changes)` | Source-specific subclasses pass native event batches directly to the common matching/delivery operation; `_match()` returns the common ID-to-change-type dictionary. | Agreed. |

The common event constants are `DataManager.ADDED = 'added'`, `DataManager.REMOVED = 'removed'`, and `DataManager.CHANGED = 'changed'`.

Each manager owns native event reception and passes the native batch to the inherited `receive_updates(changes)` without normalizing it first. Its `_match()` interprets the native batch and returns normalized Resource changes. The common operation is delivery, not the native source callback. Only the base implementation iterates the shared list and delivers the relevant mapping via `resource.receive_updates(changes)`. The source-specific matching method `_match(ids, changes)` receives the Resource's ID set, not the Resource. There is no separate dependency scope owned by the manager. Any necessary optimization must preserve this ownership and be justified by measurements, not reintroduce the earlier dependency-set grouping by default.

Exact ID membership is a set lookup. O uses exact ID matching. The file-side manager additionally understands whether an event belongs to an observed directory, since it is the only source with that directory-membership responsibility.

Do not duplicate the observed set in the manager or group subscriptions by a frozenset key. The rejected grouping model was a dictionary of dependency sets to callbacks (including the variant mapping a frozenset to a set of callbacks). A Resource's dependency set can change while the Resource and its subscriber remain the same. Sharing a mutable membership set or re-keying a dictionary around it introduces unnecessary machinery. Keeping the set in Resource and referencing that Resource avoids the competing ownership.

DataManager does not need to know about MCP URLs, controller methods, application state or Web.

### 5.2. Source observation lifecycle

`DataManager.subscribe(resource)` and `DataManager.unsubscribe(resource)` manage the common list in the base and dispatch the full subscribed ID set to `_subscribe(ids)` and only IDs no longer observed by any remaining Resource to `_unsubscribe(ids)` on loaded direct subclasses, using native Python subclass discovery and canonical Almasi singleton instances. All three source hooks (`_subscribe`, `_unsubscribe`, `_match`) require explicit subclass implementations; the base raises `NotImplementedError`. There is no explicit source registration, manager registry, or manager reference in Resource. The private `_subscribe(ids)` hook may return a normalized initial change mapping or None; the base delivers the combined initial mapping only to the new Resource before subscribe returns. The O-side manager explicitly implements subscription hooks as no-ops: its change source is already active independently of Resource subscriptions. The base subtracts every remaining Resource's observed IDs from a copy of the removed Resource's IDs and calls the unsubscription hooks only if the resulting set is nonempty. The file-side manager owns physical watcher lifecycle; it does not need access to other Resources' ID sets. Source implementations need not know about Resource instances, callbacks, or the active list. The base calls the subclass hooks directly; there is no `_broadcast()` dispatch method.

For explicit unsubscription, pass only IDs no longer observed by any remaining Resource. Subscription still receives the full ID set. For dependency replacement, Tracker retains the same Resource and saves its callback, calls Resource.unsubscribe() (which delegates to DataManager.unsubscribe()) before replacing the ID set, then calls Resource.subscribe(callback) for a nonempty replacement if there was a subscriber. Unsubscription releases only IDs unused by other Resources; subscription receives the full new set. An empty replacement releases the subscription; an unchanged set does not restart observation. No new public method is needed. Atomic handoff and concurrent delivery still require verification.

### 5.2.1. Tracking lifecycle (owner approved)

Tracker remains a separate Core service. DataManager exposes four class methods,
returning None. The start methods receive the corresponding recording callable;
end methods take no arguments:

| Method | Source hook |
| --- | --- |
| `start_read_tracking(record)` | `_start_read_tracking(record)` |
| `end_read_tracking()` | `_end_read_tracking()` |
| `start_write_tracking(record)` | `_start_write_tracking(record)` |
| `end_write_tracking()` | `_end_write_tracking()` |

Each method synchronously calls the corresponding private hook on every loaded
direct DataManager subclass's canonical singleton, using the same native
discovery as subscription. The default hooks do nothing; FileManager inherits
them unchanged. ObjectManager owns installation and removal of O-specific read
interceptors, preserving overlapping and nested read scopes. It need not
override write hooks unless source-specific instrumentation is necessary.

Tracker calls the matching start and end methods on entry and exit of each
tracking scope, including exit after an exception. Tracker owns context
isolation, ID collection and Resource dependency replacement; DataManager does
not acquire those responsibilities. No mode flag, extra registration,
context-manager wrapper or tracking state is introduced into DataManager.
Source exceptions propagate; failure recovery for partially started scopes and
sources loaded during an active scope still need verification with Tracker
integration. These hooks are infrastructure APIs for Tracker, not application
calls. The start methods forward the same callable unchanged; DataManager does
not store it or depend on Tracker's recording API.

### 5.3. ChangeQueue: approved independent batching component

The owner approved `a.ChangeQueue` as an ordinary `a.Module`, not a Singleton,
with constructor `ChangeQueue(on_change, interval_ms=100)` and
`submit(changes, group=None)`. `on_change(changes, group)` receives a coalesced
batch on the instance's single worker. The window is configurable in
milliseconds and defaults to 100 ms; O can use 0.1 ms to retain its old window.

The component owns the blocking queue, first-event accumulation window,
captured burst size and built-in coalescing. It merges adjacent equal groups
and compatible ID-to-change dictionaries, preserving boundaries when the
same ID has conflicting change kinds. It does not interpret group values,
own subscribers, match Resources, invalidate caches or reference O/Transport.
The owner additionally approved native list/set/frozenset ID batches and
None for full invalidation. Identifier batches are unioned on the worker and
delivered as frozenset; None dominates its adjacent group. Dictionary and
identifier representations retain separate delivery boundaries. This allows
O to retain its existing zero-copy commit publication contract.
The producer queues the existing batch without copying or iterating it;
submitted batches and group values must not be mutated afterward.

The implementation and precise lifecycle/error contract are documented in
[architecture.change_queue.md](architecture.change_queue.md). This addition
does not wire ChangeQueue into FileManager, replace Changes, introduce an
ObjectManager wrapper, or change DataManager's approved observation contract.
O event conversion, full invalidation, source integration and the existing
sparse/dense matching performance remain separate integration work.

## 6. File-side DataManager and filesystem carriers

### FileManager review candidate

Core's `a.start()` takes no arguments and returns None. It resolves its native `a.services.FileManager` singleton after Core's canonical library and plugins are published. The final line of `a.py` invokes `A.__instance__.start()` automatically; consumers need no separate startup call. Repeated calls on the canonical A face reuse the loaded singleton. O activates its ObjectManager through its existing explicit startup. DataManager uses only loaded direct subclasses and needs no registry or source-specific loading rules. FileManager's class and instance are available on import, but its watcher event loop and daemon thread start only on the first nonempty filesystem subscription, under a private lock. O-only subscriptions and tracking-scope entry do not start that loop. Individual watcher tasks stop when their registered paths are no longer needed; the loop remains available for subsequent subscriptions.

`root/services/file_manager.py` implements the three inherited source hooks. `_subscribe(ids)` and `_unsubscribe(ids)` schedule physical observation changes in the watcher loop; only string path IDs participate. Native recursive watchers are shared by non-overlapping parent roots, with physical path registrations and native task state owned by FileManager, not a second Resource or callback registry. `_watch()` passes each `set[tuple[watchfiles.Change, str]]` directly to inherited `receive_updates(changes)`. `_match()` translates relevant events to the Resource dictionary, matches file additions beneath observed directories, and expands deletion to affected observed descendants. Native deletion also removes the corresponding physical path registrations, because Resource removes deleted IDs before calling unsubscribe. If a batch contains conflicting events for an ID, deletion takes precedence, and addition takes precedence over modification in this candidate; this policy still needs review.

**Internal file change publication (owner approved):** `a.services.FileManager.publish(changes) -> None` accepts a native-shaped set of `(watchfiles.Change.modified, path)` pairs for successful internal writes. Paths are strings and are normalized by the existing matcher. The caller must not mutate the submitted set. When the filesystem observation loop has started, publish schedules the inherited `receive_updates(changes)` on that same loop via `call_soon_threadsafe`. Before the first filesystem subscription, no loop is started and publication has no effect. No new worker, queue, registry or callback path is introduced. The method returns without waiting for callbacks; live notifications from both sources execute on FileManager's loop. Initial ADDED delivery retains its existing synchronous subscription contract. Native deletion and membership processing remain owned by the watcher. No exact-once delivery, per-write notification, or new coalescing policy is promised.

~~~python
from watchfiles import Change
from almasi import a

a.services.FileManager.publish({(Change.modified, '/absolute/path/to/file')})
~~~

This is a physical-observation review candidate, not a completed migration. Existing Filesystem remains temporarily for its unmigrated consumers. Namespace membership and reload invalidation, deployment deferral, effective namespace changes, subtree admission without individual file events, watcher handoff gaps, source loading and dependency replacement remain open. No new public methods have been introduced. Native integration has not yet been tested.

The file-side manager replaces the existing Filesystem service completely. References to the existing implementation below identify capabilities to preserve, not permission to retain its observation architecture.

### 6.1. File and Directory are not Resources

The inheritance split is implemented. File and Directory inherit `FilesystemItem(Module)` from `lib/filesystem_item.py`, independently of Resource. The former `FilesystemResource` class and file have been removed. Explicit subscriptions now construct a Resource directly; legacy carrier delegation is removed.

Preserve the common carrier identity:

- Source library (`__lib__`) and effective namespace (`_namespace_lib`).
- Canonical path (`__path__`) and logical route (`__route__`).
- Existing getters `get_path()`, `get_lib()`, `get_namespace()`, `get_route()`, `get_name()`, `get_stem()`.
- Existing carrier representation. Remove the old Filesystem service reference and use the agreed new manager contract where needed.

The old inherited observation hook and callback subscription delegation have been removed. Do not add a separate universal DataItem class, nor define a base method simply to give two distinct implementations the same name.

File owns its file access; Directory owns its namespace and collection behavior. Both provide `subscribe()`, but the methods create different initial observed sets. The shared method returns an active ordinary Resource.

### 6.1.1. Namespace caching and explicit reads

A and Directory are the sole owners of realized namespace value caches. Namespace attribute access caches resolved values, including None. Carrier caches in `__children__` are retained. File has no content cache: `File.read()` invokes the loader on every call; the redundant `File.load()` method is removed, and `Directory.read(name)` also reads explicitly without a content cache. Python source loaders still use canonical module and singleton identity. Existing references to previously returned values are not refreshed. The redundant cache switches and their flags have been removed from A and Directory.

**Owner-approved reading and observation contract (2026-11-29):** namespace attribute access (`mylib.myfile` or `mylib.mydir.myfile`) may return a previously cached value. Explicit `file.read()` or `directory.read(name)` invokes the loader without a File or namespace value cache. For data files, use explicit reads whenever current contents are required. This does not imply reloading Python modules or changing their canonical identities.

Observation and namespace caching are independent. Subscribing or unsubscribing must not disable, enable or restore namespace caching. No observed-ID cache policy, cache reference counts, or carrier lookup registry is required for subscription lifetimes. Native mutation/reload invalidation is a separate concern.

**Controller migration requirement:** controllers (including MCP and Web consumers) that retrieve current file data, particularly in response to a Resource notification, must use `File.read()` or `Directory.read(name)` rather than a cached namespace attribute. A notification signals a change, not the new contents; a removed path need not be readable. This is a requirement for subsequent controller implementation, not a new controller API.

Cyclic directory links, effective namespace membership and tracking integration remain separate open questions.

### 6.2. Explicit observation

Implemented carrier API:

~~~python
resource = file.subscribe(callback)
~~~

A file observation begins with the file's own path as its only observed ID.

~~~python
resource = directory.subscribe(callback)
~~~

Directory provides its own listing for subscription: the directory's own ID and all the applicable file IDs inside it. Directory determines the composition of its collection; the base DataManager receives the Resource with the initial set already populated; its file-side subclass receives only IDs. The ownership rule is not limited to initial subscription: the manager must not take over listing the files inside Directory or resolving its effective collection. This does not prevent the manager from interpreting native events or matching them against known observed IDs.

Directory.list(mask='*', recursive=False) returns a flat list of resolved File and Directory carriers without loading their contents. The mask is a case-sensitive fnmatch pattern applied to physical basenames. By default only immediate children are listed. With recursive=True, descent includes every directory returned by existing iteration, even when its own name does not match the mask. The receiving Directory itself is not included.

For example, `directory.list('*.json', recursive=True)` lists matching carriers in nested directories. Listing retains the existing iteration and namespace resolution rules; it does not guarantee a complete inherited namespace listing or detect cyclic directory links. The shared subscribe(callback) method includes the carrier's own path and, for directories, every recursively listed descendant path. The callback receives the Resource change mapping. Call resource.unsubscribe() to stop observation. Neither operation should change namespace caching. The review implementation no longer changes cache settings during subscription; the native test checks preservation of an existing namespace binding. Core source activation is implemented; native verification remains pending.

### 6.3. New files and directory identity

A native watchfiles subscription to a directory receives additions for paths that were not previously known. `awatch` provides batches of change-kind/path pairs to its caller; it does not require prior subscription to each child path. It does not guarantee a separate modified event on the parent directory when a file is added.

A Resource observing a directory might start with:

~~~python
observed_ids = {
	'/app',
	'/app/main.js',
}
~~~

When the file-side manager receives an addition for `/app/style.css`, the new file is not yet in the set. But `/app` is. The file-side manager matches the new file to the observed directory and sends `ADDED` for the file's path. Membership matching is by actual path ancestry, not an arbitrary string prefix (for example, `/app2/file` is not inside `/app`). A file-only subscription does not acquire new siblings just because the native watcher is watching their common parent. Resource adds that ID and propagates the event.

There is no new collection ID field in Resource, no extra collection subscription object and no need for a second set merely to keep an empty directory alive.

When the last child is removed, the directory's own ID remains. Observation continues and newly added children can be observed. Removing the directory's own ID ends observation of that collection. The Resource itself is released only when its entire observed set becomes empty, or on explicit unsubscribe.

A file content change belongs to the file ID. Do not track or emit a synthetic parent-directory change merely because one of its files was modified. Directory observation concerns its membership as well as the files included in the observed set.

### 6.4. Removal of a directory

A native watcher might report removal of a directory without a separate removal for every descendant.

The file-side manager owns this interpretation. It must send `REMOVED` for all affected observed IDs, including the directory itself and the observed descendants that have disappeared. It can use the identities already present in the Resource's set; the Resource does not need to understand path hierarchy or query the filesystem.

The alternative of keeping a separate collection_id in Resource and clearing the whole set on its removal was rejected: a Resource can observe several directories, unrelated files and O entities. Removing one collection must not remove the other dependencies.

### 6.5. Physical changes and namespace ownership

The file-side DataManager subclass watches physical changes directly through watchfiles and owns source-specific event matching. Consumers that require current file data use explicit reads; the subscription lifecycle does not manage namespace caching. The current implementation already consumes change-kind/path pairs from watchfiles but discards the event kind. The replacement must preserve the kind. Shared physical watcher roots and consumption of the asynchronous event stream are capabilities to preserve as necessary, not reasons to retain a separate Filesystem service.

The existing Filesystem service also resolves effective namespace membership across inherited library roots. In the new architecture Directory, not the file-side manager, owns the listing and effective namespace composition. Do not preserve that responsibility in two owners.

The exact runtime handling of an inherited visible file changing, an overridden hidden file changing, or deletion of an override exposing an inherited file has not been settled for the new API. These existing cases must be considered explicitly rather than silently losing behavior. In particular, a change of physical membership is not automatically a change of effective namespace membership. If an added or moved-in subtree is reported without individual child additions, complete collection membership still has to come from Directory, not a new listing implementation in the file-side manager. The exact handoff is open. No new inheritance-resolution machinery is authorized here.

Existing Filesystem behavior also includes deferred change delivery during deployment (`defer_changes(root)`) and cache invalidation before notification. Preserve necessary deployment behavior. Explicit reads no longer depend on invalidating a namespace cache before notification. Any remaining namespace membership or Python reload invalidation requirements must be reviewed independently of subscription caching; their adaptation remains open.

Keep the change kind from the source instead of reducing every source event to an undifferentiated changed path where the kind is meaningful. The agreed common event names are logical names, not a requirement that watchfiles use those exact names.

## 7. Tracker

Tracker belongs to Core, not O. It provides two context managers with the same Resource contract.

### 7.1. Proposed public interface

| Method | Responsibility |
| --- | --- |
| `track_reads(resource=None)` | Collect read dependencies in a scope and yield a Resource. |
| `track_writes(resource=None)` | Collect successful writes in a scope and yield a Resource. |

The two methods express the agreed context-manager contract. Tracker passes its private `_record_reads(ids)` and `_record_writes(ids)` bound methods through the corresponding DataManager start hooks. Both accept a single integer or string ID, or a collection of IDs, without forcing a source to wrap individual identities or unpack batches. No public recording method is exposed on Tracker. The recording callbacks ignore `None`, leaving already collected IDs intact. O still delivers full invalidation to observers independently. The committed write callback is connected through Memory.submit_changes as described in section 8.1; native integration remains to be verified. See section 7.3.

### 7.2. Context contract

~~~python
with a.services.Tracker.track_reads() as resource:
	value = file.read()
~~~

~~~python
with a.services.Tracker.track_writes() as resource:
	directory.write('example.txt', 'content')
~~~

Both start collecting identities at entry and stop collecting at exit. Reads and writes differ by the operation being observed, not by the kind of Resource they produce.

Both accept an existing Resource:

~~~python
with a.services.Tracker.track_reads(existing_resource) as resource:
	value = file.read()
~~~

~~~python
with a.services.Tracker.track_writes(existing_resource) as resource:
	directory.write('example.txt', 'content')
~~~

When no Resource is supplied, the context creates one. When an existing Resource is supplied, its identity and upstream subscription are preserved. On successful exit, the collected IDs replace its previous set, not merely extend it. This is how recomputation replaces dependencies. If the Resource is subscribed, Tracker uses the existing unsubscribe/subscribe lifecycle with the old callback, as described in section 5.2. Resource identity and its single callback survive replacement. An inactive Resource stays inactive until a higher-level subscriber subscribes. An empty resulting set follows the agreed release rule.

The discussion established successful replacement and preservation of prior dependencies on a failed read recomputation. Do not publish an incomplete read dependency replacement on exception. This does not imply that a tracking context is a transaction: an earlier successful write can survive a later exception. The treatment of an unsuccessful write-tracking block containing already committed writes has not been decided.

Tracker collects dependencies, not a history of operations. O write tracking records committed affected IDs, including IDs affected by deletion. O deletion invalidates an observed identity but does not remove its dependency. A delivered filesystem REMOVED event ends observation of that identity.

Read and write tracking are scoped to the current execution context. Existing O behavior distinguishes the current thread and async task from other threads/tasks; write tracking also distinguishes local from remote changes and successful commits from rolled-back changes. Preserve those distinctions. A notification received from another process is not a write performed by the local tracking context. Nested and concurrent scopes must not corrupt one another. The existing read-tracking behavior includes reads in nested operations in the enclosing active scope as well as the nested scope. Preserve this behavior rather than tracking only the innermost scope. Tracking observes data access in the caller's context, not unrelated asynchronous watcher delivery.

Read/write tracking of a file records the file's ID, not its parent directory. Explicit observation of a directory's composition is the Directory subscription described above. Do not turn every file access into observation of an entire collection.

File and Directory perform filesystem access; filesystem tracking must include the actual accesses that satisfy the tracking contract. For example, Directory currently owns the named-file write/copy operations, and a cached namespace attribute access may bypass File.read(). The precise read interception points (including already cached file/directory reads), write-success points, tracking of directory listings themselves and treatment of failed/partially successful filesystem operations are not yet fixed. A filesystem watcher notification alone cannot identify the caller that performed a write.

The read-to-observation race between collecting dependencies and beginning observation is consciously deferred to a subsequent version. The present agreement does not require the earlier O-specific in-flight change verification mechanism or introduce a new snapshot/revision protocol to close that gap. This deferral does not relax the agreed membership, release, successful-write or context-isolation rules.

### 7.2.1. Tracker review implementation

The common Tracker maintains separate read and write stacks of ID collections in
thread-local storage, keyed by the current asyncio task (or None for ordinary
synchronous execution) and operation. Empty stacks are removed on scope exit.
The supplied recording callables accept a single int/str ID or a repeatable
collection of IDs. Sources report accesses in the caller's context. Source
instrumentation uses the agreed four DataManager lifecycle methods.

The list-accumulation experiment was rejected; scopes again accumulate sets.
The file queue experiment was rejected: context lookup and queue submission
cost more than direct set insertion. FileChangeQueue is removed. Both file and O
IDs are collected synchronously by the same Tracker; scope completion requires
no queue barrier. ChangeQueue.flush() remains available independently.

The review implementation yields an ordinary Resource and replaces its observed
set on successful completion. For changed dependencies it saves the callback,
unsubscribes through Resource, replaces the IDs, then resubscribes with the
same callback if the new set is nonempty. Inactive Resources remain inactive;
unchanged sets are untouched. A failed scope does not publish a new dependency
set; the final policy for already committed writes in a failing scope remains
open. None is ignored by both recording callbacks; full invalidation delivery
is unaffected. Native write producer verification, filesystem access
recording, concurrent delivery and partial-start recovery remain unfinished.
This is not a completed tracking implementation.

### 7.2.2. Installers

Source managers delegate reversible instrumentation to concrete subclasses of
`a.base.Installer` (`root/base/installer.py`). Implementations live in
`root/installers/`, inherited through the native library namespace. O adds its
own installer there, without a separate discovery or registration system.

| Public method | Contract |
| --- | --- |
| `install(record)` | Activate the source-specific instrumentation for one read tracking scope. The callable accepts source IDs as described in section 7. First entry installs interception; overlapping entries keep it installed. Returns None. |
| `uninstall()` | Release one matching installation scope. The final exit restores the original mechanism. Returns None. |

These are class methods because the interception changes process-wide class
attributes, not per-instance behavior. Pair each successful installation with
one removal. The recording callable is the same context-aware Tracker callback
across overlapping scopes; the installer does not own the collected IDs.
`a.installers.FileReadTracking` is the file-side implementation. FileManager
delegates its existing read tracking hooks to it. A, Directory and File retain
their original implementations and native caches. No instrumentation remains
installed outside tracking.

FileReadTracking temporarily installs properties for realized file bindings,
wraps namespace misses to discover newly realized bindings, and wraps File.read
to record initial and explicit reads. It removes its properties and restores
the original methods on final exit. Full concurrency and failure recovery remain
to be verified; this contract does not establish their correctness.


### 7.3. Verified existing producers and remaining gaps

The following entry points were checked against the existing source code. They demonstrate which observations are already available without adding a new interception mechanism; they do not establish that all new contracts are implemented.

| Producer | Existing entry point | Available information and limitation |
| --- | --- | --- |
| watchfiles | [Existing Filesystem `_watch()`](https://github.com/WordWield/almasi.a/blob/bc166d0edf63d202e002abe4dda4df62bc5b882b/root/services/filesystem.py#L137) | Native batches of `(change, path)` pairs. `added`, `modified`, `deleted` are already available but the old consumer drops the change kind. The replacement subclass can directly consume these batches and invoke `DataManager.receive_updates(changes)` with the common representation. Matching directory membership, effective namespaces and complete subtree changes still requires the agreed source-specific handling. |
| O read interception | [Tracker `_record()` and `_record_id()`](https://github.com/WordWield/almasi.o/blob/8aa5f2f533062d9da0d74ea0baa45d428d22e473/root/services/tracker.py#L69) | Existing integer owner IDs and scoped read interception, including cached reads. No new O field interception mechanism is needed. Installation/removal is delegated through the DataManager tracking hooks in section 5.2.1; the approved read recording callable receives IDs directly. |
| O committed writes | [Changes `publish_change(ids, local=True)`](https://github.com/WordWield/almasi.o/blob/8aa5f2f533062d9da0d74ea0baa45d428d22e473/root/services/changes.py#L259) | Synchronous publication after a successful commit, before asynchronous notification. Already receives a batch of IDs (or `None`) and a local/remote flag. This is the point for local write recording, not the asynchronous delivery worker. `MemoryBatch` already publishes committed IDs; no Memory change is required for this tracking entry point. The batch need not distinguish deletion from other changes: O emits only CHANGED. |
| O observation delivery | [Changes `_update(ids, local=True)`](https://github.com/WordWield/almasi.o/blob/8aa5f2f533062d9da0d74ea0baa45d428d22e473/root/services/changes.py#L97) | Existing delivery path for local and remote invalidation, with remote cache invalidation before dispatch. This is an existing private method, not the proposed public DataManager contract. The new ObjectManager uses the ID-only events and full invalidation `None` to produce CHANGED-only notifications, including deletion. |
| File reads | `File.read()` | File already knows its canonical path and `read()` invokes the loader for every explicit read. However, A and Directory `__getattr__()` store the resolved value in `__dict__`; later attribute reads bypass `File.read()`. Recording reads only from `File.read()` would therefore not provide complete filesystem read tracking. |
| File writes | [Directory `write()` and `copy()`](https://github.com/WordWield/almasi.a/blob/bc166d0edf63d202e002abe4dda4df62bc5b882b/lib/directory.py#L299) | Both have the destination path and execute in the caller's context. Successful completion can be recorded there. Their existing `finally` invalidation also runs on failure and is not a successful-write signal. This verification covers those operations, not every possible filesystem mutation. |

Do not assume that watchfiles delivery can identify which local execution context wrote a file. O committed-ID batches do not need to encode removal; `None` is a full invalidation sentinel, not an observable ID.

## 8. O

O has existing integer identities. Subject to the deferred cross-fork issue in section 3, use those identities without a DataItem ancestor, a new identity system or changes to the internal persistent data classes.

O's Resource observation is exact-ID based. Owner-approved: ObjectManager emits only `CHANGED` for matching O IDs, including creation, modification and deletion. It never emits source-level `ADDED` or `REMOVED`. A deleted entity's ID remains observed; no storage existence check or explicit removal encoding is needed. A later change to the same ID can still invalidate the Resource. O generates no initial ADDED notification; initial file membership is a FileManager responsibility. New dependencies discovered by recomputation are handled by Tracker's replacement operation. For a full invalidation (`None`), ObjectManager emits CHANGED for every observed integer ID.

### 8.1. Writes

MemoryBatch already accumulates the affected owner IDs while writing and only
publishes them after the successful outermost LMDB commit. The approved write
tracking implementation reuses those IDs without intercepting individual
setters, copying the batch, or adding tracking checks to the ordinary commit
path.

Memory.initialize() binds `Memory.submit_changes` to the existing
`o.services.ObjectChangeQueue.submit` method. This infrastructure callable accepts
the committed ID batch (a list of integer IDs or None) and the existing
`local=True` argument. MemoryBatch invokes it at commit time, rather than
capturing it on transaction entry. ObjectManager's private
`_start_write_tracking(record)` and `_end_write_tracking()` hooks switch this
callable for the lifetime of overlapping write scopes. The temporary
ObjectManager callable records the local committed IDs synchronously before
forwarding them to ChangeQueue; forwarding still occurs if recording raises.
On the final scope exit direct ChangeQueue submission is restored. Ordinary
writes therefore do not acquire an extra tracking branch or wrapper.
ChangeQueue and Transport do not need to know about tracking. Remote
notifications continue to submit directly to ChangeQueue, not through Memory.
Tracker ignores None; the invalidation pipeline still receives it.
O ObjectChangeQueue.submit(changes, local: bool) requires the caller to pass a
boolean origin (True for local commits, False for remote invalidation).
The origin is forwarded as the queue group without runtime type validation
on the submission hot path. Non-boolean origins are outside the contract.

This is an infrastructure extension point, not a domain application API.
The ObjectManager owns its temporary binding; callers must not mutate it
while tracking is active. Reinitializing an ontology during an active
tracking scope and failure recovery across multiple data sources remain to be
verified. ID-only commit batches are sufficient for O's CHANGED-only event
contract; no removal encoding is needed. The new path and its performance
require native verification.

### 8.2. Reads and performance

Changes observes writes; it cannot discover which cached attributes were read. O already has a specialized mechanism in its current Tracker: it temporarily intercepts fields, collection access, serialization, tree rendering, class enumeration and existence checks while a tracked read is active. Ordinary reads outside a scope retain their fast existing path.

Keep the O-specific read interception on the O side, and use the common Core Tracker for the collected identities and Resource lifecycle. Do not reproduce the read interception in generic Core, and do not change the O data classes just to introduce a shared abstraction.

O-specific read interception moves from `root/services/tracker.py` into its own installer in `root/installers/`, invoked by ObjectManager through the agreed DataManager tracking hooks in section 5.2.1. The generic scope/Resource machinery belongs in Core Tracker. The old O Tracker has been removed from the review branch; its remaining consumers and tests still need migration. The source recording callable contract is agreed; None is ignored by Tracker, and the successful-commit connection is implemented through Memory.submit_changes as described in section 8.1.

Preserve existing read transparency and performance. The current O implementation also handles prospective identities and class membership observations; verify those use cases against the agreed new lifetime rule rather than assuming that they are equivalent to ordinary reads of existing objects.

### 8.3. Computed and Transport

The old specialized `o.resources.Computed` is no longer required as a resource type. Filesystem and O both use ordinary Resource. Its old dependency ownership and subscription machinery must not survive as a parallel mechanism.

Transport remains responsible for interprocess propagation. Adapt it to the revised Changes contract while preserving remote invalidation, local-only propagation where necessary, cache correctness and reconnect behavior. The existing Transport subscribes to all local committed changes, not to a finite set of IDs, and forwards them to peers; it must not echo remotely received changes. The revised finite-set Resource contract does not by itself specify that internal transport subscription. Its integration with Changes remains open; do not model a full-source subscription as an empty observed set and thereby release it, or introduce a wildcard ID without agreement. Do not introduce InnerChanges/OuterChanges or another intermediary to divide Changes solely for this purpose.

## 9. Writable, commands, Stream and Log

### 9.1. Writable is removed

The old `a.resources.Writable` owns an in-memory value, provides read/write and notifies after writes. It has no additional capability that requires a separate observable data system.

A temporary file was considered, including a RAM-backed filesystem, but rejected for commands: the normal filesystem watcher delivery introduces latency independent of disk I/O.

Commands should use O. O already provides identity, writes, observation and interprocess synchronization. Web owns the command data and its lifecycle. The exact O representation of commands (for example a value or queue) is a Web design decision, not an additional Core resource type.

`root/resources/writable.py` is removed. Web commands use O in the later consumer migration. Core `a.Process.state` is an ordinary `a.File` backed by a private temporary JSON file. Process owns publication and file lifetime; the common Resource and FileManager observe its path. No dependency on O, replacement writable class or additional manager is introduced.

### 9.2. Stream uses the singleton-set case

Stream cannot simply be replaced by an ordinary whole-file read/write API. Its necessary data behavior is already implemented:

- Temporary-file byte storage with absolute byte positions.
- Independent readers and bounded/circular retention when configured.
- Non-consuming range reads.
- Synchronized access.
- End-of-input state (`closed`); closing does not discard the retained bytes.

The problem with the previous architecture was the specialized read signature under a common Resource read method, together with treating a stream as a singular resource and other observations as sets.

The agreement is that Stream must be a Resource at the MCP boundary: a simple file Resource with `observed_ids` containing exactly its one backing file ID. MCP uses the Resource notification contract for streams. This is the singleton-set case of the ordinary observation architecture, not a singular observation contract. There is no separate stream observation mechanism, no stream-specific DataManager, and no requirement for a second Resource hierarchy.

Conceptually:

~~~python
observed_ids = {stream_file_path}
~~~

Stream preserves its existing specialized data access and storage semantics. It inherits Resource directly; Log inherits Stream. The remaining MCP read integration is deferred to the consumer migration.

`a.Stream` is exported from `lib/stream.py` and inherits Resource. Its byte file in a private temporary directory supplies a canonical physical path. FileManager observes file changes with native watchfiles. macOS FSEvents may omit changes to an open writing descriptor; after a successful nonempty Stream write and release of the storage lock, Stream publishes the modified path through FileManager.publish on macOS only. Log inherits this behavior, so its index is complete before publication. Other platforms retain native observation. Logical close still touches file metadata with `os.utime()` without publishing an additional internal event. The file remains readable until the Stream is released; logical close never deletes it. Observation requires `a.start()` and uses the same single-callback contract as ordinary Resource. Live notifications are asynchronous change hints; native events may coalesce, repeat or arrive late relative to an internal publication. Consumers reread current state and use independent reading coordinates. A hint is not an individual write or an exactly-once event. Empty writes publish nothing themselves. Initial ADDED delivery is synchronous. There is no guaranteed atomic subscribe/read boundary. Native watcher startup remains a common FileManager limitation. No stream-specific observation machinery is added.

### 9.3. Log

Log specializes Stream with timestamp-indexed reads. It currently uses a second temporary file for its index, publishes the index with the bytes under the stream lock, and supports independent readers.

Preserve this specialized read behavior. The index is implementation data belonging to Log; the agreement about a stream's ordinary one-file Resource does not require a separate observable Resource for its index.

Log is exported as `a.Log` from `lib/log.py` and inherits `a.Stream`. Its timestamp index stays private and shares Stream's storage lock.

## 10. Review of the six identified logical holes

| Initial concern | Resolution |
| --- | --- |
| Identity collisions between managers | Agreed invariant: globally unique physical path strings and O integers; no extra identity wrapper. Existing cross-fork O uniqueness requires verification (section 3). |
| Matching an added file not yet present in the observed set | Directory's own ID is present; the file-side manager matches membership and sends ADDED. |
| Directory deletion can omit events for descendants | The file-side manager sends REMOVED for all affected observed IDs; never clear unrelated dependencies in Resource. |
| Resource retained despite having no subscriber | Observation begins only on upstream subscribe and ends on explicit unsubscribe or an empty observed set. |
| Track writes loses information about deleted data | Tracker records affected IDs rather than operation history. O deletion is CHANGED and retains observation; a filesystem REMOVED event releases its identity. |
| Computed dependencies can change | Both tracking contexts take an existing Resource; replace its dependency set while preserving identity and subscriber. |

These are the previously recorded resolutions; their original approval history has not been fully verified against the complete conversation transcript. They do not establish that every implementation detail is solved or that the current code already implements the contract. In particular the first resolution is conditional on the global identity invariant, not proof that existing O forks satisfy it.

## 11. Implementation scope

### Implementation stages and PR organization

The proposed implementation sequence is:

1. **Core:** Implement the common base `DataManager` first, then `Resource`, then the common `Tracker`; define the public contracts and their native tests. The owner explicitly selected [A PR #41](https://github.com/WordWield/almasi.a/pull/41) for this first stage.
2. **File-side integration:** replace Filesystem with the source-specific DataManager subclass, adapt File/Directory/FilesystemItem and reload consumers.
3. **O-side integration:** integrate the O DataManager subclass, retain O-specific read interception, adapt Transport and remove Computed.
4. **Stream/Log/Writable:** adapt stream observation and preserve data behavior; remove Writable.
5. **Verification:** native tests at each stage, mixed-source integration and existing performance comparisons.
6. **Documentation and coordinated completion:** rename this document to `docs/architecture.resources.md` upon implementation, reconcile superseded contracts, and complete review before merging.
7. **Consumers:** subsequently migrate MCP and Web.

The owner explicitly selected PR #41 for stage 1 and the base DataManager as its starting point; the subsequent sequence is the working plan presented to the owner. No implementation or merge is authorized by this documentation update alone.

Stage 1 includes the following classes in implementation order, with agreed and proposed public surfaces. This table is not authorization to finalize unresolved signatures or lifecycle mechanisms.

| Class | File | Public surface |
| --- | --- | --- |
| `a.DataManager` | `lib/data_manager.py` | `subscribe(resource)`, `unsubscribe(resource)`, `receive_updates(changes)`; private shared active list and string event constants. Source hooks: `_subscribe(ids)`, `_unsubscribe(ids)`, `_match(ids, changes)`. |
| `a.Resource` | `lib/resource.py` | `subscribe(callback)`, `unsubscribe()`, `receive_updates(changes)`; `observed_ids`. |
| `a.services.Tracker` | `root/services/tracker.py` | `track_reads(resource=None)`, `track_writes(resource=None)`. |

`a.py` exports the new Core classes as appropriate. The common event representation, callback delivery, shared active Resource list and source lifecycle broadcasts are agreed. Tracking producer signatures and scope integration, the location/read contract of cached computed values and exact synchronization remain implementation questions. Do not solve these gaps by inventing a parallel framework. Source-specific integration is subsequent to the common contract; stage 1 does not add a second permanent observation architecture.

### 11.1. First Core review candidate

The first code review introduces DataManager, Resource and Tracker before
migrating any existing source or consumer. It deliberately does not add tests
yet, per the owner. The code uses the current Core `Singleton` base, not a
new service abstraction.

The following implementation choices are subject to the owner's review:

- The base DataManager alone manages `_resources` through `subscribe(resource)`,
  `unsubscribe(resource)`. Resource
  owns its ID set and callback; it does not access the common list. Sources
  must implement `_subscribe(ids)`, `_unsubscribe(ids)` and `_match(ids, changes)`
  without knowing about Resource. The base raises `NotImplementedError` for
  each required source hook. The base excludes IDs still observed by other Resources before invoking unsubscription hooks.
  Only loaded direct subclasses participate in broadcasts; the inherited
  `receive_updates(changes)` remains the single common notification operation.
- `Resource(observed_ids=None)` starts inactive. Its dependency replacement
  contract remains open. Subscribing requires a callable receiving one
  changes dictionary; attempting to subscribe twice raises RuntimeError.
  Subscription does not silently skip an empty initial ID set. Resource detects
  empty IDs in `receive_updates()` and calls `unsubscribe()` itself.
  Initial ADDED generation belongs to FileManager. The current DataManager
  delivers the initial mapping returned by FileManager only to the newly subscribed Resource. Core source activation is implemented; native verification remains pending.
- Tracker's recording integration and concurrent dependency replacement verification
  are pending owner approval. Its two agreed entry points are explicit
  NotImplementedError stubs until these contracts are resolved. The policy
  for already committed writes on failure also remains open.
- Source integration, synchronization between concurrent publishers and
  observation changes, source/callback failure handling, computed value
  ownership and compatibility with old consumers are not complete. This is a
  review candidate, not a working migration or a merge-ready revision.

**PR disposition:** A [#34](https://github.com/WordWield/almasi.a/pull/34) and [#35](https://github.com/WordWield/almasi.a/pull/35) were closed without merge as superseded: the current native initial/live notification paths already share the Filesystem observation loop and Resource notification operation; a separate Directory executor is not required. O [#18](https://github.com/WordWield/almasi.o/pull/18) is excluded from this work and must be left untouched. O [#24](https://github.com/WordWield/almasi.o/pull/24) (Strict) and [#25](https://github.com/WordWield/almasi.o/pull/25) (Sync to Changes) were still open when the plan was discussed; account for their final revisions when selecting implementation baselines. Their merge is not part of this documentation update.

These are the two repositories whose core observation implementation must change. The following is the current expected source-file scope, revised throughout the discussion. It is not a permission to add mechanisms or a claim that every remaining consumer has already been inspected.

### almasi.a

| File | Intended change |
| --- | --- |
| `lib/data_manager.py` | New common base class. |
| `root/services/tracker.py` | New common tracking service. |
| `lib/resource.py` | Ordinary observed-ID Resource and new subscription/lifetime contract. |
| `lib/filesystem_resource.py` -> `lib/filesystem_item.py` | Rename the shared carrier; remove Resource inheritance and the old subscription mechanism. |
| `lib/file.py` | Use FilesystemItem; explicit observation and tracking. |
| `lib/directory.py` | Use FilesystemItem; own collection listing, explicit observation and tracking. |
| `root/services/filesystem.py` → file-side manager module (final name pending) | Remove the existing Filesystem service and replace it with a DataManager subclass directly consuming watchfiles. Do not retain a separate Filesystem layer. |
| `lib/reloadable.py` | Migrate existing file subscription consumer. |
| `root/resources/writable.py` | Delete. |
| `root/resources/stream.py` | Adapt to ordinary one-file observation while retaining stream data behavior. |
| `root/resources/log.py` | Review/adapt if required by Stream changes; preserve the existing Log contract. |
| `a.py` | Update exported classes. |

Do not create `lib/data_item.py`. FilesystemItem preserves existing concrete commonality instead.

### almasi.o

Use the Changes rename from O PR #25 as the architectural baseline.

| File | Intended change |
| --- | --- |
| `root/services/changes.py` (final module name pending) | Integrate the O-side DataManager subclass with existing committed change publication and local write tracking. The proposed ObjectManager name is not approved. |
| `root/services/tracker.py` | Move O-specific read interception into ObjectManager; remove O Tracker after migration to Core Tracker. |
| `root/services/transport.py` | Adapt existing change propagation to the new contract. |
| `root/resources/computed.py` | Delete the specialized resource type; use ordinary Resource. |

Explicit exclusions agreed in the discussion:

- `root/services/memory.py`: existing successful commit publication already supplies Changes.
- `root/t.py`, `root/t_meta.py`, `root/list.py`, `root/dict.py`, `root/serializer.py`, `root/tree.py`, `root/services/entity.py`: no new DataItem inheritance or tracking modifications; preserve the existing O read-interception mechanism.

### Tests, documentation and later consumers

Migrate the existing native tests in both repositories. The following existing paths are the review/verification scope, not a requirement to rewrite tests whose contracts remain unchanged.

**A tests:**
- `root/tests/test_resource_subscriptions.py`
- `root/tests/test_filesystem.py`
- `root/tests/test_directory.py`
- `root/tests/test_reloadable.py`
- `root/tests/test_stream_resource.py`
- `root/tests/test_log_resource.py`
- `root/tests/_benchmark_stream.py`

**O tests:**
- `root/tests/test_tracker.py`
- `root/tests/test_tracker_public_api.py`
- `root/tests/test_tracker_transparency.py`
- `root/tests/test_tracker_writes.py`
- `root/tests/test_computed_resource.py`
- `root/tests/test_write_tracking.py`
- `root/tests/test_sync.py` (Changes tests on the current rename branch)
- `root/tests/test_transport.py`
- `root/tests/test_fork.py` (verify the identity and scope boundary)

**O performance and documentation:** review `root/tests/_test_performance_tracker.py`, `root/tests/_test_performance_write_tracking.py`, `root/tests/_test_performance_sync.py`, `root/tests/_test_performance_sync_overhead.py`, `root/tests/_test_performance.py`, `docs/performance.txt`, `docs/architecture.tracker.md`, `docs/architecture.computed_resource.md`, `docs/architecture.sync.md`, `docs/architecture.transport.md` and `docs/architecture.public_api.md`. Reconcile obsolete descriptions rather than retaining parallel contracts. Follow repository benchmark requirements; preserve and measure ordinary O access as well as tracked reads/writes and change delivery. Verify any additional consumers before changing them.

**Contract verification:** include mixed file/O sets, new directory members, file-only subscriptions, empty directories, deletion of one directory in a mixed set, release after the last removal, explicit unsubscribe, initial file-only ADDED notifications delivered only to the new Resource, no automatic revival of an individually removed ID, replacement through an existing Resource, and inactive Resources not starting observation. Preserve context isolation, successful-commit-only write tracking, cache correctness, reload behavior, shared watcher lifecycle, independent stream readers, retention and close notifications. These checks exercise the agreed behavior; they do not authorize new mechanisms.

MCP and Web must subsequently migrate from the previous Resource/read/subscription APIs, including the computed read boundary, file/directory resources, Stream/Log and command storage. They are not additional Core data managers. This document does not decide their precise migration implementation.

## 12. Open details (not decisions)

The following are unresolved details, including compatibility questions identified when reviewing the current implementation. They are not additional architectural decisions:

- Global ID uniqueness across independent O forks: explicitly deferred until after implementation (section 3); do not invent a solution during the current refactoring.
- Final symmetric, distinct source-manager names that avoid A/O inherited namespace shadowing; FileManager/ObjectManager are proposals only.
- Exact synchronization of membership changes, replacement and delivery, apart from the intentionally deferred read-to-observation gap. Initial file membership notifications belong to FileManager; targeted delivery and Core source activation are implemented; ordering relative to concurrent native events still requires verification.
- Directory listing depth and effective namespace/physical identity behavior under inheritance, override changes, nested directories and symlinks; complete membership for newly added subtrees without moving listing ownership into the file-side manager.
- File/directory tracking interception points, including cached reads, directory listing reads and failed/partial writes; handling already committed writes when a tracking block subsequently fails.
- O-specific read interception integration with Core, prospective-ID observations, full-source local commit propagation to Transport, and full invalidation on Transport reconnect. O requires only CHANGED notifications, including deletion. The approved recording callables accept both single IDs and collections and ignore None.
- Storage/access and invalidation of a cached computed result after removal of Computed, and the Resource/MCP read contract.
- Stream's observable backing path, closure notification, publication ordering for Log, ownership of temporary files, and exact stream/MCP read integration.

No proposed solution to these items is implied by recording them. The architecture's test is whether every existing necessary capability survives without redundant state, responsibility or mechanisms.

## 13. Architectural conclusion

Resource owns observation. Tracker discovers dependencies. DataManager unifies the observation machinery of the file-side and O-side source managers. The old Filesystem service is replaced, not retained as another layer. Source managers retain only their necessary source-specific differences. File and Directory retain their necessary carrier commonality in FilesystemItem.

There is no universal DataItem, no FilesystemResource, no specialized Computed or Writable Resource, no independent stream observation machinery, no duplicate observed-ID set, and no separate collection field in Resource.

The objective is one observation architecture for files, directories, O and streams, without making the data themselves artificially alike.

### ChangeQueue completion (review experiment)

`ChangeQueue.flush()` takes no arguments and returns None after callbacks for all submissions preceding its internal FIFO barrier have returned. It interrupts the current accumulation wait. It must not be called by its own delivery worker (RuntimeError). Existing callback failure logging is unchanged; flush does not guarantee that receivers succeeded. `submit()` is unchanged.

