# Native Core Docker findings

- Existing Container mixed local acquisition, registry pulling, GitHub clone, source transfer and native lifecycle; native Docker create needs only an already available image and options.
- Existing Core Lifecycle canceled startup on observer cancellation, and subsequent start did not wait for readiness. The approved common behavior reuses the same existing readiness Future without a subclass flag.
- Core namespace inheritance resolves the same class through almasi.docker once its duplicate root/container.py is removed. No specialization is required by the approved native contract; downstream consumer migration remains to be verified.
- Core previously removed the Docker SDK dependency; placing these generic resources in Core intentionally restores that dependency. Native Docker Engine CI uses the existing Docker test pattern on ubuntu-latest.

- Native Docker Engine job passed on 24bafd3, including real image and container tests. Both Core jobs failed solely at the superseded test_no_container assertion; update it to assert the new owner-approved native surface.
