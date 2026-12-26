# Future: Streaming as the common alphabet of Almasi data transfer

**Date:** 2026-12-24  
**Status:** Architectural exploration and owner-directed design intent. Not an implemented contract, approved implementation roadmap, or permission to change public APIs.  
**Natural owner:** `WordWield/almasi.a`, proposed location `docs/future.streaming.md`.  
**Scope:** Core, O, App, HTTP, MCP, future WebSocket transport, and their consumers, particularly Face.  
**Audience:** An engineering agent with no access to the original conversation.

**Current design revision (2026-12-25, Voice Decisions):** See Decisions 9–26 in section 16. Earlier descriptions of Stream inheriting Lifecycle and owning a lifetime Future are superseded. Consumer ownership, weak-reference observation retirement and normal producer completion via `stream.end()` are accepted design decisions; remaining terminal and synchronization details are open.

## 1. The dream, not another layer

Almasi seeks an executable alphabet small enough that whole applications emerge from its composition, rather than from manually connecting independent subsystems. O already gives us a single language for state. We want an equally natural language for data in motion.

The immediate need arose in `almasi.face`: audio must enter a server, be processed continuously, and leave as a stream of animation vectors, with low latency and without coupling inference to the network. This should not require inventing a new framework for every continuously communicating service.

The initial name was Pipe or Pump. The owner recognized that this is what Stream should mean. The existing `a.Stream` is unnecessarily identified with a file. A file is one possible source or destination of a stream, not the defining property of streaming.

The central idea is a typed, unidirectional `Stream[T]` with a write side (`__call__` was proposed by the owner) and an asynchronous read side (`__aiter__`). Its lifetime is expressed by the existing `a.Lifecycle`, not an additional subscription lifecycle protocol. A service can take a stream and return another stream. An endpoint connects a network exchange to those streams without embedding transport semantics in the service.

**Necessary symmetry:** unify the movement of data, not the things that produce, store, observe, transform, or address data. Preserve essential differences. A file, a view, an observation, and a socket are not the same entity simply because each can produce data over time.

**Success is subtraction.** A common Stream must make existing delivery machinery unnecessary, not merely hide it behind a new class. A negative total production-code delta is the preferred target; measure it across affected libraries. Do not manufacture a negative delta by dropping required capabilities, shifting complexity into consumers, or counting tests/documentation as production savings. If the benefits do not justify the actual implementation cost, reconsider the abstraction.

### Decision provenance

| Status | Content |
| --- | --- |
| Owner-directed concept | Rename the Pipe idea to Stream; a typed unidirectional channel; bytes as the contemplated default; accept arbitrary native/O values; separate input and output streams for a duplex exchange; Stream inherits Lifecycle. |
| Owner-directed service model | A socket controller method takes one input Stream and returns one output Stream; it declares the endpoint and connects a service rather than processing protocol frames or invoking the controller for each chunk. |
| Discussed direction | File can produce a Stream (the owner suggested `to_stream()`); Resource can provide a Stream (`get_stream()` / `to_stream()` discussed); View can expose a stream of change dictionaries; O already uses Core Resource; preserve MCP URI identity and existing protocol behavior. |
| Candidate realizations, not approvals | Exact generic syntax, `__call__` signature, `get_stream()` semantics, storage implementation, backpressure, fan-out, dynamic lifetime tracking, migration names for the existing file-backed Stream, elimination of counters, and socket controller API. |
| Binding existing contracts | Current Core/O/App/HTTP/MCP decisions remain in force until explicitly revised. A discussion idea does not authorize breaking a public API. |

The owner's design intent is authoritative; particular implementation suggestions in this document are deliberately challengeable. Read current Culture and repository decisions before proceeding. Resolve necessary choices in Decisions mode. Do not implement speculative mechanisms.

## 2. Current architecture and why it matters

The following baseline was inspected in the original discussion and refreshed selectively for this document. It is not an exhaustive audit of all consumers.

```text
Reflection
└── Module
    ├── Lifecycle
    ├── Resource
    ├── View
    └── FilesystemItem
        ├── Directory
        └── File
            └── Stream
                └── Log
```

`a.Stream` currently means a named append-only byte file. `a.Log` adds timestamped text records. `a.Resource` owns a set of observed identities and exactly one callback, not the value. `a.View` owns a live read-only projection of a directory namespace, using a Resource internally. O uses the same Core Resource and Tracker as files. HTTP and MCP own their protocol-specific address spaces and the relationships between those addresses and local observations.

