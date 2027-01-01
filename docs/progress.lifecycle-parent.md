# Lifecycle parent and external URL

Owner-approved roadmap. Separate PRs per repository; native tests only on the final merge-ready PR revisions, no intermediate manual runs.

1. Core Lifecycle parent assignment and retirement: complete. Core #112 merged as d2dcf5a38d7de72ed3a5ae1bcacdd8df09f9c608 after successful CI 53082607581. `__parent__` precedes `__children__` in a separate group. Owner declined additional Codex review.
2. App Protocol/Transport: implementation published in App #46; verified native CI pending.
3. App composition: replaced redundant transport references with `__parent__` and removed the constructor argument. Existing acquisition order remains; verified native CI pending.
4. Dependent subclasses: coordinated PRs opened, required CI pending. [App #46](https://github.com/WordWield/almasi.app/pull/46), [HTTP #25](https://github.com/WordWield/almasi.http/pull/25), [MCP #29](https://github.com/WordWield/almasi.mcp/pull/29), [Bus #24](https://github.com/WordWield/almasi.bus/pull/24), [Socket #4](https://github.com/WordWield/almasi.socket/pull/4), [Docker #8](https://github.com/WordWield/almasi.docker/pull/8), [Project #40](https://github.com/WordWield/almasi.project/pull/40), [Platform #29](https://github.com/WordWield/almasi.platform/pull/29).
5. External URL: pending. Preserve startup-only Bus lookup, cascade local string composition, Protocol → Petal; reuse existing aggregation.
6. Final acceptance: pending.

The dependent CI workflows pin the matching source commits. Preserve those commits with merge commits when merging the coordinated set. No dependent PR is merged yet. Production delta across Core and dependent changes is -1 line (+7 Core, -5 App, -3 HTTP, zero elsewhere). No manual test runs. Native CI runs automatically on PR opening.

Follow-up: owner approved exclusive native registration and removal of the redundant Core membership scan. Implementation prepared in a separate PR; dependent PRs remain independently pinned to the first approved Core revision until coordinated acceptance. App shutdown symmetry is under investigation, not yet implemented.

## Exclusive ownership follow-up

Core #113 merged as 4d8275175d5ce1ae22d65587b96209510302d415; native run 53084601462 passed Python 3.11, 3.13 and Container integration, automatic review clear. App #46 implements approved +2 shutdown lines using existing AsyncExitStack and Lifecycle.unregister, with fixture migration and parent retention assertions. The first coordinated CI found stale constructor/owner references in integration fixtures; corrected App UI/development/browser, HTTP daisy, MCP integration, Project publication/demo, Platform fixtures. Socket collision test now observes the existing App log message; Docker CLI pin 6670dd0 failed checkout (unable to read tree), replaced by retrieved 61c0889. HTTP run 53086258926 and Platform 53086314568 passed. App final test-only revision 17c7cf6 awaits CI 53086487753; Bus final pin 15066124; MCP, Socket, Docker and Project final CI still pending as of last check. No manual runs. Dependent PRs not merged. Cumulative production delta across roadmap: -2 lines (+7 -3 Core, -3 App, -3 HTTP). External URL investigation below remains unfinished; no production changes to routing.

## Coordinated acceptance and URL follow-up

- Core #112 and #113: merged.
- App #46 (17c7cf6): green CI 53086487753, unmerged.
- HTTP #25 (1d02776): green CI 53086258926, unmerged.
- MCP #29 (6554f63): green CI 53087384353, merged b5570973de5f92bd67c378bf99ea5b6f2177d7c3.
- Docker #8 (966a5e6): green CI 53086359717, merged 727aebb3c89b2e3cf15765207525dfb03c04f544.
- Platform #29 (6955768): green CI 53086314568, merged ce61b2cf8def4c85701a88ce89c3fb8b4e2a6707.
- Bus #24 (1506612): CI 53086599700 cancelled after Python 3.11 stalled at module reload; Python 3.13 passed.
- Project #40 (087f57b): CI 53087386758 failed native Petal startup, after publication and release checks passed.
- Socket #4 (143777d): CI 53087391013 failed Project integration timeout after migrating the integration patch.
- App #47 (947740c): [external URL cascade](https://github.com/WordWield/almasi.app/pull/47) stacked on #46, final CI 53088102131 passed. Three-line replacement (+2 production lines); cumulative roadmap production delta 0. No new mechanisms or Bus calls.

MCP, Docker and Platform were merged independently because their production changes are compatible with the original registered App composition under merged Core. App/HTTP constructor migration remains blocked by Project acceptance. No required check waived. Retarget #47 after #46 merges. Full coordinated merge and final acceptance remain incomplete.

## Final CI blocker follow-up

- Bus #24 merged as 6c73b72704abecce971148016ebaf6f4e4d25a08. Retried only the cancelled Python 3.11 job in run 53086599700; both required jobs passed.
- Project #40 retried only failed jobs of run 53087386758. Both failed again (jobs 164394420458 and 164394420649), after URL/publication tests passed. Petal weather_ cannot register: App startup → Bus Request._exchange → tree['responses'] → O Dict.__load_items__ → Entity.get → missing o.T.Atom.Str._23. Earlier failure involved _33. Socket #4 fails the same Petal readiness integration. No rerun of Socket until the shared failure is corrected.
- O #48 is an existing unmerged candidate addressing class-materialization allocation races; its relevance to this particular missing-instance defect is unproven. Do not merge or repin an unapproved O candidate, disable GC, suppress missing instances, or relax CI. O requires fresh full performance measurement before merge. No new production changes. App #46, HTTP #25 and URL #47 retain successful CI; coordinated acceptance remains blocked.

## Owner-approved canonical Petal startup and O-free resolution

- The owner explicitly approved canonical main.py only, named participant_name and external_url process arguments, deriving the shared ontology from the Petal checkout, and removing the startup Bus URL request. No O changes or new environment key. This revises the earlier startup-only Bus lookup decision; Platform and CLI already supply the Project URL.
- App #47 head 31ad4831: native CI 53091585732 passed both Python versions after retrying only the cancelled 3.11 job. Project #40 head c20bf387: native CI 53091634109 passed both versions, including prior weather_ blocker. Socket #4 head 1f7f8e32: native CI 53091676298 passed both versions; merged dca10d3826083650ee4d9edaaf38070e4dc17605. App Template #4 head 2b39bfd5 is tested by the Project and Socket suites, no separate CI workflow.
- The approved main three-file startup change totals -3 production lines relative to iteration start: App -8, Project +2, Template +3. Four installed cloud Petal entry points migrated in separate PRs: alexander.nastya.main #1 (+3), alexander.test.main #1 (+3), platform.control #10 (+3), platform.access #7 (+2). Their combined delta is +11; across this iteration +8. Control and Access CI pins were aligned with the coordinated revisions; their final runs are 53092079627 and 53092089703. They must pass before completing coordinated startup migration, since the old Project and new entry contract are incompatible. Existing legacy Web apps apodgorny.architect.app and apodgorny.slideshow.app were inspected but not migrated to modern App in this cycle; alexander.daisy and alexander.smoke have no top-level app entry. No exhaustive proof of other private or local checkouts.
- App #46, #47, HTTP #25, Project #40, template #4 and cloud entry PRs remain unmerged at this check. Their dependent runtime versions must be coordinated; retain source commits used in CI. No discretionary reviews requested. Core, Bus, MCP, Docker, Platform and Socket ownership PRs are merged.
