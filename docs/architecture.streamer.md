# Streamer

Owner-approved Core API, 2026-12-27. Stream remains a passive channel.

- `a.Stream(element_type=bytes)` exposes its immutable declared type through the read-only `stream.type` property. No second stored type is introduced. Existing element admission and terminal behavior are unchanged.
- `a.Streamer(a.Singleton)` is a reusable one-to-one stream transformation service. Implement the synchronous framework hook `__process__(self, data: InputType) -> OutputType` using concrete runtime classes for both annotations. The bound hook takes one positional element.
- Calling the service with one input `a.Stream` on a running event loop returns a new output `a.Stream` immediately. The input stream's declared type must be a subclass of the hook's declared input type. Missing or incompatible type declarations raise TypeError before processing starts. Output type is obtained from the return annotation; ordinary Stream admission validates actual returned values. No per-element Streamer compatibility check.
- Each call schedules an independent operation on the calling Thread's event loop through its existing run API. No extra thread, registry, or per-stream state on the singleton. Processing is sequential within each call; shared service state remains the responsibility of the subclass.
- End the input when its source finishes or disconnects. The transformation drains admitted input before ending the output; the original source/processing failure is published to the output, except reserved iteration exceptions which become RuntimeError. A consumer abandoning the output does not itself stop the producer. This is a cooperative source-owned completion contract, not cancellation of arbitrary blocking processing. Do not use blocking operations inside the synchronous hook.
- No Socket or transport dependency.

Declare the service in `root/services/decoder.py` of the consuming library (for example, `almasi.example`). Almasi resolves the carrier to its canonical singleton instance.

```python
from almasi import a


class Decoder(a.Streamer):

	def __process__(self, data: bytes) -> str:
		return data.decode()
```

Use the existing singleton directly through the library namespace, without constructing it. If the service declares an initializer, initialize it explicitly before use.

```python
from almasi import a, example

Decoder = example.services.Decoder

# Within an active event loop:
incoming = a.Stream()
outgoing = Decoder(incoming)
incoming(b'hello')
incoming.end()

async for text in outgoing:
	print(text)
```
