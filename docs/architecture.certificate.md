# Certificate

`a.services.Certificate` is the Core singleton for issuing local development TLS certificates from an existing authority. It is independent of App, Platform, CLI and ingress. It requires the native `mkcert` executable in PATH. It does not create a CA, install trust, choose a hostname or publish a certificate.

```python
from almasi import a

await a.services.Certificate.issue(hostname, ca_directory, cert_path, key_path)
```

The asynchronous operation returns None after native issuance and successful loading of the PEM certificate and matching private key. `hostname` is one exact ASCII DNS name (no wildcard). `ca_directory` is an absolute path containing existing `rootCA.pem` and `rootCA-key.pem`; keep the key private. The two output paths must be distinct, absolute and unoccupied, in existing trusted directories exclusively controlled by the caller for the duration of issuance. Supply fresh destinations for rotation. Publication and reuse of still-valid leaf certificates belong to the deployment owner. The service does not alter any system trust store. Native failures, invalid inputs, missing CA, occupied destinations and a bounded 30-second signing timeout propagate to the caller; failed issuance removes its partial outputs. No network service or background task is created. The API is not an authorization boundary: never expose it directly to untrusted callers. mkcert is a development CA, not a public production issuer.

Platform will invoke the service directly in its trusted container. Traefik receives leaf material only. A distinct, deliberately trusted local development authority is preferable to exposing an existing broadly trusted CA key. Deployment provisioning, isolation and live HTTPS acceptance are separate work.
