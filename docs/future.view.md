# File access and reactive filesystem Views

## Access contract

Import with `from almasi import a`. Core starts its FileManager on import; no
separate service initialization is required for these operations.

| Owner | Physical access | Format interpretation |
| --- | --- | --- |
| File | `read(binary=False, position=None, length=None)`, `write(data, binary=False, position=0, truncate=True)`, `append(data, binary=False)` | `load()`, `save(data)` |
| Directory | `read(name, binary=False)`, `write(name, data)` | `load(name)`, `save(name, value='')` |
| Library root | `read(name, binary=False)`, `write(name, data)` | `load(name)`, `save(name, value)` |

Names are exact filenames, not namespace aliases; destination names must be
single basenames. Physical reads default to UTF-8 text and return bytes with
binary=True. Physical writes accept str or bytes and replace the file content by default. File.append(data, binary=False) appends instead; File requires binary=True for bytes.
An unsupported extension can be physically written and read in the local
directory without a format plugin. Native path validation still applies.
Format operations use the registered plugin and propagate failures. JSON accepts
JSON values, including None; Text accepts strings; Bytes accepts bytes.
Python save is unsupported. File.load() without a loader returns None;
Directory.load() without a name returns that Directory.

Namespace attributes continue to return interpreted objects (or live
File/Log carriers for .stream/.log). Raw and semantic access do not imply a reactive namespace
attribute cache. Directory owns invalidation on native mutations.

File owns physical range reads and explicit append writes. Log specializes File for timestamped text records. Directory.load(name) returns the bytes of .stream files and the records of .log files; Directory.save(name, value) appends to these formats through their native carriers. Directory.read(name, binary=True) reads the physical bytes instead.

```python
from almasi import a

directory = a.mkdir('settings')
directory.save('options.json', {'enabled': True})
assert directory.load('options.json') == {'enabled': True}

file = directory.touch('options.json')
assert isinstance(file.read(), str)
assert isinstance(file.read(binary=True), bytes)
file.save({'enabled': False})
assert file.load() == {'enabled': False}
```

Tracker observes raw reads and semantic data loads, including cached data
namespace attributes, but not semantic Python loads. Raw Python source reads
are tracked. Use `a.services.Tracker.track_reads()` for scoped dependencies.

## View contract

- `directory.view(mask, on_change=None, recursive=False) -> a.View`: the required mask is a
  string glob matched against each winning physical basename in the selected depth,
  or a callable accepting one File or Directory carrier and returning bool.
  Selection happens before load; directory selection does not prune traversal.
  A glob such as `'*'` also selects directories, including empty ones.
- `directory.view_modules(module_type, on_change=None, recursive=False) -> a.ModuleView`:
  only Python files are loaded; the required type selects classes satisfying
  issubclass and singleton instances satisfying isinstance. Directories are
  never selected, even when their names end in .py. ModuleView is a View.
- Both default to immediate children only. Pass `recursive=True` to include
  nested namespace members. Both return populated, read-only mappings: `view[key]`,
  iteration over keys, len, membership, get(key, default=None), keys(), values()
  and items(). Keys are relative dot-separated names (directory basenames and
  file stems without extensions), e.g. `admin.users`. Directory owns native layer and plugin
  precedence. A mask selects the winner; it does not uncover shadowed files.
- Values are loaded through the carrier's load(): files yield interpreted
  values and directories yield themselves. A directory's revision uses physical
  path, device and inode; changes to its children alone do not change the
  directory entry. No independent Python lifecycle implementation belongs in View.

The optional callable receives `on_change(view, changes)`. The second argument
is a dict of relative keys to a.DataManager.ADDED, CHANGED or REMOVED.
Initial population is synchronous and does not invoke the callback.
Subsequent callbacks run after the mapping has been updated. A failed load
keeps the last successful value; a failed initial load is omitted. A hidden
file change does not notify. Replacing an override with the inherited winner
is CHANGED; disappearance of the effective object is REMOVED.

```python
from almasi import a

def report(view, changes):
	for key, change in changes.items():
		print(key, change, view.get(key))

directory = a.mkdir('settings')
settings = directory.view('*.json', report)
directory.save('options.json', {'enabled': True})
# Read settings['options'] after delivery of its ADDED notification.
```

