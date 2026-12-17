# Constants

`a.Constants` is a native Singleton base for library configuration.
Declare one subclass in the library's ordinary filesystem namespace:

```python
from almasi import a

class Constants(a.Constants):
	OWNER = 'default'
```

The corresponding library namespace resolves the canonical instance, for
example `project.Constants`. Call `initialize(env_path: str) -> None`
once before consuming configuration. The caller supplies the explicit file
path; Core does not select a user, workspace or deployment.

For operation-specific configuration that must not initialize or modify any
singleton, use the class method `a.Constants.read(env_path: str) -> dict[str, str]`.
It returns a fresh dictionary of file entries only, without class defaults.
It can be called repeatedly before or after initialization, including through
a concrete subclass or its canonical instance. It reads the file on each
call and never publishes the returned values. `initialize()` uses this same
reader before applying values once.

```python
from almasi import a

values = a.Constants.read('/absolute/path/to/private.env')
```

Both operations enforce the same file and parser checks below. Callers that
restrict a file to an owned directory must also validate the parent path;
the reader does not provide a sandbox against concurrent path replacement.

The UTF-8 dotenv file must exist, be a regular file, not be a symbolic link
at its final path component, and grant no permissions to group or others
(e.g. mode 0600). Ordinary dotenv comments, quoting and empty strings are
supported. Keys must match `[A-Z][A-Z0-9_]*` and have assigned values.
Malformed entries are rejected, with the path and line number but without
including their contents. No environment interpolation, shell execution,
or modification of os.environ occurs. The last assignment to a repeated
key wins.

File values are strings and override class defaults on the concrete
singleton instance; additional uppercase keys become instance attributes.
Absent keys retain their declared defaults. The consumer defines required
keys, value types and domain validation. Class defaults and other concrete
singleton instances remain unchanged.

Initialization publishes values only after successful reading and validation.
Failure permits retry through the native Singleton contract. After success,
another initialization raises RuntimeError; no reload or per-user registry
exists. Initialize before concurrent use, as with other Core Singletons.
A concrete singleton is a single configuration per process; do not reuse it
for different users in one process. Configuration is not a security sandbox.

The generic configuration loader is the explicit initialization owner, not
an ordinary consumer of module-level dotenv settings. The dotenv parser is
used directly to reject malformed lines rather than silently skip them.
