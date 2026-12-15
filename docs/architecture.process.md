# Architecture: Process

`a.Process(name, command, cwd=None, env=None, filter_log=None)` owns one local OS child.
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

## Current process and threads

`a.Process.get_current() -> a.Process` adopts the calling OS process and
returns the same local handle on repeated calls, including calls from other
threads. It requires no active Almasi application and starts no process.
The current handle is for discovery only: it has no child command, child
pipes or supervisor state. Use the existing child lifecycle API only on
handles constructed to launch a child. Its implementation is unchanged.

`process.threads -> dict[int, a.Thread]` returns a fresh local snapshot of
live managed or explicitly adopted native threads, including the main
thread and threads undergoing shutdown. Keys identify an execution instance
within this process and are never reassigned during its lifetime. Values
are the existing canonical Thread references, not copies. Unstarted and
retired workers are excluded. Unadopted native threads are excluded.
Mutating a returned dictionary does not alter membership. Membership can
change immediately after observation. For other process handles the property
raises NotImplementedError until interprocess discovery is implemented.

```python
process = a.Process.get_current()
threads = process.threads
assert a.Thread.get_main() in threads.values()
```
