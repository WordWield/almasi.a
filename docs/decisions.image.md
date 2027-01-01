# Docker Image decisions

## Accepted owner decisions (2026-12-29)

- Core owns the generic `a.Image` and `a.Container` independently of App. Image is stateless: no instances, cache, lifecycle, or container-consumer bookkeeping. The owner approved the asynchronous API `Image.get(reference)`, `Image.pull(reference, **options)`, `Image.build(path, **options)`, and `Image.destroy(image)`. The first three return the native Docker image ID, with `get` returning None when the image is absent. Acquisition is explicit: Container accepts an already local image and must not pull, build, clone Git repositories, or know Loader or App.
- Image destruction targets the saved image, not the containers using it. Delegate storage and layer ownership to Docker Engine; do not add a consumer registry or reference counter. Owner approved native non-forced removal. `destroy` delegates to Docker Engine without `force=True`, propagates conflicts and does not touch containers.
- Keep `PersistentLifecycle` unchanged; do not introduce a separate Persistent or Resource base. The shared Almasi runtime image and shared library storage are deferred.

No production implementation or verified CI result is implied by this record.
