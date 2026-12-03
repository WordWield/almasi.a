# Reactive filesystem View

## Agreed intent

A View is a live read-only mapping of selected objects supplied by a filesystem
namespace. Directory owns discovery, File owns access, Plugin owns interpretation,
Resource owns observation, and Reloadable owns preservation of live instance state.
View is a Module, not a Resource. It must not depend on Python-specific loading
or reload behavior.

The consumer retains the View. Internal observation must not retain the View
after the consumer releases it. Existing Resource ownership is unchanged.

## Agreed access semantics

- File.read() reads physical content as text or bytes, without interpreting it.
- File.load() obtains the object represented by the file through its format plugin.
- On a source change, View loads the affected file through File.load().
- The Python plugin obtains the current class or singleton; ordinary Python modules
  may be replaced, while Reloadable owns state-preserving replacement. An already
  current source must not be reloaded twice, regardless of observation order.
- Failed loading must not be reported as successful replacement.

## View contract under discussion

Directory.get_view() is the proposed discovery entry point. The previous module-only
contract was a recursive flat mapping with relative dot-separated keys, optional
type selection and an optional callback receiving key-to-change mappings using
DataManager.ADDED, REMOVED and CHANGED. The mapping changes before notification.
The generalized signature, file selection, name collisions, raw read mode and
initial callback behavior still need to be settled before implementation.

No public subscription or refresh methods are needed on View. No global
metaclass change is needed merely to inherit collections.abc.Mapping.

## Implementation boundaries

- Native namespace access must continue to return interpreted values.
- Audit Directory.read(), library.read(), Stream, Log, Tracker, custom plugins,
  and downstream consumers before changing File.read() semantics.
- Existing directory subscriptions observe physical identities, not a fully live
  effective inherited namespace. Verify additions, removals, shadowing, and
  recreation against the intended View scope.
- Verify independent Views, garbage collection, failed reload, successful reload
  of both classes and singletons, and no duplicate reload when subscribers run
  in either order.
- Document actual APIs for agents and verify through native Core tests on the
  shared self-hosted runner.

This draft records the design only. It does not introduce runtime APIs.
