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
- `container.processes -> dict[str, a.Process]`: dynamic references to
  live managed processes, not a Docker process table or copied metadata.
  **Approved, not implemented in this revision.** Cross-process access to
  existing Python instances is not available in Core. The internal Process
  registry holds actual references in the launching interpreter. A single
  supervisor needs no PID filtering of its own registry, but a host Container
  cannot return references from another interpreter using Docker discovery.
  The local registry is not the remote collection. No placeholder is exposed.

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
of a wait cannot retract an issued Engine request. Engine access is privileged. No Docker socket is exposed to containers. No container registry or transport is introduced. Direct external Docker lifecycle operations and
concurrent independent supervisors for the same name are outside this
initial lifecycle contract. Application readiness remains application-owned.

## Verification

The native Tester checks namespace resolution without an Engine and real
Docker integration when ALMASI_TEST_DOCKER=1. It verifies acquisition,
stop/removal, distinct replacement identity, stale-handle isolation and
external data preservation, rejection of auto-removing native instances,
and a real Almasi application retaining its native Process logging contract.
