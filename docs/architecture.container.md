# Native Docker resources

Core owns generic Image and Container independently of App, Git and Loader.

## Image

`await a.Image.get(reference)` returns the local native image ID or None on ImageNotFound; it never pulls.
`await a.Image.pull(reference, **options)` explicitly pulls one image, accepting native SDK pull options except all_tags=True.
`await a.Image.build(path, **options)` builds a local context directory using native SDK build options.
Both return the immutable native image ID.
`await a.Image.destroy(image)` removes the saved image by native ID without force or container manipulation; native errors propagate.
No instances, registry, consumer bookkeeping or cache are introduced.

## Container

```python
from almasi import a

image = await a.Image.get('python:3.11-slim')
if image is None:
    image = await a.Image.pull('python:3.11-slim')

container = a.Container('example', image, command=['python', '-c', 'print(1)'])
await container.create()
lifetime_future = await container.start()
await lifetime_future
await container.destroy()
```

Container inherits PersistentLifecycle unchanged. The constructor describes native creation options and a local image ID without I/O. Creation uses Docker Engine's native create operation without acquisition, source transfer, dependency installation or runtime preparation. A missing image is an error. Activation and readiness preserve native identity, labels, generation and external-volume safety; stop and destroy remain separate. The existing name, id, get, execute, tail, add_network and remove_network contracts are preserved. All operations require a reachable Docker Engine; normal Core imports do not contact it. Docker SDK is a Core dependency. A discovered running native instance may be stopped without a locally observed lifetime.


### API contracts and operational boundaries

- `a.Container(name, image, **options)` describes a native container with an already acquired local image ID. Native creation options include command, environment, volumes, mounts, labels, network, init, user and tty. The constructor performs no Engine I/O.
- `name` is the logical native name; `id` is the immutable acquired native ID or None before acquisition.
- `await a.Container.get(name, labels=...)` accepts an exact native name or native ID. It returns a handle to an existing instance, including a stopped one, or None only when absent. Required labels may be a dict of key/value pairs or a list of keys with empty values. Extra native labels are allowed; mismatch raises ValueError. A running handle captures the native StartedAt generation and never follows a replacement by name. After a genuine competing create conflict, `await a.Container.get(id, labels=..., timeout=seconds)` waits for that exact full 64-character native ID to become visible, returning None on expiry. Without timeout the lookup remains immediate. Required labels and exact identity are verified; acquisition never starts, creates, or removes a container.
- `await container.create()` provisions without activation. A genuine duplicate-name conflict raises FileExistsError with its original Docker APIError as cause; unrelated errors propagate. AutoRemove and repeated creation on an acquired handle are rejected. A missing image is not pulled implicitly.
- `await container.start()` awaits native running and, when the container environment contains `ALMASI_READY_FIFO`, application Lifecycle readiness through that private Linux FIFO. The path must be in a trusted container-local runtime directory; the application opens it for writing after successful startup and keeps the descriptor open for its lifetime. Container creates the FIFO with native mkfifo if necessary, then uses bounded GNU timeout/dd (count=0, nofollow) through one-shot native exec and verifies the same StartedAt generation afterwards. No Python reader or source string is launched. A caller cancellation leaves the admitted Lifecycle running; stopping the Lifecycle closes the local observation and releases the native container, which terminates its reader. If the Engine connection fails, the remote reader has its own finite deadline. The configured image must provide mkfifo, test, timeout and dd with GNU nofollow support. No data is exchanged. Without FIFO opt-in, running is sufficient. Docker health status is not a readiness or lifetime input, even if the image defines a healthcheck. Concurrent callers of one handle receive the same Lifetime Future. Independent handles acquire the exact instance through Engine, not a registry. Cancelling a caller's observation does not cancel execution; FIFO acquisition itself has a 180-second deadline, whose failure releases the acquired execution through Lifecycle. Native die/destroy events observe lifetime, and native create events support exact-ID acquisition. Subscription headers are bounded by the SDK request timeout or remaining acquisition deadline; after headers the stream may remain idle indefinitely. Cancellation closes the stream before its worker retires. Neither application protocols nor logs participate in readiness.
- `await container.stop()` retains the native resource and returns its local Lifetime Future, or None for a discovered handle without a local lifetime. `await container.destroy()` stops and removes the acquired instance without deleting volumes or images. Release failures propagate.
- `await container.execute(cmd, **options)` returns Docker SDK ExecResult (exit_code and output). The command is a string or argument list; no shell is inserted. Native options include environment, workdir, user, stdout, stderr, tty, demux and detach. Nonzero exit code is a result. stream=True and socket=True are rejected because the method closes its connection. Unacquired handles raise RuntimeError; missing native instances raise NotFound.
- `container.tail(*streams)` is an async generator of combined native bytes. Pass stdout, stderr, both, or no arguments for both. Close the generator on early exit, for example with contextlib.aclosing. Observation does not change the lifetime; idle cancellation closes the native connection before worker retirement. SSH cancellation is not guaranteed.
- `await container.add_network(network)` and `await container.remove_network(network)` change membership of the acquired native ID in an existing network by name or ID, without restarting it or creating/deleting networks. Sequential completed operations are idempotent. A concurrent duplicate endpoint is accepted only after verifying actual membership in the intended native network. Opposing topology changes belong to the deployment owner.

Native SDK errors propagate unless an explicitly documented absence/conflict applies. Docker Engine access is privileged; never expose these operations or its socket to ordinary Projects. CLI owns deployment topology, source/runtime preparation and scoped credentials. Project and Petal durable mounts remain independent of native container lifetimes.

No Docker-specific specialization is needed: the inherited Core components are sufficient once consumers explicitly acquire images and own their application startup. The existing almasi.docker Container must be removed only after consumers and CI are migrated.
