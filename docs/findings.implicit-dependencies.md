# Implicit Dependencies: findings

- Existing `lib/imports.py` assigns module metadata and fork-specific `__builtins__` on both initial load and staged reload.
- Existing `main.py` `A.fork()` uses a plain builtins dictionary with a fork-aware `__import__`; fork-local library identity must survive any proposed implicit binding.
- Existing Loader `_Libraries.imp()` owns acquisition and `sys.modules` identity; `_prepare()` can pull/clone and install requirements. A syntactically valid identifier alone is not evidence of an authorized library dependency.
- `future.no_imports.md` records proof of concept, not an approved production contract. No production change authorized.
