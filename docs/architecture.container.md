# Architecture: Container

Container is an independent Docker execution entity (`a.Lifecycle`), not a singleton service. It is
resolved as `a.Container` from `root/container.py`.

## Owner-approved API

- `Container(name: str, image: str, **options)`: describe a Docker environment;
  no Engine access or creation in the constructor. The image must exist.
  Options are native Docker SDK creation options (command, environment, volumes,
  mounts, labels, network, init, user, tty, etc.).
- `name: str`: logical container name.
- `id: str | None`: native instance identity, absent until acquisition.
  A stopped handle retains its identity and cannot affect a replacement.
- `await container.start() -> a.Future`: acquire the running instance by name,
  or create and start one when absent. A stopped native leftover is removed
  before creating a new instance. When labels are supplied, every requested
  label must match the existing instance before acquisition or removal;
  a mismatch raises ValueError without modifying it. The handle represents one acquired instance;
  create a new handle for a new execution. Native automatic removal is
  incompatible with guaranteed volume preservation. Both start and get reject
  existing native instances configured for automatic removal with ValueError.
  Start on a handle returned by get validates that exact running generation.
  If Docker defines a healthcheck, start waits until it is healthy and rejects
  an unhealthy or changed execution. Without a healthcheck, native launch is
  readiness. The returned Lifetime Future observes termination of the acquired
  execution. Its dedicated daemon Thread is independent of the caller's root
  Lifetime; stopping Platform does not stop the Docker execution. Cancellation
  before admission leaves native recovery to Docker and the caller. A caller
  may bound the first await with its deployment deadline.
- `await container.stop() -> a.Future | None`: stop and remove the selected native
  instance by its ID, not by its reusable name. Preserve volumes and bind
  mounts; do not remove the image. No operation on an absent instance.
  The result is the Lifetime Future when this handle was started, otherwise None.
  Natural termination leaves the stopped native instance discoverable; explicit
  stop removes it, including a handle acquired by get without start.
- `await container.execute(cmd: str | list[str], **options) -> ExecResult`:
  execute inside the acquired instance by its immutable native ID, using
  Docker SDK's native exec_run. Options are the native keyword arguments
  (including environment, workdir, user, stdout, stderr, tty, demux and
  detach). No shell is inserted; pass a shell explicitly if required.
  The result is the SDK's ExecResult with exit_code and output (bytes by
  default; a pair of stdout/stderr bytes or None with demux=True).
  A nonzero exit code is a result, not an exception. With detach=True the
  SDK does not wait for completion. stream=True and socket=True are rejected
  because this method owns and closes its SDK connection. Use an acquired,
  running instance; unacquired handles raise RuntimeError, absent instances
  raise Docker NotFound, and other Engine errors propagate. Never resolves
  an old handle by its name. Execution is privileged according to the
  caller's Docker access; do not pass untrusted commands.
- `await Container.get(name: str, *, labels=None) -> Container | None`:
  inspect the Engine and return a handle for any existing native instance,
  including a stopped instance. Return None only when absent. Optional labels
  are a dict of required key/value pairs or a list of keys with empty values,
  as in Docker creation options. Extra native labels are allowed; a mismatch
  raises ValueError before any mutation. No local container registry exists.

```python
from almasi import a

container = a.Container('example', 'python:3.11-slim',
	command=['python', '-c', 'import time; time.sleep(60)'])
await container.start()
try:
	assert (await a.Container.get('example')).id == container.id
	result = await container.execute(['python', '-c', 'print("hello")'])
	assert result.exit_code == 0 and result.output == b'hello\\n'
finally:
	await container.stop()
```

Container replaces the former `a.services.Docker` service; that service is
removed. Lifecycle's dedicated daemon Thread executes its own Docker SDK
requests directly; independent get, execute and stop operations use a Core
worker when needed. SDK connections are short-lived. The SDK uses its native DOCKER_HOST and TLS
configuration. Non-NotFound SDK and transport errors propagate; cancellation
of a wait cannot retract an issued Engine request. Engine access is privileged. No Docker socket is exposed to containers. No new registry or
transport is introduced. Direct external Docker lifecycle operations and
concurrent independent supervisors for the same name are outside this
initial lifecycle contract. Application readiness is expressed by its native Docker healthcheck and awaited by Container.

## Verification

The native Tester checks namespace resolution without an Engine and real
Docker integration when ALMASI_TEST_DOCKER=1. It verifies acquisition,
stop/removal, distinct replacement identity, stale-handle isolation and
external data preservation, rejection of auto-removing native instances,
execution in the acquired instance with native options, nonzero exit status,
separated output, rejected unowned streams and stale handle rejection, and
a real Almasi application retaining its native Process logging contract.
