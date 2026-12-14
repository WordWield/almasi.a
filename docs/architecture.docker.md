# Architecture: Docker

The Core Singleton `a.services.Docker` delegates physical container identity,
lifecycle, state, and log storage to Docker Engine. It does not own Project
identity, authorization, repository policy, a container registry, or a second
copy of output. No initializer or running Engine is needed to import Core or
resolve the service. A native SDK connection is opened for each operation
and closed before returning; blocking requests execute on a Core Thread.
The installed Docker SDK uses its native environment configuration
(DOCKER_HOST, TLS settings and supported Docker contexts). Access to an
Engine is privileged. Never expose this service directly to untrusted callers.

## API

All nine methods are asynchronous. Container names or IDs are strings.

- `create(name, image, **options) -> str`: create, not start, and return the
  Docker container ID. Image must already be available to the Engine;
  image pull/build is a deployment responsibility. Options are those of
  Docker SDK ContainerCollection.create (command, environment, volumes,
  mounts, labels, network, init, user, log_config, etc.). TTY is refused
  because it combines output streams. Use non-auto-removing containers to
  retain state and logs after exit. The caller selects permissions and mounts.
- `start(name) -> None`: start the selected container using native Docker.
- `stop(name) -> None`: request native graceful stop and wait for the daemon's
  response, using its/SDK's default stop timeout. Docker may subsequently
  kill a process that does not exit. No Project readiness guarantee.
- `delete(name) -> None`: native remove, force=False and v=False; does not
  stop a running container or delete its attached volumes.
- `get(name) -> dict | None`: fresh Docker inspect dictionary, None on
  native NotFound. Includes sensitive native configuration such as Env;
  project-facing callers must project authorized fields.
- `list(labels=None) -> list[dict]`: inspect snapshots of running and stopped
  containers; optional label selector is a key/value dict, list of Docker
  label expressions, or a single expression.
- `get_state(name) -> dict | None`: the exact inspect State dictionary
  (Status, Running, ExitCode, etc.); None when missing.
- `get_stdout(name, since=None) -> list[tuple[float, str]]`
- `get_stderr(name, since=None) -> list[tuple[float, str]]`

The two log methods return retained Docker records as Unix seconds and text,
matching the data coordinates of a.Log.read. Docker supplies timestamps,
not the reading process. Since is inclusive, finite Unix seconds or None.
A coarse server-side lower bound and exact local comparison preserve
fractional selection. Invalid UTF-8 is replaced, as in a.Process. Docker
defines the recorded line boundaries, retention and available drivers;
these methods do not reconstruct bytes that Docker did not retain. TTY
containers cannot provide independent streams and are rejected. Use a
readable logging driver (for example json-file) and non-TTY output.
Snapshots remain available after stop until removal/retention expiry.
There is no live Resource subscription or host log copy.

All other native SDK and transport errors propagate, including missing
containers for mutations and log reads. Operations do not retry or
pretend that a timed-out remote operation had no effects. The local
worker is stopped when the call completes; a cancelled wait does not
cancel an already-issued Docker request at the Engine.

```python
from almasi import a

async def inspect_project(name):
	return await a.services.Docker.get_state(name)
```

With an existing image, e.g. python:3.11-slim:

```python
docker = a.services.Docker
identifier = await docker.create('example', 'python:3.11-slim',
	command=['python', '-u', '-c', 'print("hello")'])
await docker.start(identifier)
# Read state/logs after the process has exited.
await docker.get_stdout(identifier)
await docker.delete(identifier)
```

Petal subprocesses within a Project keep their existing a.Process
and a.Log resources. Docker captures only the container process's native
stdout/stderr; no Process or Log modifications are required.

## Validation

The native TestDocker identity check runs without an Engine. The real
integration is opt-in with ALMASI_TEST_DOCKER=1, using the same native Tester
and a job-owned Docker Engine. It verifies real container lifecycle, label
selection, stopped history, stdout/stderr separation, native timestamps,
fractional filtering and an actual Almasi application launching a child
Process in Docker. Full Project deployment and credential policy are not
part of this Core service.
