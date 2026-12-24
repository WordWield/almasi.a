# Common library entry

Owner-approved goal: all Almasi libraries use main.py while preserving canonical imports and standalone execution. Direct default-branch commits were requested.

- [ ] Core accepts a standalone main.py independent of the library name; native tests.
- [ ] Loader resolves main.py with the existing canonical Python module identity; release a new Loader before renaming live libraries.
- [ ] Migrate library roots, launch sites, templates, and pinned CI fixtures; verify imports and execution; remove transitional entry lookup once historical revision consumers no longer require it.

The installed Loader 0.2.6 automatically pulls library checkouts and cannot find main.py. Renaming the public default-branch entries before the new Loader is available breaks existing installations. The Core compatibility change deliberately leaves the filename unchanged in this first stage.
