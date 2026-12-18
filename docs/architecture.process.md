# Architecture: Process

`a.Process(name, command, cwd=None, env=None, filter_log=None, container=None)` owns one child.
Without a container, execution is local. With an acquired running Container,
command, cwd and env refer to that container; env adds Docker exec variables,
not host CLI variables. The host requires the Docker CLI and matching Engine
configuration; the Linux image requires python, writable /tmp, Unix sockets,
and permission for PR_SET_PDEATHSIG. The private parent launches the actual
child and retains its identity until exit. A separate private control pipe
acknowledges readiness, delivers signals and returns the exact signed exit
status, including distinguishing explicit exit 143 from SIGTERM. No PID is
used for signaling. Data pipes remain separate; close stdin to send EOF.
If control disconnects, the parent kills and reaps the child. Linux parent
death protection applies to ordinary unprivileged children, not arbitrary
descendants or programs that change their parent-death setting. Failure to
obtain the exact status is a capture/transport failure, not an invented code.
Start may block for control readiness; stop writes a nonblocking signal
request. A full control pipe raises BlockingIOError rather than losing it.
Name is one directory component. An active application is required; Process
creates its directory at start using the native application mkdir operation:

`root/processes/<name>/<pid>/`

The directory contains stdout.log, stderr.log and state.json. Existing output
is not truncated. The active application's processes directory is removed
on the next application startup (main extend). Do not place source components
or durable data under that reserved directory. A single active supervisor
must own each application root; concurrent starts of the same application
would otherwise remove one another's history.

```python
process = a.Process('example', ['python', '-c', 'print("hello")'])
process.start()
assert process.wait(timeout=10) == 0
assert ''.join(text for _, text in process.stdout.read()) == 'hello\n'
```

Before start, stdin, stdout, stderr and state are unavailable. After start,
stdout and stderr are Log files; state is an ordinary JSON File.
The process captures both pipes independently, using incremental UTF-8 decoding
with replacement for invalid bytes. Without a filter each decoded chunk is a timestamped Log record.
State snapshots are replaced atomically and report running, exited or failed,
with returncode None while running and an integer afterward.

start launches once; stop(sig=SIGTERM) sends a signal to the child.
wait(timeout=None) waits for exit, drained pipes and final state publication;
it raises TimeoutExpired on timeout or RuntimeError on capture failure.
stdin is the native binary pipe; close it to send EOF. Observers retain the
Resource returned from file.subscribe(callback) and unsubscribe from that object.
Files remain after the child and its Process instance are gone.

## Filtering captured output

`filter_log: Callable[[str], str] | None = None` is assigned to both native Log
carriers before capture begins. A non-callable value raises TypeError before
launch. The callback runs once for each decoded LF-delimited line, including
the LF when present, and for the final unterminated line at EOF. It must
return a string. It may run concurrently for stdout and stderr in their
reader threads, so it must be synchronous, thread-safe and must not disclose
sensitive input in exceptions. Do not change the process logs' filters while
capture is active. A filter failure prevents the offending record from being
written and follows the existing Process capture-failure contract.

Incomplete lines remain in the native text reader until LF or EOF; long
lines can use memory proportional to their length. Secrets split between
lines or pipes are not covered by a line-local filter. Without a filter,
the original chunk-oriented capture remains unchanged. Filtering covers
only records captured by these Log carriers; it does not hide command
arguments, environment, other files or independent writers.

```python
from functools import partial
import re

from almasi import a

mask = partial(re.compile(re.escape(secret)).sub, '[REDACTED]')
process = a.Process('provider', command, env=env, filter_log=mask)
process.start()
```

## Interpreter-owned instance registry

The launching interpreter owns local children in `Process.processes: dict[str, a.Process]`.
Container children belong exclusively to their container's managed collection,
shared by all handles with the same immutable Docker ID. The same name is
allowed in different environments, but duplicate names in one environment
raise ValueError before launching. Registration reserves the name during
startup; failed startup rolls back the reservation. Actual child exit releases
it before output drain completes. Treat collections as read-only snapshots
(for containers) or read-only live dictionaries (for local Process).
Independent interpreters and unmanaged Docker exec invocations are not indexed.
