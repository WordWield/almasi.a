# Architecture: Container

Container is an entity (`a.Module`), not a singleton service. It is
resolved as `a.Container` from `root/container.py`.

## Owner-approved API

- `Container(name: str, image: str, **options)`: describe a Docker environment;
  no Engine access or creation in the constructor. The image must exist.
  Options are native Docker SDK creation options (command, environment, volumes,
  mounts, labels, network, init, user, tty, etc.).
- `name: str`: logical container name.
- `id: str | None`: native instance identity, absent until acquisition.
  A stopped handle retains its identity and cannot affect a replacement.
- `await container.start() -> None`: acquire the running instance by name,
  or create and start one when absent. A stopped native leftover is removed
  before creating a new instance. When labels are supplied, every requested
  label must match the existing instance before acquisition or removal;
  a mismatch raises ValueError without modifying it. The handle represents one acquired instance;
  create a new handle for a new execution. Native automatic removal is
  incompatible with guaranteed volume preservation. Both start and get reject
  existing native instances configured for automatic removal with ValueError.
- `await container.stop() -> None`: stop and remove the selected native
  instance by its ID, not by its reusable name. Preserve volumes and bind
  mounts; do not remove the image. No operation on an absent instance.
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
- `container.processes -> dict[str, a.Process]`: snapshot of locally managed
  children in this immutable container ID, including launch reservations.
  Empty before acquisition; independent handles share the same collection.
- `container.register_process(name, proc) -> None`: reserve a name for an actual
  Process before launch; raises ValueError for an existing name and RuntimeError
  before acquisition. Process calls this as part of start, not application code.
- `container.unregister_process(name) -> None`: remove an existing registration
  on launch failure or actual exit; Process owns the matching lifecycle.
  Missing registration raises KeyError. Do not manually remove a live child.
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
removed. Docker SDK requests run on a Core Thread with one short-lived SDK
connection per operation. The SDK uses its native DOCKER_HOST and TLS
configuration. Non-NotFound SDK and transport errors propagate; cancellation
of a wait cannot retract an issued Engine request. Engine access is privileged. No Docker socket is exposed to containers. Managed process membership is kept once, by container ID. The private
Process control connection is separate from buffered execute; no RPC service
or external port is introduced. Direct external Docker lifecycle operations and
concurrent independent supervisors for the same name are outside this
initial lifecycle contract. Application readiness remains application-owned.

## Verification

The native Tester checks namespace resolution without an Engine and real
Docker integration when ALMASI_TEST_DOCKER=1. It verifies acquisition,
stop/removal, distinct replacement identity, stale-handle isolation and
external data preservation, rejection of auto-removing native instances,
execution in the acquired instance with native options, nonzero exit status,
separated output, rejected unowned streams and stale handle rejection, and
a real Almasi application retaining its native Process logging contract.
