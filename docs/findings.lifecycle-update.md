# Lifecycle update findings

- Source: lib/lifecycle.py on master (blob 776ac569e9ae497b46913c258f49562d3eb10dd4). Existing _admission_lock selects lifetime; _composition_lock guards named composition and is absent for leaves. Existing Lock is non-reentrant. An update must not acquire its own composition lock around a subsequent register/unregister.
- Existing register/unregister route to a declared dedicated Thread using __change_child and cancel/drain the remote operation in finally. Existing _invoke awaits but discards the outcome. The proposed common _cascade and result-preserving _invoke are not yet implemented.
- Existing stop snapshots the lifetime under the admission lock and awaits actual cancellation/retirement outside it. The approved proposal reuses that lock for update and protected release, and preserves stop unchanged. Repeated start must bypass an active update without losing atomic new-lifetime selection.
- Thread.run has a reserved delay keyword; use partial to forward domain kwargs unchanged to _invoke. Existing Future supports awaiting results and acancel drainage.
- The above are source observations and proposed design reasoning, not proof of concurrent behavior. Verify races and error paths with the native test suite; no CI has run for the proposed update.
