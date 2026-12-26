# Architecture: Container

Container is an entity (`a.PersistentLifecycle`), not a singleton service. It is
resolved as `a.Container` from `root/container.py`.

## Owner-approved API

- `Container(name: str, image: str, **options)`: describe a Docker environment;
  no Engine access or creation in the constructor. The image must exist.
  Options are native Docker SDK creation options (command, environment, volumes,
  mounts, labels, network, init, user, tty, etc.).
- `name: str`: logical container name.
- `id: str | None`: native instance identity, absent until acquisition.
  A stopped handle retains its identity and cannot affect a replacement.
- `await container.create() -> None`: provision the native resource without starting it. Existing names, acquired handles and automatic removal are rejected.
- `await container.start() -> a.Future`: activate or acquire an existing native instance, validating its immutable ID or initial name and ownership labels. Never create or replace implicitly. Native readiness requires the configured Docker healthcheck to report healthy for the acquired generation; without a healthcheck, running is readiness. Consumers configure the healthcheck and bound their observation. Public routing remains independent. Repeated calls return the same Lifetime Future. A dedicated daemon Thread preserves independent execution; cancellation of a readiness observer alone does not stop Docker.
- `await container.stop() -> a.Future | None`: stop the acquired native instance, retain its identity, return its local Lifetime Future or None for a discovered handle. Natural termination leaves the resource discoverable. Failed release propagates.
- `await container.destroy() -> None`: stop then remove only the acquired native instance, preserving volumes, mounts and images. Never destroy after failed release.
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
  including a stopped instance. A handle discovered while running retains the selected native generation; if that generation exits before start, acquisition fails rather than reviving or following it. A handle discovered stopped can be explicitly activated. Return None only when absent. Optional labels
  are a dict of required key/value pairs or a list of keys with empty values,
  as in Docker creation options. Extra native labels are allowed; a mismatch
  raises ValueError before any mutation. No local container registry exists.

```python
from almasi import a

container = a.Container('example', 'python:3.11-slim',
	command=['python', '-c', 'import time; time.sleep(60)'])
await container.create()
await container.start()
try:
	assert (await a.Container.get('example')).id == container.id
	result = await container.execute(['python', '-c', 'print("hello")'])
	assert result.exit_code == 0 and result.output == b'hello\\n'
finally:
	await container.destroy()
```

Container replaces the former `a.services.Docker` service; that service is
removed. Docker SDK requests run on the dedicated Core Thread or a short-lived Core worker, with one SDK connection per operation. The SDK uses its native DOCKER_HOST and TLS
configuration. Non-NotFound SDK and transport errors propagate; cancellation
of a wait cannot retract an issued Engine request. Engine access is privileged. No Docker socket is exposed to containers. No new registry or
transport is introduced. Direct external Docker lifecycle operations and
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
