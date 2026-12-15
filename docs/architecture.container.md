# Architecture: Container

Container is an entity (`a.Module`), not a singleton service. It is
resolved as `a.Container` from `root/container.py`.

## Owner-approved API

- `Container(name: str, image: str, **options)`: describe a Docker environment;
  no Engine access or creation in the constructor. The image must exist.
  Options use the existing Docker creation contract.
- `name: str`: logical container name.
- `id: str | None`: native instance identity, absent until acquisition.
  A stopped handle retains its identity and cannot affect a replacement.
- `await container.start() -> None`: acquire the running instance by name,
  or create and start one when absent. A stopped native leftover is removed
  before creating a new instance. The handle represents one acquired instance;
  create a new handle for a new execution. Native automatic removal is
  incompatible with guaranteed volume preservation.
- `await container.stop() -> None`: stop and remove the selected native
  instance by its ID, not by its reusable name. Preserve volumes and bind
  mounts; do not remove the image. No operation on an absent instance.
- `await Container.get(name: str) -> Container | None`: inspect the Engine
  and return a handle only for a currently running native container.
- `container.processes -> dict[str, a.Process]`: dynamic references to
  live managed processes, not a Docker process table or copied metadata.
  **Approved, not implemented in this revision.** Cross-process access to
  existing Python instances is not available in Core. No placeholder
  collection is exposed.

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

The initial entity implementation delegates to the existing, unchanged
`a.services.Docker` public contract. Removal or migration of that contract
and of its consumers requires separate explicit approval. Engine access is
privileged. No Docker socket is exposed to containers. No new registry or
transport is introduced. Direct external Docker lifecycle operations and
concurrent independent supervisors for the same name are outside this
initial lifecycle contract. Application readiness remains application-owned.

## Verification

The native Tester checks namespace resolution without an Engine and real
Docker integration when ALMASI_TEST_DOCKER=1. It verifies acquisition,
stop/removal, distinct replacement identity, stale-handle isolation and
external data preservation.
