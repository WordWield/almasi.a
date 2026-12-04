# Architecture: Process

`a.Process(name, command, cwd=None, env=None, redact=None)` owns one local OS child.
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
with replacement for invalid bytes. Without redaction, each decoded chunk is a timestamped Log record.
State snapshots are replaced atomically and report running, exited or failed,
with returncode None while running and an integer afterward.

start launches once; stop(sig=SIGTERM) sends a signal to the child.
wait(timeout=None) waits for exit, drained pipes and final state publication;
it raises TimeoutExpired on timeout or RuntimeError on capture failure.
stdin is the native binary pipe; close it to send EOF. Observers retain the
Resource returned from file.subscribe(callback) and unsubscribe from that object.
Files remain after the child and its Process instance are gone.

## Output redaction

`redact: re.Pattern[str] | None = None` is an optional compiled text regular
expression. Invalid types (including bytes patterns) raise TypeError before
launch. When set, Process replaces each match with the literal
`[REDACTED]` before writing either stdout or stderr to native Log resources.

```python
import re

from almasi import a

process = a.Process('provider', command, env=env, redact=re.compile(re.escape(secret)))
process.start()
```

The caller owns the pattern and credential delivery. Use `re.escape` for
literal credentials. Keep secrets out of command arguments and other
diagnostics; redaction applies only to captured stdout and stderr, not the
child's own files, environment, command arguments or exceptions.

Matching is per LF-delimited line, excluding the LF; the final unterminated
line is masked at EOF. Complete lines are published immediately, while
incomplete lines are held in memory to avoid disclosing a partial match
across arbitrary pipe reads or UTF-8 byte boundaries. Consequently, a child
that emits long lines without LF may delay publication and use memory
proportional to line length. Patterns spanning multiple lines or both pipes
are not supported. Without a pattern, capture retains its existing chunk
behavior and does not buffer lines.
