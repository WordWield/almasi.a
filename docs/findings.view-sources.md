# Named View sources: findings

- Current master 868fa04769d9b32f5cf97a3342a38cb183b467d9 already creates a Resource and a single Stream per View. Resource.update_ids compares immutable memberships and DataManager derives the union across live consumers; keep these mechanisms and the existing weakref finalizer.
- Directory._view_items and _view_roots retain inherited logical discovery, including absent roots through existing ancestors. FilesystemItem.get_resource is not equivalent: it describes physical recursive membership, not the selected depth and effective inherited roots.
- Resource membership changes and native callbacks are serialized on DataManager's existing thread for this extension. Native watcher registration is asynchronous; the documented startup gap and absence of a general transactional rollback guarantee remain.

- Automatic review of 8546824 identified a genuine fork-identity collision: equal physical paths can resolve to distinct components (test_fork_directory_list). Include carrier library, effective namespace and logical route in the existing revision tuple, retaining physical revision fields. Regression coverage extends that existing test; no new mechanism.
