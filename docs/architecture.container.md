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
  before creating a new instance. The handle represents one acquired instance;
  create a new handle for a new execution. Native automatic removal is
  incompatible with guaranteed volume preservation. Both start and get reject
  existing native instances configured for automatic removal with ValueError.
- `await container.stop() -> None`: stop and remove the selected native
  instance by its ID, not by its reusable name. Preserve volumes and bind
  mounts; do not remove the image. No operation on an absent instance.
- `await Container.get(name: str) -> Container | None`: inspect the Engine
  and return a handle only for a currently running native container.
- `container.processes: dict[str, a.Process]`: resolve the Process class in
  the selected container's running supervising interpreter and expose a live
  reference to its existing named Process dictionary. References must address
  the original execution, not copied data or newly constructed local Process
  instances. No PID filtering, second registry or environment metadata is
  needed in the single-supervisor scope. **Not implemented:** Core currently
  has no cross-interpreter object reference facility. The local class alias
  was removed because it exposed the caller's registry rather than the owner.

```python
from almasi import a

container = a.Container('example', 'python:3.11-slim',
	command=['python', '-c', 'import time; time.sleep(60)'])
await container.start()
try:
	assert (await a.Container.get('example')).id == container.id
finally:
	await container.stop()
```

Container replaces the former `a.services.Docker` service; that service is
removed. Docker SDK requests run on a Core Thread with one short-lived SDK
connection per operation. The SDK uses its native DOCKER_HOST and TLS
configuration. Non-NotFound SDK and transport errors propagate; cancellation
of a wait cannot retract an issued Engine request. Engine access is privileged. No Docker socket is exposed to containers. No container registry or transport is introduced.
Direct external Docker lifecycle operations and
concurrent independent supervisors for the same name are outside this
initial lifecycle contract. Application readiness remains application-owned.

## Verification

The native Tester checks namespace resolution without an Engine and real
Docker integration when ALMASI_TEST_DOCKER=1. It verifies acquisition,
stop/removal, distinct replacement identity, stale-handle isolation and
external data preservation, rejection of auto-removing native instances,
and a real Almasi application retaining its native Process logging contract.
