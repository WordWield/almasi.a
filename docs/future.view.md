# Reactive filesystem View

Directory.view(mask, on_change=None) and Directory.view_modules(module_type,
on_change=None) return populated, recursive, read-only mappings. Keys are relative
dot-separated physical stems without extensions. Effective namespace precedence
belongs to Directory, including inherited layers and local overrides.

The callback receives (view, changes) after publication, with DataManager change
constants. Initial population does not notify. Invalid source retains the last
successful value; removal of the effective object removes the entry. Hidden
changes do not notify. A newly exposed inherited object replaces an override.

The consumer owns the View lifetime. Resource observes source identities without
retaining View. No public subscription or refresh operation is needed.

File, Directory and library roots distinguish read/write (UTF-8 text or bytes)
from load/save (format interpretation). Python save is unsupported. Stream and
Log retain their specialized range and append contracts. Tracker observes raw
reads and semantic data loads, but not semantic Python loading.

Python plugin selects ordinary class replacement or Reloadable state-preserving
replacement. Both automatic source observation and plugin loading use the same
Reloadable revision update. View knows no Python lifecycle details.

Implementation remains under review in PR #50; native tests and downstream
migration are required before release.
