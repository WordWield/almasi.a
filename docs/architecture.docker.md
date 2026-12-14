# Architecture: Docker

The Core Singleton `a.services.Docker` delegates physical container identity,
lifecycle and state to Docker Engine. It owns no application identity,
authorization, repository policy, container registry or log-reading API. No initializer or running Engine is needed to import Core or
resolve the service. A native SDK connection is opened for each operation
and closed before returning; blocking requests execute on a Core Thread.
The installed Docker SDK uses its native environment configuration
(DOCKER_HOST and TLS settings). Access to an
Engine is privileged. Never expose this service directly to untrusted callers.

## API

All seven methods are asynchronous. Container names or IDs are strings.

- `create(name, image, **options) -> str`: create, not start, and return the
  Docker container ID. Image must already be available to the Engine;
  image pull/build is a deployment responsibility. Options are those of
  Docker SDK ContainerCollection.create (command, environment, volumes,
  mounts, labels, network, init, user, tty, etc.). Use non-auto-removing
  containers to retain state after exit. The caller selects permissions and mounts.
- `start(name) -> None`: start the selected container using native Docker.
- `stop(name) -> None`: request native graceful stop and wait for the daemon's
  response, using its/SDK's default stop timeout. Docker may subsequently
  kill a process that does not exit. No application readiness guarantee.
- `delete(name) -> None`: native remove, force=False and v=False; does not
  stop a running container or delete its attached volumes.
- `get(name) -> dict | None`: fresh Docker inspect dictionary, None on
  native NotFound. Includes sensitive native configuration such as Env;
  callers must expose only authorized fields.
- `list(labels=None) -> list[dict]`: inspect snapshots of running and stopped
  containers; optional label selector is a key/value dict, list of Docker
  label expressions, or a single expression.
- `get_state(name) -> dict | None`: the exact inspect State dictionary
  (Status, Running, ExitCode, etc.); None when missing.
All other native SDK and transport errors propagate, including missing
containers for mutations. Operations do not retry or
pretend that a timed-out remote operation had no effects. The local
worker is stopped when the call completes; a cancelled wait does not
cancel an already-issued Docker request at the Engine.

```python
from almasi import a

async def inspect_container(name):
	return await a.services.Docker.get_state(name)
```

With an existing image, e.g. python:3.11-slim:

```python
docker = a.services.Docker
identifier = await docker.create('example', 'python:3.11-slim',
	command=['python', '-u', '-c', 'print("hello")'])
await docker.start(identifier)
# Inspect state after the process has exited.
await docker.get_state(identifier)
await docker.delete(identifier)
```

Process output and log reading remain the responsibility of the application
and the existing a.Process and a.Log contracts. This service has no dependency
on any application library or its logging architecture.

## Validation

The native TestDocker identity check runs without an Engine. The real
integration is opt-in with ALMASI_TEST_DOCKER=1, using the same native Tester
and a job-owned Docker Engine. It verifies real container lifecycle, label
selection, stopped state, native TTY options and an actual Almasi application
launching a child Process in Docker. Existing native Process and Log behavior
is unchanged. Application deployment and credential policy are out of scope.