The deliberate separation of files from Resource is documented in the [2026-11-29 commit a880ab7](https://github.com/WordWield/almasi.a/commit/a880ab7ebfb69c77b07ddd0b4d6ac140899e3afb) and its [historical design](https://github.com/WordWield/almasi.a/blob/a880ab7ebfb69c77b07ddd0b4d6ac140899e3afb/docs/future.resources.md). One observation may span arbitrary file paths and O identities. Therefore a file is not a Resource, and reversing that separation would lose necessary generality. In the present Core, Resource is semantically closer to **Observation** than to a data container. Renaming it is an open question, not a decision.

| Concept | Natural responsibility | Not its responsibility |
| --- | --- | --- |
| O | Object state, identity, transactions, types | Wire framing or stream buffering |
| File / Directory | Physical access, format/namespace identity | Generic observation or network delivery |
| Resource | Observed identities, membership and observation registration | Stored values, protocol addresses, universal buffering |
| DataManager | Match source changes, share physical observation and own active Resource registrations | Per-client delivery or protocol routing |
| Tracker | Discover scoped read/write dependencies | Stream ownership, data caching |
| View | Maintain and publish selected logical projection | Physical observation or general delivery |
| Lifecycle / Future | Readiness, owned execution, termination and cleanup | Meaning of transferred data |
| Stream | Unidirectional temporal transfer of values | Source semantics, persistence, routing, URI identity |
| Protocol / Interface | Addressing, admission, serialization and wire lifetime | Domain computation or generic observation |

In the contemplated architecture Stream belongs in Core as a specialization of Lifecycle, not File. No new universal DataItem, event bus, Subscription object or global stream registry is implied.

## 3. Minimal Stream model

```text
                     Stream[T]
producer -- T --> __call__ | __aiter__ -- T --> consumer
```

Conceptual notation only (not executable/current API):

```python
class Stream[T](Lifecycle):
	def __call__(self, item: T): ...
	def __aiter__(self) -> AsyncIterator[T]: ...
```

The spelling above describes the shape, not the implementation syntax. Supported Core Python versions include 3.11, so do not use Python 3.12-only generic/default type parameter syntax in production without revising that requirement. Investigate whether an ordinary generic, a runtime `type=` argument, a default of bytes, or a simpler existing type facility best satisfies the actual needs. Python annotations alone do not provide runtime casting. Do not automatically cast arbitrary O values, allocate persistent O objects, serialize data, or copy mutable objects merely because they enter a Stream.

`T` describes a logical element, not a TCP segment or universal chunk size. For bytes, one producer call may submit a PCM block or file chunk; for structured data, an element can be a dictionary, vector, string, or O object. `yield` delivers one element to the iterator. Preserve element ordering and boundaries where the application contract requires them. A byte-oriented wire may fragment or coalesce them; reconstruction belongs to the appropriate codec/protocol. Do not assume that a write, a yield, a WebSocket frame, an HTTP chunk, and a TCP segment correspond one-to-one.

A Stream is one-way even when its object has both write and read methods. The writer gives a value to the channel; the reader receives it. Two opposite directions require two streams. A socket is a physical bidirectional connection, not a bidirectional Stream.

### Semantic decisions before production (section 16 governs accepted choices)

- **Admission (accepted):** `__call__` is synchronous and nonblocking with respect to consumer progress. O commits, file watcher delivery, Tracker and View retain their synchronous paths. No implicit per-element tasks or waiting for capacity. See Decisions 3 and 4.
- **Buffering (accepted):** Initially use one unbounded `collections.deque` where an in-memory channel needs buffering. No capacity setting, capacity refusal, implicit eviction or backpressure API. Reuse source-owned storage directly where appropriate; do not introduce redundant queues. No ChangeQueue or dedicated worker per Stream. A minimal candidate is deque + lock + existing `a.Future` wakeup; prove atomic enqueue/wait/termination and cross-thread correctness. Memory can grow with consumer lag. TODO: Revisit unbounded buffering only if actual usage demonstrates a need for backpressure. Do not put a fixed audio chunk size or a batching delay in generic Stream.
- **Reader cardinality:** a simple live Stream can be one logical consumer; Resource may create distinct streams for distinct consumers. Multiple readers of existing file-backed streams independently replay the file from their own offsets. Do not accidentally convert that into a competing-consumer queue. No generic broadcast or durable replay mechanism until justified.
- **Ownership of values:** choose transfer/immutability/copy rules explicitly where data is mutable or shared across threads. A slow consumer must not observe a dict mutated for another consumer, or read an O object under another thread's active transaction.
- **Terminal behavior:** distinguish successful producer completion (drain accepted data, then iteration ends), cancellation (withdrawal and cleanup), and failure (error propagation and cleanup). Existing tailing-file EOF means wait, not end. Decide how normal producer completion is represented with existing Lifecycle/Future mechanisms before adding `close`, sentinel APIs or terminal flags. Cancellation and finish must wake blocked readers and writers; no hanging iterators or unbounded retained buffers.
- **Start and stop:** determine when a newly created stream becomes active, who starts it, how a reader can safely abandon it, and what restarting means. Creation, start, attachment, and readiness must not create a lost-first-element window. Leaving `async for` is not a general guarantee of immediate closure in Python. Use the existing explicit owner cleanup path, and retain iterator `aclose()` where relevant.

These are real contract choices. Do not implement a universal configurable stream framework to answer every possible future use case. Start with the required capabilities and prove which common mechanisms actually disappear.

## 4. Lifecycle is the existing language of lifetime

The owner explicitly chose inheritance: `Stream` is a `Lifecycle`.

Current `a.Lifecycle` supplies `await start() -> Future` after readiness and `await stop() -> Future | None` after actual release. The same Future represents complete owned execution and cleanup. An observer can wait without owning cancellation. `a.Future` is not `asyncio.Future`: the inspected class has **no public `add_done_callback`**. Earlier conversational suggestions using that method or equating `a.await_all` with `asyncio.gather` must not be copied into production. Inspect the actual `a.Thread`, `a.Future`, `a.await_first`, `a.await_all` and cancellation contracts.

The existing declared child composition is not a drop-in subscription collection. `Lifecycle.__children__` represents a named, exclusively owned composition; unexpected child termination, even normal completion, fails the parent. Empty composition remains alive. Ordinary departure of a stream subscriber is expected; Resource must not fail because a client closed its stream. Reuse lifetime observation where appropriate, not unrelated composition semantics.

### Dynamic subscriber lifetime: candidate realization

Resource may maintain the sole collection of active streams and their returned Lifetime Futures. On transition from zero active consumers to one, register physical observation; on transition from one to zero, release it. There is no separate integer count if the active collection already expresses cardinality. No subscription IDs are needed; a local Stream is an ordinary object with its own lifetime.

The owner proposed waiting for all stream lifetimes. That intuition is correct for the release condition, but one `await_all` on an initial snapshot cannot detect dynamically admitted streams. Explore these implementations in order of least additional machinery:

1. Reuse an existing owning scope that already starts and stops each stream and can retire its membership deterministically in its cleanup path. No watcher task is needed when an existing scope can do the work.
2. If independent stream termination must be observed, use existing Core Future waiting, possibly a Resource-owned loop over current lifetimes and a membership-change Future. Re-examine the existing Lifecycle observation pattern; it uses `await_first` with a change Future and child futures. Do not copy failure-on-child-exit semantics or add a general registry. Compare one owner loop versus one observer task per stream by actual complexity and cost.
3. Only if neither can satisfy necessary ownership and cleanup, consider a narrowly justified Core change through explicit approval. Do not add an `add_done_callback` method by habit.

All membership and first/last registration transitions must be serialized at their natural owner across incoming notifications, new streams, and retirement. Avoid awaiting an operation while holding a lock that its cleanup needs. Cancellation must not retire a newly created stream for the same source by stale identity. Closing a consumer must not stop shared producers or other consumers. Stop must mean resources actually released, not merely cancellation requested.

## 5. Resource: observation is not delivery

Current Resource stores `observed_ids`, `is_paused` and one callback. Its `receive_updates(changes)` updates membership, then delivers a dictionary of IDs to `added`, `removed`, or `changed`. If observed membership becomes empty, it unsubscribes before invoking the final callback. DataManager owns one active Resource list and shares physical watchers; physical observation of an ID ends only when no active Resource needs it.

Candidate public shape:

```text
resource.get_stream() -> Stream[dict[str | int, str]]
```

The name and exact start/return contract need approval. Each consumer may receive its own stream, while one Resource owns the observed set. Resource changes flow into its active stream(s); Stream itself knows nothing about file paths, O, Tracker, or observation. Keep DataManager the owner of physical observation; do not create a second physical watcher registry.

Preserve the following distinctions:

- Resource identity is its object instance. Its observed identities are canonical physical paths or O integer IDs. Neither is the identity of a stream or of an external subscription address.
- Multiple independent Resources may observe the same underlying ID. Multiple consumers of one Resource share its dependency set, so the right to change dependencies belongs to its owner, not arbitrary consumers.
- Initial filesystem ADDED mappings are synchronous in the current registration; O has no initial mapping. A stream implementation must preserve their meaning, deliver an appropriate initial state to a new consumer if required by its contract, and avoid losing initial events while establishing delivery. Do not promise replay of arbitrary past changes. A late consumer's initial view is a domain question, not universal Stream history.
- Empty dependency sets can currently unsubscribe physical observation. The final REMOVED notification must still be delivered to interested consumers before their termination or continued inactive state, as explicitly decided. Do not equate empty dependencies with the last consumer leaving: a subscribed computed resource may acquire dependencies on a later read. This is an existing edge case, not a migration license to change behavior silently.
- Preserve `is_paused` semantics, initial notification ordering, source matching, error isolation, nonblocking delivery, and independent subscriber lifetimes. Resource currently catches ordinary callback exceptions; define equivalent error scope without hiding failed stream owners.

### Tracker: the key integration constraint

`root/services/tracker.py` currently saves `resource.callback`, unsubscribes, replaces the ID set, and resubscribes that callback if the new set is nonempty. It also temporarily replaces `observed_ids` during scoped collection, pauses delivery, and restores state on failure.

This is a physical dependency-registration transition, not a consumer departure. A direct replacement of `unsubscribe()` with `stream.stop()` would terminate existing clients on every dependency change. The candidate architecture must retain the same Stream identity and lifetime while the Resource changes the physical observation underneath it. Explore moving registration replacement into Resource's natural ownership, reusing existing DataManager transitions, not exposing raw callback/stream internals to Tracker. Do not introduce a duplicate dependency set or second registry merely to support this transition. Preserve nested scopes, task/thread isolation, rollback of failed dependency discovery, unchanged-set behavior, and existing tracking boundaries. Trackers and O transactions remain synchronous where required.

Existing known limitations include watcher startup/read-to-observation gaps, concurrent last-unsubscribe versus new subscription, paused-update discard, watcher failure recovery and O cross-fork ID collision. Streaming does not automatically solve them. Keep them explicit; do not silently revise deferred decisions or claim new guarantees. Avoid introducing new races; seek approval if an existing limitation prevents the target design from being safe.

## 6. File, existing Stream, and Log

Today `a.Stream(File)` owns append-only bytes, independent range reads, lazy read/write handles, flush-on-write, a 64 KiB maximum yield, per-iterator file observation and a one-second fallback recheck at EOF. On macOS a shared ChangeQueue batches metadata updates for open-file writes. `.stream` and `.log` plugins expose live carriers, not just loaded values. `a.Log(Stream)` adds reversible timestamp/tab/JSON-text/newline encoding, optional filtering before timestamping, and inclusive timestamp range reads. Log's inherited async iterator currently yields **raw bytes**, not decoded records.

These are storage responsibilities. The proposed generic `a.Stream` must not inherit File. File or an append-oriented file carrier can instead produce a stream of its contents. The owner suggested `file.to_stream()`. Candidate direction only:

```text
File or append-only file carrier --> Stream[bytes]
Resource for that file           --> Stream[dict] (invalidation, not contents)
Log                              --> raw byte stream; typed record stream only if required
```

Two fundamentally different file operations must be distinguished: a finite read of current contents (EOF completes), and a live tail (EOF waits for append). A stream into which a consumer writes to persist data is another direction; do not imply that calling a read stream rewrites its file, or that File.write's replacement semantics become append. Decide the minimal API from actual usages, not a generic mode matrix. Avoid routing file I/O through an unnecessary intermediate in-memory queue if the file already is the storage/buffer. Preserve native asynchronous iterable compatibility and independence of reader offsets.

Migration needs a decision on where the old append-only file behavior lives. Options to compare are moving it to a natural existing file/format owner versus retaining a specifically named file-backed specialization where genuinely necessary. Do not choose a new class, name, plugin replacement, or compatibility alias without approval. Preserve `.stream` and `.log` loading behavior, `touch` without truncation, range/record reads, observed physical file IDs, invalidate/close behavior, external modification semantics, Process.stdout/stderr Logs and Process state File, macOS visibility, and hot-reload integration. Existing `Log.filter` is a value transformation; it is not a subscription callback and need not be replaced.

Preserve on-disk format and log histories. Any proposal for `Stream[tuple[float, str]]` must parse complete records and handle partial lines, and must not silently break raw-byte consumers. No double storage or mandatory serialization of in-process values. File's own lifetime is independent of a particular reader's lifetime.

## 7. View: state plus a stream of its changes

`a.View(Module)` in `lib/view.py` is a live read-only mapping of the effective filesystem namespace, not a separate resource system. It owns selected values and revisions, source filtering, publication of complete mapping versions, and removal of obsolete entries. It builds a Resource over directory roots and candidate paths. Resource callbacks use `weakref`/`partial` and a finalizer to avoid retaining a dead View; `_update()` publishes then calls `_on_change(self, changes)`.

There are two distinct delivery boundaries:

```text
physical files -> Resource -> physical change dictionary -> View
View -> logical change dictionary -> consumer
```

Resource changes use physical identities; View changes use relative logical names. Preserve that distinction. A View can naturally offer a stream of its own change dictionaries, while `view[key]`, `get`, `keys`, `values`, `items`, iteration and membership remain state access. A dictionary describing a change is already an event in the semantic sense. No `Event` class or event bus is required. Do not deliver the physical Resource as the public View change stream: it would expose incorrect semantics, including override visibility and failed loads.

The current constructor populates the view synchronously before returning; initial user `on_change` is not called during construction. Catalog consumers in App depend on complete published versions and may use synchronous creation/reload. Moving internal observation to an asynchronous reader cannot make initialization eventually consistent by accident. A stream may carry only notifications while the source publishes synchronously, or an explicitly started View may have a readiness boundary; compare against current consumers before changing the contract. A long-running task strongly retaining View would defeat its current weak lifetime guarantee. Preserve teardown when View is no longer needed, and keep catalog updates ordered, atomic at publication, and fail-safe. If the simplest internal observer remains a callback, retaining it is preferable to introducing unnecessary tasks purely for stylistic consistency.

## 8. O: exploit the unification already achieved

O has no distinct implemented `o.Resource` subclass; it inherits Core's Resource contract. The old Sync/Changes service, O Tracker and Computed resource were removed. The current committed-change path is:

```text
MemoryBatch (successful outer commit)
    -> ObjectChangeQueue
    -> Transport (local forwarding) OR Cache (remote invalidation)
    -> ObjectManager / inherited DataManager
    -> Core Resource
    -> subscriber
```

Only the final delivery boundary needs the new stream concept initially. A Resource observing O can yield `dict[int, str]` changes; a mixed observation can yield `dict[str | int, str]`. O currently supplies ID-based CHANGED invalidations, not full object snapshots or one event per mutation. There is no initial O mapping. Preserve coalescing, committed-write semantics, no notification for rolled-back changes, remote cache invalidation before observation, local/remote origin distinction, no echo, synchronous transaction scopes, and independent fork behavior. The inherited 100 ms accumulation window belongs to ObjectChangeQueue semantics, not all Streams.

`a.ChangeQueue` is a separate existing batching mechanism with an ordered flush barrier, group-specific merging and conflicts, synchronous worker, and drain/stop. There may be symmetry at its underlying delivery layer. Investigate only after proving the common Stream contract and measuring actual savings. Do not remove ChangeQueue or replace its flush/order guarantees with a naive async queue. Nor should O's IPC Transport be reworked merely because it transfers data; preserve the committed invalidation protocol and existing topology unless a demonstrated necessity requires change.

## 9. MCP: address identity survives unchanged

MCP Resource and Core Resource are different concepts. An MCP resource is a readable operation addressed by a URI such as `mcp://counter/count`. The exact URI string (including argument spelling) belongs to MCP Protocol/Address; an ordinary `a.Resource` holds observed IDs and **does not contain a URI**. The MCP decorator still declares an async operation returning a concrete O result, not a stream or an observation carrier.

Verified current implementation in `almasi.mcp/root/protocol.py` and `root/mcp_sdk.py`:

- Protocol `_resources[uri] = (resource, count)` shares one native observation per exact subscribed URI. On first interest it invokes the controller to discover dependencies, then subscribes a callback. Subsequent reads use that same Resource to refresh dependencies. Last interest release unsubscribes and deletes the entry.
- SDK `_serve_subscriptions` extracts unique URI strings from a `subscriptions/listen` request, acquires interests, runs its existing ListenHandler, and releases those interests in a shielded `finally`. This occurs on **each** listen termination, not only the final listener. Protocol knows whether it is the final interest.
- SDK `publish_resource_change(uri)` publishes `ResourceUpdated(uri)` on its existing InMemorySubscriptionBus; the SDK owns URI filtering and fan-out to wire listeners. Its clients read current content after acknowledgment and each invalidation. Changes are not wire data chunks.

Candidate with Stream:

```text
MCP Protocol (exact URI -> Resource + delivery/lifetime + interests)
                              |
                         get_stream()
                              |
                         Stream[dict]
                              |
                consume -> SDK.publish_resource_change(uri)
                              |
                         existing SDK fan-out
```

One common delivery stream per active exact URI suffices with the existing SDK. Do not create N redundant streams that each publish the same URI to the SDK broadcast bus. On final interest release, Protocol (the direct stream consumer/owner) stops its stream and awaits actual cleanup. Resource releases physical observation when its own final stream has retired. The protocol must retain the Resource itself for dependency refresh, not replace its address map with a map of stream IDs. The stream needs no URI field and no independent identifier. Ordinary reads without subscription remain ordinary reads.

A natural candidate replaces per-notification `Thread.run` and the `_notifications` Future set with a single owned publication execution per active URI, consuming its Stream sequentially. Assess actual delta and whether sequential publication changes existing error/drain semantics. Preserve nonblocking source worker, URI identity guard, no publication from retired observation to a newly subscribed generation, acquire rollback on invalid URI, shutdown order and hot reload invalidation. Stop/cancel the consumer and close the stream without deadlocking the protocol lock. Stop may race with an in-flight SDK publish; retire or drain that actual execution before releasing SDK. Do not claim that stream lifetime alone covers a separate consumer execution unless ownership is proven.

**Counter caveat:** a Stream per URI is shared by all SDK listeners, so the Stream's existence alone does not identify the last wire listener. The existing `count` cannot be removed just because Resource now has streams. Seek elimination only if the SDK exposes an authoritative listener membership/lifetime contract usable without duplicating its state or accessing private internals. Alternatively compare per-listen ownership only if it avoids duplicate broadcasts and preserves shared dependency tracking. Retain the existing count if it is necessary. No SDK reimplementation or parallel subscription bus.

Preserve exact URI semantics (including query argument encoding, separate spellings and independent Protocol instances), Expanded/Simple projections, concrete O schemas, read tracking, error contracts, invalidations after controller reload, and current lack of remote MCP resource subscriptions. Do not turn `resources/read` into arbitrary streaming or expose nonstandard chunks to MCP agents. Update agent-facing documentation only if its actual public API changes, including sufficient usage expertise.

## 10. HTTP and browser: preserve the existing multiplexing

HTTP already has two different meanings of streaming:

1. Ordinary `StreamResponse(AsyncIterable)` delivers bytes/strings to one HTTP response without accumulating the body. Response owns delivery/disconnect executions and closes its iterator on cancellation or termination. The source owner is independent of the response.
2. Observed URL resources share the document's single `GET /connection` SSE channel. A URL is the observation identity; a Connection is the direct communication consumer. An observed StreamResponse GET starts one iterator per observed URL, shared by interested connections, acknowledges with 204, then sends `{url, data}` events. Ordinary observed reads send invalidations and the browser rereads. The first interest starts observation; final release stops the iterator/observation. Explicit HEAD may have separate dependencies from GET; implicit HEAD shares GET. Proxy bridges have the same immediate-interest rule and shared upstream connection.

A generic Stream should fit the existing native async-iterable contract; adapt at the owner of each exchange, not by adding a second SSE endpoint or a per-resource connection. An observed URL's Resource may emit `Stream[dict]`, while its actual response body may be another Stream of values. These are different semantic channels. Keep URL address mapping, existing JSON/byte conversion, catalog `/api` observation, client reconnection, in-flight invalidation behavior, proxy routing and cancellation. Do not move address/cookie/header logic into Core; observed URL meaning must remain subscriber-independent as currently agreed. Preserve GET/HEAD behavior and ordinary HTTP delivery.

Investigate removal of duplicate queue/consumer/future bookkeeping in Protocol and existing response machinery, but retain required wire multiplexing, current upstream exchanges and ownership. A single browser SSE connection does not mean every server computation has to share one internal Stream.

The current HTTP Request body is `o.Bytes` and ordinary invocation reads it as a complete body. HTTP proxies can relay native async iterable bodies. Browser Fetch upload streaming must not be assumed to provide full-duplex response visibility. Do not change HTTP semantics to solve the independent duplex requirement. Streaming request bodies are a separate capability to justify if needed.

## 11. Socket: the original real use case

The owner rejected treating socket controllers as HTTP controllers with a decorator merely because WebSocket handshakes use HTTP. Their communication semantics differ. Symmetry belongs at the existing App/Transport/Protocol/Interface infrastructure, not at the HTTP operation layer.

Candidate convention: `root/controllers/socket` alongside `http`, `mcp` and `bus`. The exact library, class, decorator, method signature, endpoint naming and type-validation rules need owner approval. A WebSocket implementation may share the physical Uvicorn listener through ASGI where supported; verify actual scope dispatch and routing rather than assuming HTTP Protocol already supports it. No separate server or runtime if the existing listener suffices. Preserve App discovery and admission, interface/catalog lifetime, shutdown, and auth/forwarding rules at the existing boundaries. Platform WebSocket support was deferred; do not claim proxy deployment is already ready.

A controller is invoked **once per admitted duplex operation**, not for each frame or chunk. It connects one input Stream to a service and returns the output Stream. The service operates in terms of data, not a socket object.

```text
remote client --> WebSocket receiver --> input Stream[bytes]
                                              |
                                         inference service
                                              |
remote client <-- WebSocket sender   <-- output Stream[Vector]
```

Conceptual controller shape (not current executable API):

```python
async def animate(self, audio: Stream[bytes]) -> Stream[Vector]:
	return await service.animate(audio)
```

Whether service creation is synchronous or asynchronous depends on its actual readiness requirements. Do not mandate `await` merely for symmetry. The transport starts/consumes the streams it owns, receives and sends concurrently, and supervises the entire exchange through existing Core executions. The service owns its processing lifetime and terminates its output when input completes or it fails. Precisely define transfer of ownership for service-produced streams: disconnect must stop the input receiver, cancel/retire the owned processing execution and output delivery, and await cleanup. Avoid cancelling unrelated shared services. Define half-close behavior, error propagation and normal completion against WebSocket's actual close semantics; neither input EOF nor consumer cancellation may leave the other direction blocked forever.

A single WebSocket message can contain application data, and a message may be fragmented into multiple WebSocket frames. ASGI commonly exposes complete text/binary messages; the native protocol handles WebSocket framing, ping/pong and close. TCP segments and packet boundaries are controlled by the network stack. Do not implement those in Core or encode an arbitrary universal frame header. Specify at the endpoint how `T` maps to WebSocket text/binary messages; for bytes use binary messages, for structured vectors choose an actual compatible codec (JSON or binary as justified). Preserve application-level element boundaries where needed. No separate Event channel, RPC, topic registry, multiplexing protocol, heartbeat layer or per-user singleton in advance of necessity. The earlier discussion contemplated one socket per duplex operation; physical connection sharing remains a design question if actual concurrent-operation costs justify it. Browser per-origin limits are not a global server user limit.

### Face acceptance witness

The actual requirement is a low-latency pipeline from native ChatGPT audio (PCM mono int16, 24 kHz, 20 ms blocks; 480 samples / 960 bytes per such block) through inference to a 52-component animation vector, consumed by the existing frontend/Translator/Head pipeline. These dimensions are current Face domain requirements, not Stream configuration defaults. Keep native assistant speech undelayed, preserve order and timing, avoid unnecessary base64/JSON conversion of audio, and measure latency from producer to vector delivery, not merely WebSocket throughput. A slow client, service error, disconnect, and multiple independent clients must not leak tasks or stall the whole application. No production Face changes until the Core/transport contract and a minimal isolated witness are approved.

## 12. Realization strategy: seek deletion first

This is a suggested investigation sequence, not approval to implement. The engineering agent should start with current source, mandatory decisions, and a concrete consumer inventory across repositories. Do not initiate a broad migration because the conceptual diagrams look unified.

| Step | Investigation and output |
| --- | --- |
| 1. Baseline | Enumerate Stream/Log plugins, Process, Resource callback consumers, Tracker, View/ModuleView, App catalogs, O commit path, HTTP SSE/proxy/response and MCP SDK/Protocol. List exact source files, active API contracts, lifetimes and execution contexts. Record baseline revisions and production line counts. |
| 2. Minimal Stream | Compare a native async iterable plus existing primitives with the contemplated Lifecycle-based writable channel. Define only necessary type/admission/completion/ownership semantics and prove no deadlocks or leaked consumers. Prepare minimal API decisions before implementation. |
| 3. Observation | Test whether Stream can replace callback delivery without breaking synchronous initial delivery, dependency refresh or last-observer release. Work out the smallest Resource/Tracker ownership change. Prefer one authoritative set over parallel registration and subscriber state. |
| 4. Storage and View | Preserve file/log format and live-tail behavior, View synchronous readiness and weak teardown; compare natural source adapters versus artificial queue layers. Preserve public behavior or explicitly request necessary API decisions. |
| 5. MCP / HTTP | Prepare protocol-specific minimal diffs using their existing address maps and wire delivery. Investigate removal of per-notification task sets and redundant delivery queues, not required URI/URL relationships. Verify shared interests and cleanup. |
| 6. Duplex | Only then design the socket endpoint against the real Face use case, using existing App infrastructure and the same Stream contract. Demonstrate working realtime transfer and cleanup in an isolated test. |

The order is challengeable. A small isolated duplex witness can be useful earlier to establish the minimum channel semantics, but must not silently commit a production API. Prefer direct mechanisms already present in Core. Do not add a universal adapter hierarchy, per-stream dedicated threads, duplicate source buffers, a second lifecycle Future, generalized Event/Subscription/StreamManager registries, or a parallel transport. If a callback is the natural implementation of a synchronous operation, preserve it; the objective is eliminating unnecessary public delivery diversity and internal coordination, not outlawing function calls.

## 13. Verification and performance gates

Use native project tests and focused witnesses, not an expansive CI campaign. Follow Culture requirements for approved public APIs, implementation iterations and review. Every proposed API must have adequate documentation for an agent to use it correctly: ownership, accepted inputs/results, lifecycle, error/cancellation semantics, examples, and limits. Report explicitly if any required expertise is missing.

| Area | Required witness / invariant |
| --- | --- |
| Core Stream | Ordered transfer, type/element semantics, idle wait without polling, normal completion vs failure/cancellation, stop wakes blocked operations, measure queue growth under a slow consumer (no bounded-memory guarantee in the initial design), no lost wakeups, cross-thread delivery if required, actual cleanup before Lifetime Future completes. |
| Resource | First/last consumer, independent consumers, initial file mappings, O no-initial behavior, final REMOVED, empty dependencies, subscription failure rollback, new consumer versus final departure race, no duplicate physical registration. |
| Tracker | Unchanged dependencies preserve stream identity, changed dependencies refresh native observation without ending consumer lifetime, failed computation restores prior dependencies, nested/task/thread isolation, paused behavior. |
| File / Log / Process | Historical bytes and timestamp records, range access, raw Log iteration, independent readers, live tail at EOF, finite EOF if explicitly offered, close one reader without closing others, macOS metadata notification, format plugin identity and persistence, Process logs/state. |
| View / App | Synchronous initial readiness or approved replacement, logical namespace correctness, changes/removals/reappearance, load failure retention, weak ownership and deterministic retirement, catalog reload and interface withdrawal. |
| O | Successful commit only, rolled-back write silence, local/remote ordering and cache invalidation, no echo, no awaiting inside transaction, unchanged source semantics. |
| MCP | Same URI shared by two listeners; disconnect one, other survives; last releases; multiple URI interests, duplicate spelling behavior, dependency refresh while subscribed, invalid URI rollback, hot reload, SDK shutdown, no stale or duplicate fan-out. |
| HTTP | Ordinary stream delivery/disconnect, one SSE connection with multiple interests, shared URL stream, GET/HEAD distinction, disconnect and final release, proxy chain and reconnect, catalog invalidation, no extra network round trip. |
| Socket | Concurrent input/output, message boundary handling, independent clients, overload, normal end, peer disconnect, service failure, cancellation, interface withdrawal, no leaked sockets, tasks, watchers or streams. |

A callback can be faster than an async Stream: a synchronous call has minimal overhead, while queued delivery may add buffering, wakes, scheduling and copying. A Stream may improve throughput through decoupling, but this is a hypothesis. Measure producer cost, throughput, end-to-end p50/p95/p99 latency, peak buffer size, idle CPU, task/thread count and teardown. Separate local in-process transfer from file-backed and network throughput. Compare native baseline and candidate on identical inputs, including slow consumers, many observations and mixed file/O updates. No arbitrary performance threshold has been approved; report numbers and regressions, not invented guarantees.

Produce an actual per-repository production diff and additions/removals, identifying which previous mechanisms are gone and why each remaining responsibility is necessary. An assistant-authored draft diff is not engine-generated evidence. Tests and measurements not executed must be labeled as such. Prefer a smaller, proven improvement over an elaborate generalization that fails the subtraction test.

## 14. Authoritative sources and remaining gaps

Read the latest versions before engineering. Links below identify the sources used or relevant to this design; historical commits are evidence of decisions, not current contracts.

- [Almasi Culture AGENTS](https://github.com/WordWield/almasi.culture/blob/master/AGENTS.md), [architecture style](https://github.com/WordWield/almasi.culture/blob/master/style.architecture.md), [Almasi style](https://github.com/WordWield/almasi.culture/blob/master/style.almasi.md), [code style](https://github.com/WordWield/almasi.culture/blob/master/style.code.md), [documentation style](https://github.com/WordWield/almasi.culture/blob/master/style.documentation.md).
- Core [Resource architecture](https://github.com/WordWield/almasi.a/blob/master/docs/architecture.resources.md), [Resource](https://github.com/WordWield/almasi.a/blob/master/lib/resource.py), [DataManager](https://github.com/WordWield/almasi.a/blob/master/lib/data_manager.py), [Tracker](https://github.com/WordWield/almasi.a/blob/master/root/services/tracker.py), [Lifecycle](https://github.com/WordWield/almasi.a/blob/master/lib/lifecycle.py), [Future](https://github.com/WordWield/almasi.a/blob/master/lib/future.py).
- Core [File](https://github.com/WordWield/almasi.a/blob/master/lib/file.py), [FilesystemItem](https://github.com/WordWield/almasi.a/blob/master/lib/filesystem_item.py), [Stream](https://github.com/WordWield/almasi.a/blob/master/lib/stream.py), [Log](https://github.com/WordWield/almasi.a/blob/master/lib/log.py), [View](https://github.com/WordWield/almasi.a/blob/master/lib/view.py), [ChangeQueue](https://github.com/WordWield/almasi.a/blob/master/lib/change_queue.py), [Process architecture](https://github.com/WordWield/almasi.a/blob/master/docs/architecture.process.md).
- O [committed-change delivery](https://github.com/WordWield/almasi.o/blob/master/docs/architecture.sync.md).
- App [lifetime](https://github.com/WordWield/almasi.app/blob/main/docs/lifetime.md), HTTP [architecture and shared URL observation](https://github.com/WordWield/almasi.http/blob/main/docs/architecture.md).
- MCP [architecture](https://github.com/WordWield/almasi.mcp/blob/master/docs/architecture.md), [resources](https://github.com/WordWield/almasi.mcp/blob/master/docs/resources.md), [SDK contract](https://github.com/WordWield/almasi.mcp/blob/master/docs/mcp_sdk.md), [Protocol implementation](https://github.com/WordWield/almasi.mcp/blob/master/root/protocol.py), [SDK implementation](https://github.com/WordWield/almasi.mcp/blob/master/root/mcp_sdk.py).

No production code was changed, no tests or benchmarks were run, no negative delta has been established. The complete downstream consumer inventory, latest branch/pin reconciliation, exact SDK listener-count exposure, existing WebSocket ASGI dispatch, Core waiting implementation suitability, and final Stream semantics remain to be verified. This document does not replace authoritative existing contracts. It deliberately does not settle unapproved public API choices.

## 15. The criterion of beauty

A service should not know whether its input comes from a file, a network connection, a computation, or an observation. An observer should not know whether its consumer is MCP, a browser, a View, or another service. A protocol should not need to recreate the semantics of the data it delivers. Each should know exactly what it owns and nothing more.

State, observation, projection, lifetime, and movement are different concepts. Their interplay should require no invented entity whose sole purpose is to join them. When we find ourselves adding such an entity, suspect that a responsibility has been split at the wrong boundary. Discover the commonality, restore its natural owner, and make the connecting mechanism disappear.

**One language of movement, many legitimate sources. Everything necessary exists, every invariant survives, every essential difference is preserved, and nothing unnecessary remains.**

## 16. Decisions protocol

**Opened:** 2026-12-25. **State:** Decisions in progress; no implementation roadmap approved.

At the owner's explicit instruction, maintain the decision protocol in this document rather than creating a separate `decisions.streaming.md`. This is a document-placement exception to the standard Culture convention for this session. If published to Core, the agent must treat the accepted decisions in this section as mandatory context and make their location discoverable without duplicating the decisions themselves. The authoritative working copy for this session is this file in the Core streaming branch; it is not yet a master contract or an approved implementation roadmap.

### Objective

Establish the minimum necessary common Stream contract, preserve the existing source and protocol invariants, and settle the public API and ownership choices before preparing a concrete, owner-approved implementation roadmap. The first proof should exercise both observation and realtime duplex transfer; the eventual migration must be justified by actual total architectural and production-code simplification. No speculative mechanism or public API is authorized merely by its inclusion in a question.

### Decision agenda

The following finite list is provisional only in the sense allowed by Decisions mode: additions must explicitly identify the accepted decision that caused them, and the total must be updated. The owner answers one question at a time. Earlier owner-directed concepts in section 1 remain the starting point; do not ask the owner to approve them again unless a genuine conflict appears.

| Question | Necessary choice | State |
| --- | --- | --- |
| 1 | Stream reader cardinality: one logical consumer or native broadcast | Accepted: A |
| 2 | Element type declaration, default, runtime validation and value ownership | Accepted: A |
| 3 | Producer admission API, synchronous and asynchronous needs | Accepted: A |
| 4 | Buffering and backpressure | Accepted: C (unbounded initially) |
| 5 | Terminal behavior, cancellation and failure semantics | Partially accepted: Decisions 9–13, 17–24; public Stream API, exception-class boundary, consumer-scoped abandonment and rejection of locks/Futures accepted; waiting and source execution-context integration open |
| 6 | Resource stream API, initial delivery, ownership and retirement | Partially accepted: Decisions 7, 12, 14; remaining representation, initial delivery, defaults and integration contracts open |
| 7 | Tracker dependency replacement, paused observation, empty dependencies and delivery lifetime | Pending |
| 8 | File/Log/Process storage API, naming and independent readers | Partially accepted: Decisions 25–26; File range/append and textual Log accepted; source streaming integration remains open |
| 9 | View projection publication, synchronous readiness and lifetime | Partially accepted: Decision 15 preserves public API; internal integration open |
| 10 | MCP/HTTP URI/URL interests, shared delivery, remote bridges and shutdown | Partially accepted: future one-to-one URI cardinality, implementation deferred; other choices pending |
| 11 | Socket controller declaration, typed invocation, duplex ownership and protocol integration | Pending |
| 12 | Scope and acceptance gates of the initial proof, coordinated migration and roadmap | Pending |
| 13 | Exact public, protected, framework and private method contracts across affected classes; additions, changes, deletions and ownership | Pending; added by Decision 16 |

### Question 1 of 12 — Reader cardinality

**Current state:** Existing file-backed Stream creates independent replay/tail iterators; Resource supports one callback; the proposed generic Stream is a unidirectional channel. Independent observation consumers and file readers must remain possible.

**Alternative A (recommended):** One generic Stream represents one logical consumer's ordered sequence. Independent consumers obtain independent streams from the source (Resource, File, View, etc.). Do not introduce an implicit broadcast or competing-consumer contract. A second concurrent iterator on the same live channel is not admitted. This does not remove independent readers of the same file, or prevent Resource from sharing its physical observation across many distinct streams. MCP may use one native stream per URI and retain its existing SDK fan-out.

**Alternative B:** A single generic Stream natively broadcasts to multiple independent iterators. It must then own per-reader progress, retention/overflow policy, late-join semantics and reader retirement even when used for a simple point-to-point audio channel.

**Reason for A:** Multiplicity of consumers is a property of the publishing source or protocol, not a necessary property of every channel. Keep the generic Stream minimal; preserve the essential multiplicity at its natural owner.

**Owner decision:** Accepted A on 2026-12-25. Owner: “Утверждаю: один Stream — один логический потребитель. Источник создаёт независимые Stream для разных потребителей.”

### Question 2 of 12 — Element type and ownership

**Current state:** The owner proposed a type supplied at construction, with bytes as the default, and support for native Python and O objects. The current file-backed Stream accepts bytes; the new channel must also carry change dictionaries and Face vectors. Python annotations do not enforce a runtime type.

**Alternative A (recommended):** Declare a runtime element class at construction, conceptually `a.Stream()` for bytes and `a.Stream(dict)` or `a.Stream(SomeOType)` for other values. Validate admitted elements against that class without conversion, serialization, persistent allocation or implicit copying. Transfer the existing reference; the producer must not mutate shared mutable values while delivery or consumption is outstanding. Publish independent values where mutable ownership cannot safely be shared. Parameterized container schemas are not runtime classes; no recursive schema validation is implied. Static generic notation may describe the same contract without becoming a second runtime type system. Exact API spelling remains subject to this decision and implementation feasibility.

**Alternative B:** Keep the same type declaration and reference-transfer semantics, but use the type as documentation/static guidance only, without runtime validation at admission. Type correctness is then entirely the producer's responsibility.

**Reason for A:** One cheap boundary check makes the channel contract explicit and protects the consumer without introducing a converter or a second schema system. Measure the cost rather than assuming it is free.

**Owner decision:** Accepted A on 2026-12-25. Owner: “Утверждаю: тип Stream задаётся при создании, по умолчанию bytes. Проверка типа без преобразования и копирования объектов.”

### Question 3 of 12 — Producer admission

**Current state:** Resource notifications arrive from synchronous source workers; Tracker and O transaction scopes must not suspend. Network and processing producers can await. The owner's original producer notation was `stream(item)`.

**Alternative A (recommended):** `__call__(item)` is a synchronous, nonblocking admission operation. It validates the declared element type and admits the existing reference when capacity permits. No waiting for the reader, no implicit asynchronous task per item, and no implicit loss. The exact full-buffer result and whether asynchronous admission is additionally necessary are reserved for Question 4; this choice does not authorize an unbounded buffer, silent dropping, or an extra public method.

**Alternative B:** `__call__(item)` is asynchronous and every producer awaits admission. Synchronous observation sources then need an explicit bridging strategy; prove that it does not add unbounded queues, per-item execution, transaction suspension or changed source semantics.

**Reason for A:** Preserve direct publication by existing synchronous sources. Do not impose async scheduling on every element merely to expose an async consumer. The bounded, lossless asynchronous transfer requirement must still be resolved in Question 4; synchronous nonblocking producers cannot promise admission at arbitrary rates.

**Owner decision:** Accepted A on 2026-12-25. Owner: “Утверждаю: Stream.__call__ синхронный и неблокирующий.”

### Question 4 of 12 — Bounded buffering and backpressure

**Current state:** Decision 3 requires a synchronous nonblocking producer call. A finite in-memory buffer cannot accept every item indefinitely if the consumer is slower. Resource/O notifications may originate on synchronous workers, while network producers can suspend before reading more input. The initial proposal rejected unbounded accumulation; the owner subsequently explicitly accepted it for the initial implementation (Alternative C below). No silent drop or per-item task is acceptable.

**Alternative A (recommended):** A Stream has a finite element capacity; `stream(item)` returns `True` on admission and `False` on capacity exhaustion, leaving the item unadmitted. Invalid type or lifecycle misuse is a separate error, not ordinary backpressure. A synchronous producer must handle refusal according to its own domain contract (e.g. safe invalidation coalescing at the natural owner, or explicit overload failure/retirement). It must never ignore a refused required element. For lossless asynchronous producers, establish a cancellable wait-for-admission capability using the same buffer and admission logic, without polling or per-item background tasks; its exact public notation requires approval before implementation. Capacity counts elements, not necessarily bytes; the source/transport must bound item size where a byte bound matters. The specific capacity/default is not yet approved.

**Alternative B:** Same finite-buffer and no-silent-loss principles, but a full buffer raises an explicit overload exception to the synchronous producer rather than returning `False`. The source must handle the error or terminate the affected delivery. Lossless asynchronous producers still need a cancellable admission-wait capability sharing the buffer, not a separate queue.

**Original reason for A (superseded):** A boolean result makes finite-capacity refusal explicit. Further discussion established that no current necessity for a capacity policy has been demonstrated, and that this would impose handling on every producer.

**Alternative C (accepted):** Start with one unbounded `collections.deque` for in-memory transfer. Admit valid elements synchronously, in order, without waiting for a consumer or silently dropping data. No additional ChangeQueue, dedicated worker, capacity setting, capacity-refusal result or async admission API is required. Preserve existing source-backed buffering where applicable. The candidate implementation reuses a lock and `a.Future` for cross-thread wakeup; exact synchronization and lifecycle mechanics still require verification. Unbounded is not infinite memory: measure backlog and acknowledge possible memory growth under sustained producer/consumer imbalance. Actual allocation failure and terminal misuse are not successful admission. Exact success return and error contract are not newly approved here.

**Owner decision:** Accepted C on 2026-12-25. Owner: “Хорошо, давай пока неограниченную сделаем.” The owner explicitly rejected adding ChangeQueue and a worker for each Stream, and required revisiting only when necessary, not on a schedule.

**TODO:** Revisit unbounded buffering only if actual usage demonstrates a need for backpressure.

### Question 5 of 12 — Terminal behavior (open)

**Current state:** Stream inherits Lifecycle by owner direction; the initial buffer is unbounded. Normal producer completion and consumer cancellation are different intents. Existing Lifecycle/Future express actual termination and cancellation, but do not yet establish a producer-facing end-of-input operation for the proposed channel.

**Alternative A (recommended):** Normal producer completion ends admission and allows the consumer to drain accepted elements in FIFO order before iteration ends. Explicit cancellation abandons pending elements and releases resources. Failure must be observable; its exact handling of buffered items, the public completion operation, stop semantics, readiness and restart rules still require approval within Question 5. Reuse existing Lifecycle/Future semantics wherever they suffice; do not assume `stop()` is graceful producer completion or that a terminal Future can precede required cleanup. No additional public lifecycle state or API is approved by this question alone.

**Alternative B:** Every close immediately abandons queued elements, including a normal producer finish. This simplifies termination but cannot preserve lossless finite transfer without making the producer wait for delivery before closing.

**Reason for A:** Successful delivery and abandoning delivery are essentially different intents. Preserve both using existing lifecycle ownership as far as possible.

**Owner decision:** Normal producer completion through `stream.end()` is accepted (Decision 13); other terminal details remain open.

### Question 5 continuation — Natural ownership and observation symmetry

**Owner-confirmed conceptual boundaries (2026-12-25):**

- File and O are data owners; Resource observes data and must not become a superclass of File. Stream transports data, rather than owning data or representing a storage kind.
- The direct logical consumer naturally owns the Stream. In HTTP this may be the response object rather than the controller invocation. The exact transfer and release protocol remains open.
- Do not expose `file.get_resource().get_stream()` to consumers. Hiding the same chain behind a convenience method is not sufficient evidence of architectural simplification.
- The owner proposed a shared Observer service for all observable entities, reusing Resource observation and centralizing any necessary references and Futures. A consumer requests streaming from the Observer rather than making each source manage its own subscribers. This is the direction to investigate, not approval of a new class, concrete API, or mandatory registry.
- Observation has three independent semantic coordinates: `once / ever` (finite observation or continuing observation), `self / contents` (the entity or its contents), and `values / changes` (observed values or changes). The owner explicitly identified all three pairs. One versus many observed units is not a separate kind of observation or Stream. An individual observation may yield zero, one, or many units, including file chunks, directory members, object properties, or collection elements. These axes describe observation, not the generic Stream.

**Candidate realization and unresolved constraints:**

- Investigate whether the existing DataManager and Tracker already provide the natural basis for Observer, eliminating duplication instead of introducing another coordinator. Resource remains a concrete observation; do not force direct byte transfer or generated sequences (e.g. Face vectors) through unnecessary change observation.
- `once` and `ever` are lifetime semantics, not a distinction between a single item and multiple items. A finite file read and a growing-file tail both preserve sequential byte delivery, with temporary EOF not terminating a live tail. `values` versus `changes` is independent of lifetime. Define the baseline for `once + changes`, initial delivery, membership, depth of contents, read/write scope, and how source-specific events differ from state updates. Do not imply that every combination is meaningful without establishing its contract.
- Verified source facts: `DataManager` owns an active Resource list and delegates source instrumentation to subclasses; `Resource` has a single callback and observed ID set; `Tracker.track_reads()` and `track_writes()` collect identity sets within execution scopes rather than ordered per-operation values. Existing file observation must not be claimed to intercept arbitrary external file reads. Current file-backed Stream retains independent reader offsets. Preserve these capabilities without inventing new source APIs or observers unless a necessity is proven.
- Weak references alone do not establish deterministic retirement: avoid retaining the Stream through a bound callback or task; define explicit stop, release and failure handling. Do not create workers per Stream. Whether a source or Observer creates a particular Stream is still an open ownership/API decision; independent streams per logical consumer remain binding.
- Question 5 remains open. The three axes are agreed conceptual coordinates, not approved public parameters or an implementation roadmap. Questions 6–8 must incorporate them without silently changing the agenda.

### Question 5 continuation — Three coordinates tested against the existing contracts (2026-12-25)

**Verified evidence (source, not an implementation result):**

- [DataManager](../lib/data_manager.py) already owns the single active Resource list, shared physical observation and source-adapter fan-out; [Resource](../lib/resource.py) owns the concrete observed identity set, membership and one callback. A separate Observer registry would duplicate existing ownership. Investigate moving the existing orchestration into the proposed Observer rather than stacking it on top. The source-adapter contract and Core's independence from O must survive.
- [Tracker](../root/services/tracker.py) already unifies read/write collection via one scoped operation. It yields sets of identities, not ordered read/write events or their historical values. Scope isolation, successful dependency replacement, rollback on computation failure and no suspension during native commit must survive. The existing FileManager implements read tracking but not filesystem write tracking; the [O ObjectManager](https://github.com/WordWield/almasi.o/blob/master/root/services/object_manager.py) captures successful local commits, not all external writes or historical values. Physical invalidation is not equivalent to observing a write invocation.
- FileManager supplies initial ADDED identities; ObjectManager._subscribe returns None because O change reception is already active. Uniform initial values or initial additions for O therefore require an explicit reading/enumeration contract; they are not provided by current Resource subscription. Resource changes are identity invalidations/membership events, not byte-range patches or captured values.
- [Lifecycle](../lib/lifecycle.py) starts an execution Future via a bound _run operation, even for a passive component. Its stop cancels that execution and waits for cleanup; it is not graceful end-of-input. Reusing it unchanged for each Stream must be checked against passive channel ownership, retention, and the prohibition on a dedicated worker. Do not complete the lifetime Future manually before cleanup.

**Proposed semantic model (not additional approved API):**

An observation selects a sequence of observable units and determines their representation and lifetime. One/many is not a coordinate. The three owner-confirmed pairs remain independent where meaningful:

| Coordinate | Meaning |
| --- | --- |
| once / ever | One bounded observation (possibly many units) / continuing observation until the owning scope ends or the source terminates |
| self / contents | The selected entity / units contained by that entity, with source-specific membership and depth |
| values / changes | The observed units / changes relative to an established baseline |

A File can yield byte chunks; a Directory can yield members; O can yield an object or its properties/collection members. The same Stream contract delivers those units regardless of cardinality. For a growing file, temporary EOF is not termination; appending bytes is a delta, while replacing or truncating bytes is not an append. Do not claim that a file notification provides the changed bytes or that every chunk is a separate snapshot. File content and native read offsets must remain naturally owned by file access, not copied into a second history just for observation.

Reads and writes are possible subjects of observation (execution-scoped accesses), not an extra lifetime or representation axis. The existing Tracker's result is the set of accessed identities, which may subsequently be observed as dependencies; an ordered event trace would be a different, currently unapproved capability. A realtime generated sequence such as Face vectors can use the same typed Stream without pretending to be an O/file state change, inventing a stored snapshot, or routing every item through Resource. Direct producer publication remains valid.

**Initial delivery hypothesis:** when the intent is to observe the current population from an empty baseline, once + changes yields initial additions, and ever + changes can yield the same initial additions followed by relevant changes. Changes since some historical state are not recoverable without that state or history. This baseline convention is a candidate, not accepted; exact self/contents semantics, initial delivery and change representation belong to Question 6. Not every Cartesian combination is necessarily meaningful for every source.

**Question 5 remains open:** finite observation naturally stops producing when its bounded operation completes; continuing observation uses its own termination condition. Successful completion closes admission while preserving already admitted values for the consumer; cancellation abandons remaining values and releases the observation. These are different outcomes, not different Stream kinds. The concrete public operation(s), use of the existing Lifecycle contract and cleanup ordering remain to be resolved. Neither an extra Producer superclass, registry, worker nor a new public method is authorized by this analysis.

**Unresolved ownership and dependency selection (owner's clarification):** A Resource may be defined explicitly by a file name or set of files, or arise automatically through discovery of dependencies (including Tracker). Seek one observation model for both origins of the observed identity set; do not require a separate observation abstraction merely because selection is automatic. The owner has not accepted the separate Observer layer and wants clear ownership, lifetime, and release. Investigate whether the existing Resource and DataManager already suffice, including the distinction between temporary observations and explicitly retained observations. The observation must not leak after its owning scope terminates; shared physical observation must not be stopped prematurely. No new API, entity, or lifetime rule is approved here.

### Incremental transition through DataManager (open hypothesis)

The owner proposed a soft transition: add streaming to the existing DataManager instead of introducing an independent Observer. Reuse the existing Resource registration, source matching, tracking and shared physical observation. Preserve current callback consumers during migration. A stream-backed observation may be a new delivery path over that existing machinery; its lifetime must release its registration without stopping observation still needed by others. Determine the natural owner of the temporary Resource and exact public API before implementation. No Observer layer, second registry, public API or lifecycle contract is approved by this proposal.

The owner is exploring removing explicit `subscribe()` / `unsubscribe()` from the consumer API. Candidate symmetry: observation begins and ends with its owning Stream lifetime, while DataManager retains internal physical registration and release as necessary. Tracker's current unsubscribe/resubscribe on dependency replacement is not consumer termination: preserve the same live Stream while changing its observed IDs, including empty-set transitions where required. Whether all callback consumers can migrate and which internal operations can be eliminated remain open; no API removal approved.

### Subscription API migration audit (2026-12-25; partial source audit, not an approved change)

The owner requested verification across Almasi before eliminating subscribe/unsubscribe. The current recommendation is to remove explicit observation subscription management from stream consumers where Stream lifetime really subsumes it, not to outlaw synchronous callbacks or erase necessary physical/protocol registration.

| Verified source | Migration assessment and invariant |
| --- | --- |
| [DataManager](../lib/data_manager.py), [Resource](../lib/resource.py), [FileManager](../root/services/file_manager.py), [ObjectManager](https://github.com/WordWield/almasi.o/blob/master/root/services/object_manager.py) | One authoritative active observation list and last-use release must remain; physical source registration/release cannot simply disappear. Stream admission may reuse the existing callable delivery contract during migration. No new Observer registry. |
| [FilesystemItem](../lib/filesystem_item.py), [Stream](../lib/stream.py) | FilesystemItem.subscribe creates one Resource over the path and recursive directory membership; File, Directory, Stream and Log share it. Existing file tail consumes notifications only to wake the reader, with independent offsets. Preserve direct file access and final cleanup. |
| [Tracker](../root/services/tracker.py), [Core tests](../root/tests/test_resource_subscriptions.py), [O tests](https://github.com/WordWield/almasi.o/blob/master/root/tests/test_resource.py) | Current callback is saved and restored when IDs change; tests assert existing empty-set and subscription behavior. Preserve live consumer identity while refreshing dependencies; revise conflicting empty-set behavior only by explicit decision. |
| [View](../lib/view.py), [App](https://github.com/WordWield/almasi.app/blob/main/root/services/app.py) | View publishes the initial mapping synchronously in its constructor; App immediately reads that mapping to initialize controllers, then serves updates. Weak-reference cleanup is intentional. Pure async replacement requires preserving synchronous initial publication or an approved readiness change; an extra task merely to remove a callback is not a simplification. |
| [HTTP Protocol](https://github.com/WordWield/almasi.http/blob/main/root/protocol.py), [browser API](https://github.com/WordWield/almasi.app/blob/main/root/static/js/api.js) | Native dependency observation can migrate to Stream; URL/verb identity, shared interest and browser subscribe remain separate wire semantics. Preserve final-release cleanup, and tracked dependency updates. |
| [MCP Protocol](https://github.com/WordWield/almasi.mcp/blob/master/root/protocol.py), [SDK](https://github.com/WordWield/almasi.mcp/blob/master/root/mcp_sdk.py) | Native Resource callbacks can migrate to Stream; SDK listener acquire/release and per-URI interest counts express a separate required lifetime. Do not remove the wire subscription contract. |
| [Bus Request](https://github.com/WordWield/almasi.bus/blob/master/root/services/request.py) | One reply Future is resolved synchronously on the observation thread under a lock, with initial read after registering to prevent missed replies. A Stream may add a queue/wakeup and another execution path to a one-shot operation. Compare retaining the direct Future path against a genuinely simpler finite observation before replacing. |
| [Bus Response](https://github.com/WordWield/almasi.bus/blob/master/root/services/response.py) | Mount observes the inbox and explicitly schedules initial dispatch; withdrawal stops admission before draining/cancelling pending executions and releasing the inbox. Stream migration must preserve mount readiness, thread affinity and ordered teardown. |
| [Bus Participants](https://github.com/WordWield/almasi.bus/blob/master/root/services/participants.py), [Project](https://github.com/WordWield/almasi.project/blob/master/root/services/project.py), [Petal](https://github.com/WordWield/almasi.project/blob/master/root/petal.py) | Participants.observe returns Resource, publishes initial detached registration snapshots synchronously, and updates the observed ID set dynamically. Project observes demand before starting petals; Petal observes readiness before starting its process. Both explicitly unsubscribe on teardown. This is a concrete additional migration group; preserve initial-state delivery, detached snapshots, deletion, thread affinity, readiness and shutdown ordering. |

**Coverage limitation:** enumerated source trees of all 23 nonlegacy almasi-named WordWield repositories other than Culture (Core streaming branch; other default branches). GitHub organization-wide code searches returned zero with incomplete_results=true; direct git failed DNS resolution. Inspected the relevant source files listed above, as well as selected Platform, Auth, Face, Source, Do and Code files; did not read every tracked source file in every repository or audit the legacy repositories. Empty search results are not absence evidence. Full call-site inventory and native behavioral checks remain necessary before deleting the API. No tests, production modifications or production delta claimed. No new public method or removal approved.

### Unified streaming entry point (owner proposal, 2026-12-25)

Owner requirements: two parallel observation mechanisms are too complex to support; prefer one public streaming API and investigate whether performance on the hot path warrants an essential distinction. The owner proposed `a.stream(file_or_method, 'r' | 'w' | 'rw')` and `o.stream(...)` extending it to O objects. This is design intent, not a finalized signature or authorization to implement. Keep one observation registration mechanism and one Stream lifetime; do not retain two permanent public delivery APIs merely for compatibility.

Verified architecture: Core A exposes library methods and O is created using a.extend('o'), so inherited behavior is a plausible natural home for the common entry point. FileManager and ObjectManager already extend DataManager; Tracker already collects file/O identity sets for scoped reads and committed writes. Prefer one inherited implementation with source-owned adaptation instead of independently implementing a.stream and o.stream; preserve Core independence from O and ontology/fork identity. Do not require application authors to construct Resource or invoke subscribe/unsubscribe manually. A temporary observation may belong to its Stream and release registration on its actual termination. Resource's independent explicit identity remains unresolved where callers need to refresh or share dependencies; do not delete it merely by hiding it.

The meaning of r/w/rw must be decided, not inferred from Python file open modes. One interpretation is selection of read/write accesses in a method's execution (dependency discovery); a directly supplied file/object already identifies the data, so a mode would then be redundant unless actual access events are intended. Another interpretation is an event filter for reads/writes of an explicit target or during an execution. This is not equivalent to the existing dependency-tracking-plus-change-notification contract: external filesystem reads are not observable by current watchers, and file write interception is not implemented. Keep operation selection separate from transport direction, once/ever, self/contents, and values/changes. A callable must not be repeatedly executed or have its writes replayed by default. Exact invocation, result ownership, initial delivery, dynamic dependency refresh and access-event semantics need explicit decisions. No new API is executable or approved yet.

Performance: current O ObjectChangeQueue delivers committed batches after local forwarding or remote invalidation, and DataManager matches each batch to active Resource sets. Tracker collects IDs synchronously at the access boundary; do not enqueue every tracked read/write or add per-item tasks, duplicate buffers, or a dedicated worker per Stream. Retain direct synchronous admission and move asynchronous delivery only to the actual delivery boundary. Existing Bus Request resolves one Future directly; stream migration may add a wake and scheduling latency in that one-shot hot path; View has synchronous initial publication. One public API need not entail multiple independent delivery/registration systems, nor does it require async scheduling per read. Existing _benchmark_stream.py measures file storage append/range read, not the proposed in-memory channel. Actual overhead is unmeasured. Compare equivalent workloads: Bus round-trip and reply latency, O tracking and commit throughput, file notifications, Face transfer; measure producer cost and end-to-end p50/p95/p99, with idle and high-rate cases. No native benchmark or CI run performed in this turn; no production delta established.

**Owner clarification (2026-12-25):** `r`, `w`, and `rw` select what is tracked (reads, writes, or both), not the direction of Stream data transfer. The owner explicitly confirmed this distinction. Keep the selection independent from once/ever, self/contents and values/changes. Open: whether the selected accesses are emitted as observed units or used to discover dependencies whose subsequent changes are emitted; the existing Tracker collects identity sets, not individual access events. A method's execution scope and a directly selected file/object must have coherent semantics; do not silently repeat methods with side effects or claim observation of external reads. No final API signature or implementation approved.

### Stream retirement and MCP resource compatibility (2026-12-25)

Owner requirement: stopping a Stream from any owning context must release DataManager's registration and retained references, making the Stream eligible for garbage collection once all other strong references are gone. Stop is deterministic resource cleanup, not a request to force Python garbage collection. The proposed Stream is not yet implemented; current Stream is still File-backed. Current Lifecycle._run awaits __stop__ in a shielded finally, and stop awaits actual lifetime termination. Prefer using that existing cleanup boundary to unregister the observation and release unused physical watchers, rather than a separate per-Stream watcher or polling/GC-dependent cleanup. If Stream needs specialized source cleanup, establish a minimal owner-controlled contract without a Core dependency on MCP or O. Verify registration/removal exactly once, termination from another thread, natural completion, failure/start rollback, concurrent delivery, final removal, and no retained strong references through callbacks, Futures, tasks or buffered objects. An independently retained consumer reference prevents GC; this is expected.

MCP compatibility is conditional but feasible. Current [Protocol](https://github.com/WordWield/almasi.mcp/blob/master/root/protocol.py) retains one Resource and listener count per exact URI; first interest calls the checked resource operation to discover dependencies, later reads reuse its Resource, and final release unsubscribes. [O Controller](https://github.com/WordWield/almasi.o/blob/master/root/base/controller.py) invokes the actual checked operation under Tracker.track_reads(resource), excludes temporary bound argument IDs and returns the typed operation result. [MCP SDK](https://github.com/WordWield/almasi.mcp/blob/master/root/mcp_sdk.py) acquires/releases each listen request's URI interests and publishes URI invalidations. Thus the unified API must support tracked invocation yielding the ordinary operation result without double execution, and dependency refresh of the same live Stream on later reads (including an empty dependency set if the new contract requires it). Do not interpret tracking r as automatically rerunning the resource on every invalidation or replacing the resource's return type with Stream. For the existing contract, notifications cause the client to read the resource again.

Candidate: one Stream per active exact URI, owned by MCP Protocol, forwarding native invalidations to SDK.publish_resource_change(uri). The SDK continues wire fan-out. Disconnect one of two listeners: keep Stream alive; last listener leaves: Protocol awaits Stream.stop(), retires its consumer/publication execution and releases URI entry, DataManager unregisters observation and unused physical watchers. External Stream stop while interests remain must retire the matching observation generation and publication execution; define failure/recovery policy rather than leaving stale live entries. Do not wait for a cleanup path requiring the lock held by the stopping caller. Preserve strict checked invocation, URI spelling/argument identity, shared SDK interests, generation checks and shutdown order. Existing remote MCP subscriptions remain unsupported. The listener count cannot be eliminated solely by introducing Stream; use authoritative SDK membership if available or retain count. No implementation, tests, benchmark or exact final API approved.

### Owner-confirmed invariants and boolean source semantics (2026-12-25)

Preserve existing public APIs except explicitly agreed changes, and preserve performance. These are migration invariants, not optional tradeoffs. If any necessary decision or knowledge gap remains, enter Decisions rather than assume a contract or proceed with implementation. Performance must be verified against equivalent native workloads; no numeric regression tolerance has been approved.

| Coordinate | Selection |
| --- | --- |
| Tracking | r / w / rw |
| Lifetime | once / ever, determined by what is passed to .stream() |
| Scope | self / contents, determined by what is passed to .stream() |
| Representation | values / changes, determined by what is passed to .stream() |

Owner clarification: every such determination must be expressed in code as explicit boolean predicates and if branches. The last three coordinates are derived from the supplied source, not automatically additional public mode parameters. Prefer one shared implementation with independent boolean conditions (conceptual names: is_continuous, includes_contents, emits_changes; tracking can use tracks_reads and tracks_writes). Do not create separate classes, a Cartesian matrix of implementations, dispatch machinery, or redundant stored state to represent combinations. Evaluate source properties at the appropriate boundary, not repeatedly in the per-element hot path without necessity. Exact predicates, source forms, public signature and ownership of each branch still require decisions; no implementation approved.

**Question 5 continuation (lifetime choice accepted below; other terminal semantics open):** The same callable may be needed for bounded dependency discovery during one invocation and continuing observation of the dependencies for an MCP resource. Candidate A (recommended): a supplied callable describes ongoing observation of its discovered dependencies, with discovery/refresh on actual invocations; a finite execution needs a distinguishable source form. Candidate B: a supplied callable describes only one bounded tracked execution; ongoing observation needs a distinguishable source form. Neither implies automatically rerunning methods with side effects, or executing an MCP operation twice. Choose the semantic mapping before defining the concrete source forms and boolean predicates. The existing agenda covers this under Questions 5–7; no additional question count or API is approved here.

### Question 5 continuation — Invocation ownership (open)

A callable passed to stream() selects continuing observation of dependencies, as approved below. A method can serve several independent MCP resource URIs with different arguments; its method identity alone does not distinguish observations. Existing O Controller.__invoke__ receives the Resource selected by the exact URI, tracks the actual checked invocation and returns its ordinary typed result. Retain that isolation. No automatic rerun on dependency changes, or duplicate execution, is authorized.

**Alternative A (recommended):** The calling owner explicitly associates the actual invocation with its existing Stream observation. Only those invocations refresh that observation's dependency set. Reuse the existing invocation boundary and preserve URI-specific identity, argument exclusion and synchronous tracking. The precise association syntax is open; do not add public parameters before approval.

**Alternative B:** Associate a Stream with a method and its bound arguments at construction; matching invocations refresh that observation implicitly. Investigate whether the native invocation identity is sufficient without a new global method registry, argument canonicalization or cross-context interception. A bare method identity or union of all callers' dependencies is insufficient to preserve independent MCP resource semantics.

**Reason for A:** The caller already knows which observation it is refreshing. Avoid rediscovering identity through a parallel matching mechanism. Both alternatives must preserve ordinary method results, exactly-once invocation and existing public contracts except approved changes.

### Question 6 continuation — Observation and Stream construction (open)

Owner proposed `DataManager.observe(source).stream()` as the internal composition behind the single public entry point `a.stream(...)` (and inherited `o.stream(...)`). In this candidate, observe returns a Resource and stream is a Resource method. Current DataManager has subscribe/unsubscribe, not observe; current Resource has subscribe(callback), not stream(). The separation is coherent if observation creation and delivery are genuinely distinct responsibilities. Under accepted one-to-one cardinality, Resource.stream() must not create a new channel on every invocation or require separately managed public subscription; consider one owned Stream reference, and whether a property suffices if it merely retrieves it. Preserve deterministic cleanup on Stream.stop(), independent Resources for independent logical consumers, shared physical observation, existing API except agreed changes, and performance. Compare this composition with DataManager.stream(source) returning the channel directly. Do not assume a new public API, a particular creation/start boundary, or a final ownership direction before owner approval.

**Owner decision (Voice Decisions):** Rejected `DataManager.observe(source).stream()` and the corresponding Resource.stream() method as the proposed composition. With exactly one Stream per Resource, this exposes an unnecessary intermediate operation. Direct `DataManager.stream(source)` remains a candidate, not yet explicitly approved; creation and lifecycle ownership remain open.

### Question 6 continuation — Observation independence from transfer (open)

The owner questioned why observation should know about streaming and recalled the already accepted design that the new Stream inherits Lifecycle. Observation semantics and channel mechanics are distinct. Investigate keeping Resource concerned with observed identities and matching, while DataManager associates the observation with its one Stream and releases registration on the Stream's actual termination. Reuse the existing registration collection rather than adding a second registry; generic Stream must not depend on Resource, DataManager, files or O. Whether Resource retains a generic delivery callable or DataManager performs delivery directly, and how existing Lifecycle cleanup suffices without new hooks or workers, remain open. This is a candidate ownership direction, not a new accepted decision or API. Current production Stream still inherits File.

### Question 6 continuation — DataManager reference ownership (open)

Current DataManager holds strong references in _resources (a list); each Resource holds one callback strongly. Current Lifecycle.start schedules a bound _run operation, which itself retains the running instance until termination. Python weak references alone cannot make a running Lifecycle collectible or unregister physical source observations deterministically.

Candidate A (recommended for investigation): replace the active observation list with one mapping of Stream to Resource, using ordinary strong references during the active observation, with exact-pair removal and unused-ID release in the existing lifecycle cleanup boundary before stop returns. This is one authoritative registration, not a second registry. Stream remains consumer-owned in the lifecycle sense, and DataManager owns its active registration, not independent cancellation rights. No GC-triggered cleanup contract is implied. Verify how cleanup is connected without making generic Stream depend on observation or adding a worker; no concrete integration API is approved.

Candidate B: a weak-key mapping (Stream to Resource), provided Resource and all other retained paths do not strongly reference the Stream. This does not remove the explicit stop/physical cleanup requirement, and current running Lifecycle execution still retains the Stream. Prefer weak references only if a separately required abandonment contract is established. Neither choice authorizes leaking registrations, retaining stopped streams, changing public APIs without approval, or compromising performance.

**Lifetime Future ownership (clarification, not a new decision):** Existing Lifecycle already stores its own `_lifetime_future`; `await start()` returns that same Future and `await stop()` awaits actual cleanup and returns it. The proposed Stream inherits this ownership. DataManager should not duplicate lifetime state or maintain a parallel Future collection unless waiting on those Futures proves necessary. Existing private attributes are not an integration API; an observing owner can retain the Future returned by start when needed. The exact cleanup connection remains open.

### Accepted decisions during this session

1. **Single logical consumer per Stream (2026-12-25).** The owner approved Alternative A. A source creates independent streams for independent consumers. No generic broadcast, competing-consumer semantics, per-reader retention or stream subscriber registry. Preserve independent readers of the same file and shared physical observation by Resource. MCP can retain one logical native stream per URI and use its existing SDK fan-out. This establishes reader cardinality, not the complete lifecycle, restart, or buffering contract.

2. **Runtime element type (2026-12-25).** The owner approved Alternative A. Supply the type at construction; default to `bytes`. Validate at admission without conversion or copying. Native Python and O instances retain their identity. No recursive schema system or implicit persistence. Mutable references require producer/consumer ownership discipline; exact handling of cross-thread mutation remains a contract constraint.

3. **Synchronous nonblocking producer admission (2026-12-25).** The owner approved Alternative A. `Stream.__call__` is synchronous and nonblocking. It must not wait for the reader or spawn work per item. At the time of approval, buffering and capacity semantics were deferred to Question 4, which now selects unbounded buffering. No silent loss or additional asynchronous admission API is approved.

4. **Unbounded initial buffer (2026-12-25).** The owner approved Alternative C: one unbounded `collections.deque` for an in-memory channel, with no dedicated worker or ChangeQueue integration. Do not invent a capacity or overload API. No implicit loss; account for memory growth. The lock and existing `a.Future` wakeup are candidate internal mechanisms, not an approved new API. **TODO: Revisit unbounded buffering only if actual usage demonstrates a need for backpressure.**

5. **Callable lifetime selection (2026-12-25).** Owner accepted Alternative A: “переданный метод определяет непрерывное наблюдение за его зависимостями, обнаруживаемыми при его вызовах.” A supplied method selects ever, not a finite access trace. Discover and refresh dependencies on the method's actual invocations. This is a partial acceptance within Question 5; it does not settle how to associate invocations, finite-source syntax, terminal/restart semantics, initial delivery, or representation. Do not infer authorization for automatic re-execution, a global method registry, or a new public API.

6. **Deferred HTTP/MCP observation cardinality (2026-12-25).** Owner approved the future invariant: one active URI corresponds to one observation Stream in its protocol, independently of the number of subscribers. HTTP GET and HEAD may discover different dependencies of the same URI; preserve all necessary dependencies without separate observation Streams for those verbs. Preserve public APIs (except explicitly agreed changes), notification semantics, lifecycle cleanup and performance. Do not conflate an observation Stream with a response-body data Stream. Investigate the necessary commonality of HTTP and MCP ownership when this deferred work is undertaken; no common base implementation or dependency-merging mechanism is approved yet. **Deferred: do not implement as part of the current migration.**

7. **Resource–Stream cardinality (2026-12-25, Voice Decisions).** Owner confirmed: every observation `a.Resource` has exactly one associated Stream; not every Stream has a Resource. A generic Stream may transport data without observation (for example, Face audio). Keep observation and transfer as distinct responsibilities. This narrows earlier suggestions of several Streams per Resource; independent observation consumers may require distinct Resources, with physical observation shared by DataManager. It does not change the approved single logical consumer per Stream or require protocol-level broadcast in Core. The deferred URI cardinality decision above remains deferred. Creation, natural ownership, registration, dependency refresh and release ordering are still open; no implementation or API change is approved by this cardinality decision alone.

8. **Observation release invariant (2026-12-25).** Owner requires that successful `stream.stop()`, including when called outside DataManager, releases the associated observation registration and DataManager's strong references so that the Stream and Resource can be collected when no other owners retain them. Release physical watchers only when no other active observation requires them. Do not depend on garbage collection to initiate cleanup. Exact implementation and lifecycle ownership remain open.

9. **Passive Stream (2026-12-25, Voice Decisions).** The owner agreed with removing Lifecycle from the proposed universal Stream because it provides no useful work for this passive channel. Stream accepts values through `__call__` and delivers them through `__aiter__`, using the already accepted unbounded deque where buffering is needed. No independent execution, start operation, or Lifetime Future is required by the channel itself. A wakeup Future is not a Lifetime Future. This revises the previous inheritance direction, not the existing file-backed production implementation. Preserve the observation-release and collectability objective of Decision 8; the previous stop-specific contract must be reconsidered before implementation. Reference-based retirement, physical observation cleanup, and the exact end-of-data signal (including the proposed zero-argument call) remain open, not accepted API changes.

10. **Consumer-transparent termination (2026-12-25, Voice Decisions).** HTTP, MCP and other consumers read Stream through ordinary `async for`. They must not know how end-of-stream is represented, inspect an EOF marker, or call `stop()` to complete normal iteration. Stream delivers queued values in order and then ends asynchronous iteration naturally when the producer has completed transmission. The same consumer contract applies to once and ever. The producer-side completion API, early consumer abandonment and observation retirement remain separate open questions.

11. **Consumer-scoped Stream ownership (2026-12-25, Voice Decisions).** The consuming function owns the strong reference to Stream within its execution scope and iterates it through ordinary `async for`. For once, natural exhaustion ends that execution; for ever, withdrawal of the consumer cancels its owning execution using the existing HTTP/MCP consumer or session cancellation mechanism. In both cases execution cleanup releases the reference; Stream itself neither manages a task nor knows about connection cancellation. No independent Stream lifecycle or duplicate protocol-level lifetime management is needed for this purpose. Preserve shared URI interests: cancel a shared consuming execution only when its last logical interest leaves. Verify that existing cancellation reaches the correct execution and that no retained task, callback, iterator or registration keeps Stream alive after retirement. The exact integration in HTTP/MCP, reference graph and physical observation cleanup remain to be verified; this decision is not evidence of current implementation behavior.

12. **Weak-reference observation ownership (2026-12-25, Voice Decisions).** DataManager owns one authoritative mapping from `weakref.ref(Stream)` to its associated Resource, with a strong value reference and a weak key reference. Retain the weak reference with a callback registered for Stream collection. Neither Resource (including its delivery callback) nor DataManager may retain a strong path to Stream. When the last strong owner releases Stream and it is collected, the weak-reference callback retires the corresponding registration, releases the Resource reference, and reuses the existing unused-ID observation cleanup logic; physical observation is released only for IDs no remaining Resource needs. Resource and Stream must both be collectible once no other owners retain them. This replaces the earlier stop-specific release mechanism in Decision 8 while preserving its underlying release objective. The mechanism belongs exclusively to DataManager; generic Stream and consuming protocols do not implement it. No Stream Lifecycle, start/stop, lifetime Future, duplicate registry or per-Stream cleanup worker is required. A normal dict with retained weakref keys and explicit callback retirement is intended rather than relying on WeakKeyDictionary automatic deletion alone, which cannot perform the required physical observation cleanup. Verify callback execution context/thread safety, matching and removal ordering, absence of retained strong paths, shared-watch preservation, and shutdown behavior before implementation. GC timing is not a deterministic stop guarantee; do not claim otherwise. The producer-side EOF API remains open. No production implementation approved by this decision alone.

13. **Producer-side Stream completion (2026-12-25, Voice Decisions).** Owner approved `stream.end()` as the explicit producer-side operation for successful completion. It places an internal, unique EOF token into the same queue used for data and wakes a waiting reader. The iterator delivers all preceding queued values in order, consumes the token without yielding it, and ends normal asynchronous iteration. The token is not a public API or a user data value, including `None`. The same passive Stream implementation serves finite and continuing transfers: the producer determines when to call `end()`; the consumer simply uses `async for`. No separate Stream types, Lifecycle, `stop()` or lifetime Future are introduced for this purpose. This resolves the normal-completion API part of Question 5 and the outstanding EOF question in Decisions 9, 10 and 12; failure handling, repeated completion, post-completion admission and exact synchronization remain to be verified. No production implementation is authorized by this documentation update.

14. **Unified observation API and source-owned scope (2026-12-25, Voice Decisions).** One public API, `a.stream(source, once=False, values=False)` and its inherited O equivalent, replaces the proposed separate stream_values/stream_changes methods and caller-supplied contents/recursive options. The two boolean coordinates express finite versus continuing transfer and values versus change notifications. The source determines the observed identities, scope and necessary traversal. Directory observation includes descendants, consistent with existing FilesystemItem.subscribe; View retains its own configured recursive selection. File has no descendant scope. The general O nested-observation boundary remains open. The displayed defaults are proposals, not separately ratified; exact initial delivery, value representation and interaction with read/write tracking and callable invocation remain open. Finite versus continuing governs producer completion via Decision 13, not distinct Stream implementations. This revises the earlier source-only selection of all three coordinates. No production implementation authorized.

15. **Preserve View public API (2026-12-25, Voice Decisions).** Owner explicitly requested recording the decision to retain the complete existing View public API, including `View(directory, mask, on_change=None, recursive=False)` and mapping access methods. View owns selection, recursive policy, value realization, revisions and publication of logical catalog changes; the common stream mechanism supplies observation. Do not force View consumers to manage Streams or replace on_change with async iteration. Preserve synchronous initial population before constructor return, callback signature and publication order, effective/inherited namespace roots (including missing layers), changed-source-only loading, observation retirement and performance. Existing View._deliver ignores physical change details and invokes _update; preserve the distinction between physical invalidation and logical View changes. Whether the common API can replace the existing callback without an additional execution or compromising these invariants remains to be verified. View's public API is settled; internal integration is not. No production implementation authorized.

16. **Approval of every method contract (2026-12-25, owner instruction).** Before implementation, reach explicit agreement on every public and private method API introduced, modified or removed by this migration, including framework and protected methods. Present the exact signatures, return values, responsibilities, relevant failure behavior, caller/owner relationships and deletion targets. Include retained methods whose contracts are affected. Do not treat generic roadmap approval as method-level approval; do not invent unreviewed private methods during implementation. If another method becomes necessary, return to Decisions. This requirement applies to this streaming migration. It adds Question 13 (method-by-method API and ownership review) to the existing agenda; questions 5–12 retain their original scope and accepted portions. No implementation authorized.

17. **Unified normal and exceptional completion (2026-12-25, Decisions).** Owner explicitly approved `stream.end(error=None)`: “Утверждаю A: stream.end(error=None), накопленные данные передаются до завершения или исключения.” The existing producer-side completion operation accepts an optional exception. The consumer receives every previously admitted element in FIFO order, then ordinary asynchronous iteration ends successfully when error is None or raises the supplied exception when an error is present. Terminal markers remain private and are not delivered as values. No separate fail() method. This extends Decision 13 and partially resolves Question 5; valid exception types, repeated completion, admission after completion, return values and cross-thread synchronization remain open. No production implementation authorized.

18. **Strict producer termination (2026-12-25, Decisions).** Owner explicitly approved: “Утверждаю B: любые попытки записи или повторного завершения после end() вызывают RuntimeError.” After successful admission of the terminal marker by end(error=None), no later call to Stream.__call__ or Stream.end is admitted, even while preceding elements remain queued. Both operations raise RuntimeError on terminal misuse; repeated end is not idempotent and cannot replace the original terminal outcome. This extends Decisions 13 and 17. The check and admission must be atomic relative to each other, preserving the existing FIFO/no-silent-loss contract for accepted items. No new public state query is implied. Exact error types admitted by end, success return values, iterator reuse and synchronization implementation remain to be agreed. No production implementation authorized.

19. **One iteration per Stream lifetime (2026-12-25, Decisions).** Owner explicitly approved: “Утверждаю A: Stream допускает только одну итерацию за всё время существования.” Stream is a single-use transfer, not a replayable collection or resumable channel. A second iteration is not admitted, whether concurrent or sequential, even if the first iteration ended, failed or was abandoned. Independent consumers and replay of a stored source require independent Streams; preserve source-level reader independence. The exact exception for a second iteration and the internal atomic claim of the reader remain to be agreed. This extends Decisions 1, 10 and 11. No production implementation authorized.

20. **Complete public Stream API (2026-12-25, Decisions).** Owner explicitly approved the presented API and success return values: `__init__(element_type=bytes)`, `__call__(value)`, `__aiter__()`, `end(error=None)`. The producer operations __call__ and end return None on success; invalid types raise TypeError; repeated iteration, repeated end and admission after end raise RuntimeError. The constructor creates a passive single-use channel with the declared runtime element type; __aiter__ exposes ordinary asynchronous iteration. No public status query, chaining, capacity, start/stop or fail method. Preserve all previous decisions on FIFO, error delivery, ownership and type checking. The precise valid exception class boundary, private implementation method contracts and atomic synchronization remain to be reviewed. No production implementation authorized.

**Question 5 continuation (open):** The owner rejected the need for a separate terminal flag in the proposed private enqueue operation (“any error is terminal, no need”) and questioned putting errors into the data queue. Reconsider the private implementation before approval. A candidate is a data-only deque plus one terminal outcome (open, normal completion, or exception); drain accepted data before observing that outcome under the same synchronization contract. This would revise the internal EOF-token placement in Decision 13 without changing the accepted public API or delivery order. The candidate is not yet accepted; no private enqueue API is approved.

21. **Exceptional completion argument and transparent propagation (2026-12-25, Decisions).** Owner explicitly approved: “Утверждаю end(error=None): принимает только исключение или None.” The argument is an exception instance or None, not a string or exception class; invalid arguments raise TypeError under Decision 20. Preserve the supplied exception rather than converting it to RuntimeError or yielding it as data. Stream itself raises the exception on the consumer side through ordinary async iteration after delivering previously admitted values. No special error protocol or consumer-side handling is required. The exact distinction between Exception and BaseException, including Python's reserved iteration-termination exceptions and cancellation, must be resolved before implementing the contract. Internal terminal outcome representation remains open; this decision does not approve enqueueing an exception or an additional private method. No production implementation authorized.

**Question 5 continuation (open):** Owner rejects the proposed separate `_outcome` state and questions whether `end(error)` is necessary at all: why not raise the error at its original site? Distinguish a producer's ordinary exception propagation from a separate consumer's observation of incomplete transfer. A producer and consumer executing independently do not automatically share exceptions. If their existing execution owner supervises both and communicates failure or cancels the consumer, an error-bearing Stream may be redundant for that case; otherwise plain EOF can conceal producer failure and omission of EOF can strand a reader. Do not assume that all transfers have common supervision. The approved `end(error=None)` contract remains binding pending explicit revision; no new private outcome field or enqueue method is approved. Investigate whether all required transfer cases can preserve failure visibility without carrying errors through Stream.

### Question 5 research — Can Stream avoid carrying errors? (2026-12-25, not accepted)

Source inspection, not a runtime experiment. Core branch streaming: [Thread](../lib/thread.py), [Future](../lib/future.py), [Lifecycle](../lib/lifecycle.py), [Stream](../lib/stream.py), [Resource](../lib/resource.py), [DataManager](../lib/data_manager.py), [FileManager](../root/services/file_manager.py), [Tracker](../root/services/tracker.py), [Process](../lib/process.py), [Log](../lib/log.py). Related current implementations: [O ObjectManager](https://github.com/WordWield/almasi.o/blob/master/root/services/object_manager.py), [HTTP Protocol](https://github.com/WordWield/almasi.http/blob/main/root/protocol.py), [HTTP StreamResponse](https://github.com/WordWield/almasi.http/blob/main/root/types/stream_response.py), [MCP Protocol](https://github.com/WordWield/almasi.mcp/blob/master/root/protocol.py), [Face](https://github.com/WordWield/almasi.face/blob/master/root/services/face.py).

- Thread captures execution exceptions in its canonical Future; awaiting that Future rethrows the exception. Thread.__await_all__/__await_first__ return done/pending sets, not results, and cancel_on_error applies to errors in waiting, not automatically to a failed member. cancel_others on first completion also cancels on success, so it cannot by itself preserve normal draining. Lifecycle explicitly inspects and awaits failed child futures. No new supervision primitive has been established as necessary.
- File iteration in the consuming execution raises read errors directly; Tracker propagates invocation exceptions and restores its scope in finally. O's committed-ID notification machinery is independent of the writer's invocation outcome. A failed write must not automatically terminate unrelated observers. Process._complete observes both pipe reader futures after native retirement; _capture kills the child and raises on capture failure. Log readers are independent observers of persisted history, not necessarily consumers of the process lifetime. Preserve that distinction.
- Current Face master is a text-timeline async iterator and separate text-input call, not the contemplated independent audio inference pipeline. Iterator failure naturally propagates; input failure belongs to the input request. An independently scheduled audio pipeline can use its existing execution owner and producer/consumer futures if ownership is explicitly established; the future pipeline has not been implemented or tested here.
- Native HTTP StreamResponse delegates iteration to Starlette. A local iterator exception naturally escapes; after response headers have been sent, do not assume the original Python exception is deliverable to the network client as an HTTP error status. Observed HTTP/SSE stores a reader Future in entry['stream']; _read_stream logs and raises, but _release_stream only cancels it, and the SSE connection is shared. No verified automatic propagation of a failed reader Future into the browser or URI retirement. MCP tracks URI counts and schedules publication from callbacks; its _subscribe rolls back failed initial invocation, but there is no per-URI consumer Stream/Future yet. Do not terminate shared connections or unrelated URIs merely to avoid handling one source failure. Network error reporting is a protocol contract, not generic Stream behavior.
- FileManager uses native asyncio watcher tasks, not an existing supervised per-observation Future. _watch finally removes its watcher on failure, but no verified failure notification reaches affected Resources. Resource.receive_updates logs callback exceptions. A shared watcher can fail while a consumer of the proposed passive Stream is waiting; simply raising at the source does not wake or cancel that consumer. Existing implementation already has a failure-visibility gap. O change delivery and View callback/load failure policy likewise cannot be inferred from generic Future ownership; View currently logs per-file load failures and continues. Do not introduce a per-Stream worker or a duplicate supervision registry just to remove an argument.

Conclusion: generic Stream can have only end() if errors belong to an existing execution owner, that owner observes producer failure and guarantees consumer termination and the required delivery ordering. A direct iterator can raise without any forwarding. A genuinely independent producer/consumer pair has no automatic exception propagation: plain EOF can misrepresent failure, and no EOF can hang. The approved Decisions 17/20/21 require delivery of queued values followed by the original exception in the consumer iterator; simply cancelling the consumer or raising only at the producer does not preserve this invariant. If owner explicitly revises that requirement, prefer pure data transfer and use existing Future supervision wherever present; resolve the independent/shared observation failure cases and protocol policy before global removal of end(error). If the invariant remains, retain end(error) or establish a proven equivalent using existing execution ownership, without extra mechanisms in Stream. No private API, new entities, runtime results or implementation authorization are implied.

### Question 5 research — Method-level comparison of pure Stream and exceptional completion (2026-12-25, not accepted)

Owner requested exploration of variant A without changing the approved API. This is a source-level design comparison, not a production patch or runtime benchmark. The preceding research established current execution and observation behavior. Additional source inspection confirms that Core main.py exports await_all/await_first/cancel_all directly from Thread's existing group operations; no independent failure-supervision wrapper exists. Native Thread tests cover cancellation and actual retirement, not proof of the proposed Stream integration.

**Common minimal channel design (candidate, not approved private implementation):** Both alternatives use the same four public methods, one deque, the same lock, one waiting Future as necessary, single-use iterator claim and a terminal state required by strict post-end admission. Neither inherently requires an additional private method, per-stream execution Future, lifecycle or worker. A stores a closed flag or EOF marker; B can use one existing terminal state to distinguish open, successful end and exceptional end (e.g. None = open, private EOF sentinel = successful end, exception instance = exceptional end). No separate outcome field in addition to a closed state, and no enqueueing of exceptions is required in this candidate. The iterator drains the deque then terminates or raises; producer admission, terminal transition and notification remain atomic, without holding the lock across await/yield. A removes the error argument, its validation and the exceptional-terminal branch; it eliminates zero public methods and need not eliminate any field or private method relative to this B candidate. Reserved Python iteration exceptions (StopIteration and StopAsyncIteration) and cancellation/BaseException boundary remain unresolved under the accepted contract; do not silently treat these as ordinary successful termination.

**A, paired finite producer/consumer using existing Future:** A producer method can call stream.end() in finally and let the original error escape. The existing Thread.run returns its execution Future. A common owner can drain the Stream, then await that producer Future to rethrow, and cancel/join the producer in cleanup if the consumer fails or abandons. This works only if the execution actually begins, the producer always ends the Stream exactly once, and the common owner observes the Future. Failure or withdrawal before producer invocation requires the owner to handle completion too. Waiting on await_all alone can deadlock if a failed producer leaves a reader waiting. await_first(cancel_others=True) cancels on normal completion too and may truncate buffered values. An independent consumer's plain async for cannot see the original failure from a pure Stream without additional association with the producer Future, or an outer iterator/supervisor that restores that behavior. A may satisfy a revised contract where failure at the common owner is sufficient, but is not equivalent to Decisions 17/20/21.

**B, same producer/consumer:** When the source owns terminal production, catch at its boundary, call stream.end(error), then re-raise at that boundary if the execution's own failure must remain visible; normal completion calls end(). A consumer needs no knowledge of the producer Future to observe its failure through async for. Existing owner cancellation/join remains necessary in both variants; B does not automatically discover producer failure, nor replace actual execution ownership. Avoid blindly catching errors arising from end itself, and do not call end twice.

**Method-level impact (incremental A versus B, not the full streaming migration):**
- Stream.__init__, __call__, __aiter__, end: same count, A simplifies one signature and a few terminal-path operations; B needs no extra state field over the required closed-state representation, no extra method or worker.
- Existing Future.get_result/aget_result, Thread.run, await_first/await_all, Future.acancel, Lifecycle._run: no changes required for an already supervised pair; A depends on the owner actually observing producer failure, draining/cancelling in the right order and observing cleanup. Do not add failure semantics to await_all/await_first without a separate decision.
- Source read in consumer iterator and checked Tracker invocation: both variants can raise directly. No forwarding needed. Process._capture/_complete already own capture errors, process kill and reader Future outcomes; persisted Log readers are independent and must not be terminated simply because the process fails.
- FileManager._watch/_add_paths/_remove_paths, DataManager.receive_updates and eventual registration/retirement path: shared native watcher failures currently do not reach all affected observations. Both variants need to identify affected active Resources and a failure policy. B can finish the affected channels with the original exception at that source boundary; A requires additionally correlating each affected consumer with an execution/Future and supervising/cancelling or exposing that Future's failure. An observed resource may depend on several watchers and a watcher on several resources; a single source Future is not generally the Stream lifetime. Avoid adding registry, worker per observation, or propagating unrelated writer transaction errors. View._update currently catches individual load failures and continues; preserve policy, not every source exception is terminal for an observation.
- HTTP Protocol._read_stream/_release_stream and _invoke_operation: direct response errors propagate locally; observed SSE already stores one read Future per target but logs/rethrows without confirmed per-target failure retirement or browser notification. Both need protocol-specific behavior on failure; A adds requirement to correlate producer failure with that reader if separately executing. Do not cancel entire shared SSE connection to retire one target. MCP Protocol._subscribe/_release_resources and publication paths: preserve initial invocation rollback and URI-specific membership; planned consumer Future not present yet, remote subscription not implemented. A requires supervision/association with the producing execution for each affected URI, B carries failure through the observation iterator; network notification behavior remains separate in both. The future URI migration remains deferred.
- Current Face service __aiter__ directly produces text-timeline vectors; input failure belongs to its input call, so neither variant needs an error bridge there. Future audio inference with separate producer/consumer may use an existing owner with the paired-Future arrangement; no current production audio pipeline proof.

**Complexity conclusion:** At the channel boundary A saves one optional parameter, error validation and one exceptional terminal branch; it saves no public/private methods, required state slots or workers in the minimal candidate. At independently executing boundaries, B needs explicit publication of a terminal error and ordinary consumer iteration; A needs explicit error observation at a separate owner or wrapper and termination coordination, and does not preserve the approved consumer-visible error without such association. The shared watcher is a concrete counterexample to assuming common execution ownership. Network-visible failure semantics and watcher failure classification are required in either alternative and must not be counted exclusively against A. No exact whole-repository line delta can honestly be computed before the source/observation API and producer/consumer execution topology are approved. Recommended retain end(error=None), remove any proposed duplicate outcome/closed state and unnecessary private enqueue method, and use existing Future propagation directly wherever producer and consumer share execution. This is not an accepted decision; Decisions 17–21 remain unchanged, no production code changed and no native runtime test or benchmark was run.

22. **Idempotent Stream completion (2026-12-25, Decisions).** Owner explicitly revised the strict repeated-end rule: a subsequent `end()` is ignored once the stream is no longer running. The first successful `end(error=None)` determines the terminal result; later calls return None without replacing the error or changing state. The owner confirmed the separate internal fields `_is_streaming` (initially True) and `_error` (initially None), with the flag name explicitly confirmed. The first successful end stores the error, sets `_is_streaming` to False and wakes the reader. The queue contains only data; no EOF or error marker and no `_outcome` field are needed. This revises the internal EOF-token representation of Decision 13. Completion and data admission remain atomic. Writing after completion still raises RuntimeError. This supersedes only the repeated-end portions of Decisions 18 and 20. All other accepted delivery and iteration contracts remain unchanged. No production implementation authorized.

23. **Lightweight exception propagation (2026-12-25, Voice Decisions).** Following confirmation that Stream is passive and does not inherit Lifecycle or own a lifetime Future, the owner accepted the proposed simple exception policy: `end(error=None)` accepts an instance of BaseException (including asyncio.CancelledError) or None, except StopIteration and StopAsyncIteration, including their subclasses, which are reserved for Python iteration and would not preserve transparent propagation. Invalid arguments on the first completion raise TypeError without closing the stream. Subsequent end calls are ignored as in Decision 22. After draining admitted data, the iterator raises the original accepted exception without classification, conversion, or a separate error-handling mechanism. No production implementation authorized.

24. **Single-context lightweight Stream (2026-12-25, Decisions).** Owner explicitly rejected locks and Futures in Stream after the discussion of single-thread delivery: "Yes, no lock, no futures, Geez! :)". Stream is a passive, single-purpose channel; no Stream-owned execution context, lock or explicit Future. Keep admission, completion and consumption in one execution context. Preserve synchronous nonblocking publication, FIFO, asynchronous waiting without polling, completion wakeup and consumer-scoped ownership. Current FileManager._start_loop creates a separate native watcher thread and _watch calls receive_updates directly; same-context delivery is not yet guaranteed by the existing implementation. Investigate how existing source and execution boundaries can satisfy this requirement without adding redundant mechanisms or losing performance. No replacement waiting primitive, source delivery adapter or production implementation approved.

25. **File remains File; Stream changes meaning (2026-12-25, Decisions).** Owner rejected renaming the existing file-backed Stream to AppendFile and explicitly directed that Stream be completely redefined as the agreed passive data channel. File remains the storage carrier and migrates to using the new Stream. Do not retain a parallel append-file class or old Stream compatibility alias. Log and physical file operations must retain their required capabilities at their natural storage owners. Current File.write replaces content while old Stream.write appends; the Streams plugin currently resolves .stream to Stream and .log to Log, and Log inherits Stream. Their necessary API and integration changes remain to be specified and approved before merging a coherent production change. Owner requests separate merged PRs for successive implementation stages. No claim of a completed migration or merge.

26. **Textual Log and File range/append API (2026-12-25, Decisions).** Owner explicitly approved textual Log, then approved the remaining presented changes and requested faster completion. Log inherits File, reads UTF-8 text through File.read(), splits textual newline/tab delimiters, and writes timestamped JSON records as text through File.write(record, append=True). File.read(binary=False, position=None, length=None) extends the existing signature for range reads; File.write(data, append=False) retains replacement by default and permits append. Preserve required UTF-8 encoding, filtering, timestamp selection, incomplete-line exclusion, validation, filesystem safety, cache consistency, independent readers and performance. The previously presented four-method Stream uses a deque and native asyncio.Event within one event loop, with the already accepted error/iteration validation; no custom Lock, Future, Thread or Lifecycle. No new storage class. The owner requests separate completed merged PRs for successive stages. This records the shown contracts, not approval of unpresented API changes or evidence of an implementation.

Record subsequent acceptances here and update the corresponding question status. Do not record recommendations as acceptances.

### Roadmap

Owner approved the four-stage implementation Roadmap on 2026-12-25. See [progress.streaming.md](progress.streaming.md) and [findings.streaming.md](findings.streaming.md).
