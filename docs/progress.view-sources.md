# Named View sources

## Objective

Implement the owner-approved View.add(item, name) / View.remove(name) in Core only, using the current Resource, Stream and weak-reference retirement. Preserve directory inheritance, filtering, revision reuse and independent observers.

## Roadmap

1. Implement the approved View extension, document the contract and add native regression tests in one PR. Source and tests committed; compare against master verified: lib/view.py +76/-13 (net +63). PR publication is the remaining action of this step.
2. Verify the final PR revision in native CI; record evidence and remaining limitations. Pending; no CI result claimed.

The owner authorized the compact candidate diff and requested implementation on 2027-01-01. No App production changes or merge are authorized in this cycle.
