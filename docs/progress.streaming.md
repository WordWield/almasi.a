# Streaming implementation progress

Owner approved the Roadmap on 2026-12-25. Each completed stage is merged before the next PR.

1. [x] Replace Stream with the four-method passive channel, migrate File, Log and affected Core consumers, verify native tests and merge.
2. [ ] DataManager, Resource, Tracker, O and View: one observation/stream registration contract; eliminate legacy callback subscriptions, preserve agreed capabilities, verify native tests and merge coordinated changes.
3. [ ] HTTP, MCP and Socket. Merge separately.

Stage 1 base: 817b5d693af0914b3deb7296cbef8f5b51d5c426; prior working branch: 6880691ea31256ba611176baf29a9b01d9333c91. No implementation or verification yet.

Stage 1 production implementation: 59d4a2f9b5b782e1c62e0b91473148051bd3a181. Migrated and new native tests: 28044f31cd7bd991cce649f2979e3faf272c9b99. Native verification and merge remain pending. No later stage started.

PR #100 created. Native Core CI for revision a38e1cc62efcdd82de57a5bcbca653f92ad0fccb passed on Python 3.11 and 3.13: 33 classes, 317 methods each (run 51915728479). A follow-up style/symlink/format-contract adjustment requires fresh verification. Automatic Codex review started when PR opened; no discretionary review was requested.

Automatic Codex review on a38e1cc reported two P2 findings (partial trailing UTF-8; unbounded obsolete readiness notifications). Both addressed in this revision; native regression tests added. Merge pending fresh checks and review resolution.

2026-12-26: owner rejected file-local streaming and platform-specific machinery, and approved File.append(data) instead of an append flag. File was restored to its pre-refactor version before this iteration. Implement the simple range read and native append, adapt Log and existing append callers. Iteration start: 694237e293a95e0edc34cbc69e0fa272eeb92038. Stage 1 remains unfinished: the obsolete File iterator tests need the common a.stream(file) integration, and the .stream format ownership still requires a decision. No merge or native verification claimed.

2026-12-26: Decisions 29–30 replace the intermediate write/append implementation with a single positional File.write, explicit binary mode, and append delegation. Iteration start: 50fa930217d15c93573e0dfc5cc49cf6810a169d. Directory.write retains its signature; binary callers adapted and positional-write tests added. Stage 1 remains open pending source streaming integration and native verification.

2026-12-26: Master advanced to 613afddc9ca527cfcacc5a5ad0d3ecc0a614039b with documentation-only changes. Preserve its no-imports document and the working branch counter. Latest observed failed native run 51921042336 fails the retired File iteration contract. The common source stream is still missing; do not remove coverage or merge a broken contract. Owner explicitly declined additional Codex review. PRs #74 and #87 closed without merge at owner direction; their branches remain.

2026-12-26: Decisions 31–32 confirm a.stream always returns Stream and values=True by default. Implemented the File source, including weak-reference registration in the existing DataManager map, independent byte offsets, finite delivery and change mode. Preserve legacy callback registration for subsequent consumer migrations. Iteration base 47aaba8db2b6b976f2bd51d5a21911ea19c21904. Native tests and merge still pending.

Native run 51924860905 failed the final cancellation/collection assertion in both Python versions. First consumer retirement and shared live delivery reached successfully. Adjusted test to release the canceled Task and permit collection; fixed pre-registration weak-reference admission edge. No additional Codex review.

Stage 1 completed: PR #100 merged at 91da0f92d77a2f7fa1e316f82bcc91b5ca9b0a8b; native CI 51925032233 passed 320 methods on each of Python 3.11 and 3.13. Stage 2 starts from that merge in streaming-resources. First compatible simplification removes redundant retirement after normal finite completion or terminal file removal, which already has no registration or has been unregistered by Resource respectively. Native regression extends existing stream modes to check deletion and exhaustion of both values and changes consumers. Iteration base 08407e7fbfe1980c455c4103e468c69b7d8d49a5. Stage 2 remains open. The permanent elimination of legacy callback registrations requires agreement on the migration boundary and exact method contracts; Tracker and View still depend on synchronous Resource callbacks. No new public API or production class authorized in this iteration.

2026-12-26: Owner approved combining former stages 2 and 3 (Decision 33); PR #101 is the working Core PR. No compatibility registry or additional production entity approved. Architecture decisions remain open; no new production changes in this iteration.

2026-12-26: Decision 35 implemented on PR #101 from c8245b3594c19b75807f457483096de2594e6765. FileManager delegates watcher execution and cancellation to a.Thread/a.Future; no public API changes. Added native queued replacement coverage and migrated the disappearing-root test to Thread.run. Preserve synchronous Resource/View contracts. Native CI pending.

2026-12-26: CI 51932478428 failed on Python 3.11 and 3.13 at test_file_manager_activation (obsolete _loop mock); adapted both obsolete FileManager fixtures in test_filesystem. Removed the redundant FileManager startup Lock: production _subscribe is invoked within DataManager's existing registration RLock, so lazy startup already has one serialized owner. Publish the Thread only after start succeeds. Iteration base 630331c758c9a055a2b4f138d9be563df9e4f4ae. Retain source failure logging and watcher generation checks. Fresh CI pending. View integration is blocked on the shared execution and delivery contract; no new public API or change to synchronous View publication approved.

Native CI 51933108169 on 855f8d202c36b4dbcc91b7237d34226162ff0625 passed both Python 3.11 and 3.13. FileManager execution migration and its -2-line follow-up are verified by the ordinary suite. PR #101 remains open; no View production changes. Next unresolved decision: whether DataManager should own one shared serving Thread with a minimal public accessor (replacing the FileManager private starter), so synchronous View construction can start a Stream consumer without another thread. Need establish effective Directory source scope and whether later publication can be asynchronous while initial mapping remains synchronous. Coordination comments on PR #101 document HTTP #21 and MCP #26 test adaptations for merged #100 contracts; preserve them during stage 3. Master reconciliation remains necessary before merge.

2026-12-26: Decision 36 implemented from 49dd6ab2bfef8ea0c2bb3b397479460e4c03e90b. DataManager owns one shared Thread, lazily started through get_thread(); FileManager delegates all execution to it. Migrated affected native fixtures and added shared destination identity/execution witness. View untouched. CI pending.

2026-12-26: shared Thread revision 88d34f30d8b6acd86768e1d437828658a8575b6b verified by native CI 51934306025 on both Python versions. Subsequent run 51934560744 on 8a7ba891862e462f422c9b9acf9800b062603e3c also succeeded. Decision 36 verified. Stage 2 remains incomplete: Resource as an explicit changes-only source is proposed for approval before replacing the callback API; View and Tracker still depend on old delivery. No production changes in this decision iteration.

2026-12-26: Decision 40 records owner approval to remove public subscribe/unsubscribe from Resource and DataManager. Stage 2 remains open. Audit found Reloadable._observe_reload still uses synchronous Resource subscription and transfers its registration at class replacement; earlier draft omitted this production consumer. Existing View and Reloadable rely on synchronous receive_updates witnesses. Do not apply the earlier draft or delete tests before establishing an equivalent source/consumer lifecycle. No production changes or new CI in this iteration.
