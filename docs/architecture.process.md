# Architecture: Process

`a.Process` is an ordinary instance, not a Module, Singleton or Resource.
Each instance owns one local OS child. Hub owns the collection and restart
policy, not pipe capture or the child's lifecycle.

```python
from almasi import a
import sys

process = a.Process([sys.executable, '-c', 'print("hello")'])
process.stdout.subscribe(print)
process.start()
assert process.wait(timeout=10) == 0
assert process.stdout.read() == b'hello\n'
process.stdout.unsubscribe()
```

## Public API

- `Process(command, cwd=None, env=None, max_bytes=None)`: a subprocess command
  (executable string or sequence of argument strings), optional working
  directory, environment mapping replacing the inherited environment when
  supplied, and optional byte retention limit per output stream. Shell
  expansion is not performed.
- `start() -> None`: launch once; OS launch errors propagate and leave the
  instance unstarted. A successful launch cannot be repeated. On POSIX,
  each child starts in its own session, so terminal Ctrl+C reaches its
  supervisor rather than interrupting the child independently.
- `stop(sig=signal.SIGTERM) -> None`: send the selected OS signal to the
  direct child, without waiting. No effect before launch or after exit.
  The default remains SIGTERM; a supervisor of Python children can select
  `signal.SIGINT` to request their ordinary interrupt shutdown. Signal
  support is platform-dependent. The child owns its cleanup; this method
  cannot guarantee it. A child can ignore a signal, so callers must use
  an appropriate timeout when waiting. Descendants are not signaled.
- `wait(timeout=None) -> int`: block until the child exits, both output pipes
  have drained and the final state file has been published. Timeout raises
  subprocess.TimeoutExpired. A capture or state-publication error is
  raised as RuntimeError with its original cause. Call after start returns,
  outside the process reader/monitor threads; avoid blocking observation callbacks. A descendant retaining an inherited output pipe may
  postpone EOF even after the direct child exits.
- `stdin`: the native unbuffered binary subprocess pipe, available after
  launch. `write(data)` returns the number of bytes accepted; callers must
  handle partial writes and broken pipes. `close()` sends EOF.
- `stdout`, `stderr`: stable `a.Log` instances (Stream subclasses). Read and
  subscribe before or after launch. Only the process producer writes or
  closes them. History remains readable after completion. Use ordinary byte
  reads or `read(since=timestamp)` for timestamped UTF-8 text chunks; explicit
  `since=None` selects all retained entries. See [Resources](architecture.resources.md).
- `state`: stable `a.File` backed by a temporary JSON file containing a mapping with
  `status` ('created', 'running', 'exited', or 'failed') and `returncode`
  (None before exit, integer afterward). A nonzero child exit is still
  'exited'; 'failed' indicates output capture or cleanup failure.
  Only Process writes state; consumers treat the returned value as read-only.
  `state.read()` reads the current complete snapshot. To observe it, subscribe an ordinary `a.Resource({state.get_path()})`
  or use `state.subscribe(callback)` which returns that Resource. Unsubscribe
  through the returned Resource. The file remains until Process is released.

Each output pipe is drained independently, regardless of subscriptions.
State snapshots are published by replacing the file in its private temporary
directory; readers never see partially serialized JSON. FileManager observes
the stable path. Notifications are asynchronous change hints and may combine
successive transitions. An initial subscription reports the file identity.
Wait ensures final state publication, not delivery of a watcher callback.
The common watcher startup gap applies. Output callbacks and state callbacks
are not executed by Process and their exceptions are not reported by wait.
Use explicit stop/wait to manage the lifetime of a launched child.
