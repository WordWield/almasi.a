# Common entry findings

- Loader `_load` already publishes the canonical qualified name via spec_from_file_location independently of the physical source path.
- Core extend() derives the source filename only when executing as __main__; remove that condition on the physical filename, retaining the canonical imported module-name check and existing standalone publication behavior.
- Loader 0.2.6 supports name.py and _name.py and automatically pulls. CI also pins historical library and Loader revisions. A direct strict multi-repository rename before a new Loader is released would break existing clients and mixed-revision tests.
- almasi.do already has a main.py demo alongside do.py; preserve the demo intent before renaming. Project/Petal and templates are separate physical launch consumers. Native verification pending.

- Loader 0.2.7 retains historical name.py and _name.py precedence and uses main.py only in their absence. This avoids executing the existing almasi.do main.py demo at import time and supports CI pins. Once all roots and pinned consumers have migrated, the strict single-file lookup can replace these historical branches. New release does not by itself update installed clients; upgrade them before removing old entry paths.
