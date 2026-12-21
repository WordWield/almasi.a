# Distribution and on-demand libraries

The [Almasi loader](https://github.com/WordWield/almasi) is the sole PyPI distribution. Core is an ordinary acquired library, `almasi.a`.

```python
from almasi import a, o, web
```

The loader owns checkout selection, Git acquisition, requirements installation and initial Python entry execution. It imports each entry under its canonical `almasi.<name>` name. Core owns architecture: `a.extend(name)` publishes one runtime instance, and `A.__getattr__` resolves native filesystem components or a configured fallback. The loader never depends on Core; Core is not reloaded while executing. Core automatically invokes its parameterless `a.start()` at the end of its entry file to make FileManager available to DataManager. It returns None and does not start a watcher thread; that happens only on the first filesystem subscription. Applications do not need to call `a.start()` themselves. This is independent of `extend()` and O's explicit startup.

Library locations and update policy are documented in the loader README. Git and library-acquisition APIs are imported with `from almasi import Git, Libraries`; see [Git contract](architecture.git.md). Core requirements live in `requirements.txt` and its entry point is `a.py`. `ALMASI_PATH` and `ALMASI_GIT_BASE` preserve their meanings. Existing checkouts follow their configured upstream; local source trees without Git metadata remain untouched. Missing libraries are acquired only when requested. Updates execute trusted source, not sandboxed code; revisions are not pinned. Cross-process checkout changes are not transactional.

Application and Source workspaces remain separate from the reusable library cache. Library entry files are `<name>.py` or `_<name>.py` at the repository root, alongside `root/` and optional `plugins/`. `a.extend(name)` accepts either source name; application selection and publication in `__main__` are unchanged. Standalone execution publishes the unqualified library name, so libraries sharing a name with a top-level dependency must be imported via `from almasi import <name>` to avoid that collision. The installed loader is released through PyPI separately from Core and other library revisions.

## Class names

`a.is_class_name(name: str) -> bool` recognizes a single unqualified Almasi class name: an ASCII uppercase initial letter followed by zero or more ASCII letters, digits or underscores. For example, `a.is_class_name('Person_2')` is true and `a.is_class_name('A.B')` is false. The operation is pure, is inherited by derived libraries, and requires no service initialization. Non-string input is outside its contract and raises `TypeError`. This predicate does not impose a new restriction on native Core class creation or library loading.

## Design history and remaining decisions

This document supersedes the former future.lazy_import.md proposal. The loader now implements on-demand acquisition and canonical imports; historical alternative package entry points and SDK naming workarounds are not current requirements. Consult the [loader documentation](https://github.com/WordWield/almasi) for the actual acquisition and cache API. Hub-mediated discovery, pinned reproducible acquisition, and activation of updates in running applications are not guaranteed by Core's import contract. Reload remains a distinct lifecycle operation; see [live reload](live_reload.md).