For mixed topology and interpreted content, use a source predicate:

```python
def filter(item):
	return item.is_directory() or item.get_name() == 'config.json' or item.get_name().endswith('.py')

catalog = directory.view(filter, report, recursive=True)
```

The predicate receives the carrier, not its loaded value. Keep it short and
side-effect-free; use its public get_name(), get_path(), get_route(), get_lib()
and is_directory() operations. A nonselected directory can still contain
selected descendants in recursive mode. A file change is reported at its own key, not as a
change to the containing directory.

For module discovery, use an existing application base class in place of
a.Module: `controllers = directory.view_modules(a.Module, report, recursive=True)`.
Omit `recursive=True` when only direct children are needed. Nested changes do
not publish changes to a shallow projection unless its selected members change.
Underlying physical observation remains shared and may detect deeper events.

### Named filesystem sources

A View can extend or reduce its projection without creating another View,
Resource, Stream or observation thread.

- `view.add(item, name) -> a.Future` accepts an existing File or Directory
  carrier. A File contributes its interpreted value at `name`. A Directory
  contributes its selected contents under `name.`, preserving native
  inheritance. The existing mask, recursive depth and ModuleView value
  selection apply to every source. Adding the same name replaces that source.
- `view.remove(name) -> a.Future` removes the named source and all of its
  projected entries. An unknown name raises KeyError. The empty string names
  the initial unqualified directory; it can also be used to replace or remove
  that directory. Other names must be nonempty Python identifiers; a File
  requires a nonempty name. Invalid names raise ValueError and invalid carrier
  types raise TypeError.
- Named sources own their top-level key segment, shadowing the corresponding
  branch of the unnamed directory until removed. A removed source is not
  observed by this View unless another remaining source still needs its paths.
  Other consumers' observations are unaffected.
- Both operations submit the same update on the existing DataManager Thread.
  Await the returned Future, or use get_result() outside an event loop, before
  relying on the resulting mapping. On completion the catalog is updated
  and any applicable change callback has run; native watcher startup and retirement
  remain asynchronous. Failed source discovery preserves the prior source
  mapping. Existing per-value load failures retain the last valid value.
  Resource callback or consumer callback failures are not transactional.
- `a.View(None, mask, on_change=None, recursive=False)` starts with no
  sources. Its empty observation remains available for later additions.

```python
from almasi import a

# root and library_directory are existing a.Directory carriers.
view = root.view('*.json', recursive=True)
await view.add(library_directory, 'library')
# Read library entries using keys such as 'library.settings'.
await view.remove('library')
```

Keep a strong reference to the returned View for as long as the application
needs it. Resource observes the physical paths without retaining View. When
the View is collected, its subscription is released. There is no public
subscribe, unsubscribe or refresh operation on View. Avoid retaining a View
indirectly in long-lived callback state if it should be collected.

## Python source updates

Ordinary Python classes are replaced when the plugin loads a changed source.
Reloadable owns state-preserving replacement of live instances. Automatic
source observation and plugin loading share the same Reloadable update and
publication lock. Existing ordinary class references are not rewritten.
The current implementation detects Python revisions by modification time;
distinct revisions with identical times are not reliably distinguishable.

## Observation constraints

Native events are asynchronous and can be coalesced. Keep callbacks short:
do not block the FileManager thread. Use the mapping supplied to a callback
rather than expecting every write to generate an independent event.
There is no atomic read-to-subscription boundary; writes during watcher startup
can be missed. The underlying Resource contract and its concurrency and
watcher-failure limitations are described in [Resources](architecture.resources.md).
Each update publishes a new mapping. Iterators and the collections returned by
keys(), values() and items() retain the catalog version from their creation;
use items() to enumerate consistent key/value pairs across concurrent updates.
Separate lookups may see different versions. Reloadable objects themselves
remain live; catalog publication does not freeze their internal state. Automatic
recovery after loss of all observed physical roots is not established.

## Verification

PR #50 changes the semantic file API; downstream callers and custom format
plugins must migrate read/write to load/save when they mean interpretation,
not physical access. Full downstream compatibility must be checked separately.
