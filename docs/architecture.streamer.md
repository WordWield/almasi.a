# Streamer

Owner-approved Core API, 2026-12-27. Stream remains a passive channel.

- `a.Stream(element_type=bytes)` exposes its immutable declared type through the read-only `stream.type` property. No second stored type is introduced. Existing element admission and terminal behavior are unchanged.
- `a.Streamer(a.Singleton)` is a reusable typed stream transformation service. The existing synchronous `__process__(self, data: InputType) -> OutputType` transforms one element into one element. Alternatively, an async-generator `__process__(self, stream: InputType) -> OutputType` receives the entire input `a.Stream` and yields output elements in order. Both annotations describe concrete runtime element classes (not the generator or channel), as in Socket. A coroutine without `yield` is not a supported processing declaration.
- Calling the service synchronously with one input `a.Stream` returns a new output `a.Stream` immediately. Use it inside an active execution on the calling Thread, which must remain serving until the transfer completes. The existing Thread admission mechanism determines when queued work executes; Streamer does not start a destination or inspect its native event loop. The input stream's declared type must be a subclass of the hook's declared input type. Missing or incompatible type declarations raise TypeError before processing starts. Output type is obtained from the return annotation; ordinary Stream admission validates actual returned values. No per-element Streamer compatibility check.
- Each call schedules an independent operation on the calling Thread through its existing run API. No extra thread, registry, or per-stream state on the singleton. The async-generator frame owns its per-call state and is explicitly closed before the output ends, including on processing errors, invalid output values and cancellation after the transfer begins. Use `try/finally` to release resources owned by that frame. If blocking processing needs an independent worker, start one existing `a.Thread` per call, await its `run` results, and `await worker_thread.astop()` in `finally`. Both Streams remain on the serving loop. Processing is sequential within each call; shared service state remains the responsibility of the subclass.
- End the input when its source finishes or disconnects. The synchronous transformation drains admitted input before ending the output; an async-generator implementation must consume the input to EOF when full drainage is required. Unhandled source/processing failures are published to the output, except reserved iteration exceptions which become RuntimeError. A consumer abandoning the output does not itself stop the producer. This is a cooperative source-owned completion contract, not cancellation of arbitrary blocking processing. Do not use blocking operations inside the synchronous hook.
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

## Stateful processing

```python
class NumberedDecoder(a.Streamer):

	async def __process__(self, stream: bytes) -> str:
		worker_thread = a.Thread()
		worker_thread.start()

		try:
			count = 0

			async for data in stream:
				count += 1
				text = await worker_thread.run(data.decode)
				yield f'{count}:{text}'
		finally:
			await worker_thread.astop()
```

The generator belongs to one transformation; the Singleton does not hold its
mutable processing state. The worker is illustrative for blocking operations,
not necessary for ordinary decoding. No change to `Stream`, `Thread`, `Future`
or `Streamer.__call__` signature is required. Consumer abandonment alone does
not cancel a detached transfer; finish its input. As with any Thread operation,
a synchronous callable must return naturally before shutdown can finish.
