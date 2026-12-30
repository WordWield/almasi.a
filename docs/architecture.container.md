# Native Docker resources

Core owns generic Image and Container independently of App, Git and Loader.

## Image

`await a.Image.get(reference)` returns the local native image ID or None on ImageNotFound; it never pulls.
`await a.Image.pull(reference, **options)` explicitly pulls one image, accepting native SDK pull options except all_tags=True.
`await a.Image.build(path, **options)` builds a local context directory using native SDK build options.
Both return the immutable native image ID.
`await a.Image.destroy(image)` removes the saved image by native ID without force or container manipulation; native errors propagate.
No instances, registry, consumer bookkeeping or cache are introduced.

## Container

```python
from almasi import a

image = await a.Image.get('python:3.11-slim')
if image is None:
    image = await a.Image.pull('python:3.11-slim')

container = a.Container('example', image, command=['python', '-c', 'print(1)'])
await container.create()
lifetime_future = await container.start()
await lifetime_future
await container.destroy()
```

Container inherits PersistentLifecycle unchanged. The constructor describes native creation options and a local image ID without I/O. Creation uses Docker Engine's native create operation without acquisition, source transfer, dependency installation or runtime preparation. A missing image is an error. Activation and readiness preserve native identity, labels, generation, health, and external-volume safety; stop and destroy remain separate. The existing name, id, get, execute, tail, add_network and remove_network contracts are preserved. All operations require a reachable Docker Engine; normal Core imports do not contact it. Docker SDK is a Core dependency. A discovered running native instance may be stopped without a locally observed lifetime.

No Docker-specific specialization is needed: the inherited Core components are sufficient once consumers explicitly acquire images and own their application startup. The existing almasi.docker Container must be removed only after consumers and CI are migrated.
