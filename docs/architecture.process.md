# Architecture: Process

`a.Process(name, command, cwd=None, env=None, filter_log=None, stop_signal=signal.SIGTERM, stop_timeout=30)`
owns one local OS child and inherits the native asynchronous Lifecycle.
Name is one directory component; an active application and a serving Thread or
asyncio event loop are required. One Process instance launches at most one
successfully acquired child. The constructor does not acquire resources.
`stop_signal` is a valid native signal; `stop_timeout` is a finite nonnegative
number of seconds. Start returns the Lifetime Future after acquisition.
Stop cancels the lifetime, delivers the configured signal, escalates to
SIGKILL after the grace period and waits without a second deadline for actual
exit, pipe draining, and final history publication. Observation timeouts
do not cancel or complete an operation. Natural exit is SUCCEEDED even
with a nonzero OS exit code; explicit stop is CANCELLED; genuine acquisition,
capture or release failures propagate. The native exit code is stored in state.
`send_signal(sig)` delivers a native signal without waiting or cancelling the
lifetime. It is a no-op before acquisition. Stop before start returns None;
repeated stop returns the same terminal handle. No compatibility wait method.

```python
from almasi import a

process = a.Process('example', ['python', '-c', 'print("hello")'])
lifetime_future = await process.start()
await lifetime_future.aget_result(timeout=10)
assert process.state.load()['returncode'] == 0
assert ''.join(text for _, text in process.stdout.read()) == 'hello\n'
```

The application owns history at `root/processes/<name>/<pid>/`. The directory
contains stdout.log, stderr.log and state.json. Existing output is not
truncated. The active application's processes directory is removed on the
next application startup (main extend). Do not place source or durable data
under that reserved directory. A single active supervisor owns each application
root. Before acquisition stdin, stdout, stderr and state are None. After
acquisition stdin is the native binary pipe (close it to send EOF), stdout and
stderr are Log files, and state is an ordinary JSON File. The resources retain
their identity and files survive termination. State snapshots are atomic:
running, exited or failed; returncode is None while running and the native
integer afterward. Observers retain the Resource from file.subscribe(callback)
and unsubscribe from that object.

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
lifetime_future = await process.start()
```

## Filesystem instance registry

One per-user directory, `~/.almasi/processes/`, contains one native Unix
stream socket per live named Process, `<name>.<pid>.sock`. The PID is
that of the managed native child, not the interpreter owning the socket. The directory must belong to the current user and have no group or
other permissions. The OS limits Unix socket pathname length. Linux/macOS
are the supported registry platforms. No JSON, persistent in-memory
registry, extra lock file or background manager is used.

Lifecycle acquires a directory flock, cleans stale entries and checks the
name before launching the child. `__register__()` publishes its actual PID
under the same lock before readiness. The lock serializes admission and
withdrawal across interpreters. Names are
unique across the user's registry, replacing the previous same-name
replacement rule. A conflict raises RuntimeError without starting a child.
`__unregister__()` withdraws the address in the Lifecycle stop path, including
startup rollback. `__cleanup__()` runs on every registration, examines native
process identities and removes only socket entries with absent, zombie or
demonstrably newer native PIDs. Retirement verifies the published filesystem
identity before unlinking, so an old owner cannot remove a replacement. The file birth time (mtime on platforms
without birth time) bounds the native child's start time. Native ps elapsed
times have second resolution; cleanup conservatively retains ambiguous
same-second PID reuse. This comparison assumes no discontinuous wall-clock
change between file creation and cleanup. Connection refusal is not used
to infer death, since a full macOS accept queue can refuse connections.

A dead socket owner with a surviving native child is not yet retired by
PID cleanup alone; parent-death supervision is deliberately deferred.

## Connected lookup

`a.Process[name]` and `a.Process[pid]` return an instance of the existing
Process class addressing an active execution, or None if not found.
The returned Python object is a connected handle, not a copy of the remote
interpreter's Python object. Lookup runs cleanup before discovery and
retains the accepted Unix stream connection as the execution identity;
operations never reconnect by name or PID. The lookup works without an
active application in the calling interpreter. A discovered execution
cannot be started again.

Existing stdout/stderr/state carriers are bound to the actual native history
files. Explicit signal and stop commands are sent on the retained connection.
A stop reply follows actual Lifecycle retirement; repeated stop returns
the same locally reflected terminal Future. A closed or broken owner
connection cannot address a replacement. The listener is released by
Lifecycle, while independent accepted request executions can report the
terminal outcome after release. JSON is data only, not executable objects.

This draft implements discovery and process-level control, not arbitrary
Python function dispatch or remote stdin. Detached ownership, daemon startup,
View integration and parent-death supervision remain to be completed.
