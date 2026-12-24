# Common library entry

Owner-approved goal: all Almasi libraries use main.py while preserving canonical imports and standalone execution. Direct default-branch commits were requested.

- [x] Core accepts a standalone main.py independent of the library name; native tests.
- [x] Loader resolves main.py with the existing canonical Python module identity; release a new Loader before renaming live libraries.
- [ ] Migrate library roots, launch sites, templates, and pinned CI fixtures; verify imports and execution; remove transitional entry lookup once historical revision consumers no longer require it.

The installed Loader 0.2.6 automatically pulls library checkouts and cannot find main.py. Renaming the public default-branch entries before the new Loader is available breaks existing installations. The Core compatibility change deliberately leaves the filename unchanged in this first stage.

Core verified on 63b022a: https://github.com/WordWield/almasi.a/actions/runs/51522045569 (Python 3.11 and 3.13 both passed). Loader 0.2.7 is committed to main at 0a0c537, CI https://github.com/WordWield/almasi/actions/runs/51522155189: completed success. The release and installed Loader upgrade are outstanding. No entry filenames have been changed. The strict final lookup is not deployed yet.

Loader v0.2.7 release completed successfully: https://github.com/WordWield/almasi/actions/runs/51523341909. Owner confirmed local upgrade. Core entry migration is committed with native CI and benchmark fixture adjustments; verification pending.
