# ==============================================================================
# THREAD SHUTDOWN SYMMETRY
# ==============================================================================
# PURPOSE:
# Compare native admission before and after shutdown, including late View delivery.
# ==============================================================================
import argparse
import asyncio
import os
import tempfile

from functools  import partial
from threading  import Event, Thread
from watchfiles import Change

from almasi import a


class Experiment:

	# Record the native outcome of a valid submission.
	# ----------------------------------------------------------------------
	@staticmethod
	def _submit(worker, operation):
		try:
			result = worker.run(operation)
		except RuntimeError as error:
			assert str(error) == 'Thread is stopping or stopped'
			result = 'rejected'

		return result

	# Request shutdown from within the destination before another admission.
	# ----------------------------------------------------------------------
	@classmethod
	def _stop_inside(cls, worker, called):
		worker.stop()

		return cls._submit(worker, called.set)

	# Verify the immutable outcome and cancellation retrieval.
	# ----------------------------------------------------------------------
	@staticmethod
	async def _observe(future):
		done, pending = await a.await_all(future)
		assert done == {future} and not pending

		try:
			await future.aget_result()
		except asyncio.CancelledError:
			result = True
		else:
			result = False

		assert result

	# Assert admission failure or terminal cancellation according to the selected runtime.
	# ----------------------------------------------------------------------
	@classmethod
	def _check(cls, result, expected):
		if expected == 'rejected':
			assert result == expected
		else:
			assert isinstance(result, a.Future)
			assert result.is_done() and result.status == a.Future.CANCELLED

			result.set_result(42)
			result.cancel()
			assert result.status == a.Future.CANCELLED

			try:
				result.get_result(timeout=0)
			except asyncio.CancelledError:
				cancelled = True
			else:
				cancelled = False

			assert cancelled

			observer = a.Thread()
			observer.start()

			try:
				observer.run(cls._observe, result).get_result(timeout=5)
			finally:
				observer.stop()

	# Close admission only after View has published and entered the actual callback.
	# ----------------------------------------------------------------------
	@classmethod
	def _notify(cls, worker, entered, release, finished, outcomes, called, view, changes):
		try:
			assert view['probe'] == 'changed'
			assert changes['probe'] == a.DataManager.CHANGED
			entered.set()
			assert release.wait(10)
			outcomes.append(cls._submit(worker, called.set))
		finally:
			finished.set()

	# Deliver a real native change through FileManager's existing matcher.
	# ----------------------------------------------------------------------
	@staticmethod
	def _publish(path):
		a.services.FileManager.receive_updates({(Change.modified, path)})

	# Verify a late callback independently of App and all consumer-side guards.
	# ----------------------------------------------------------------------
	@classmethod
	def _check_view(cls, expected):
		worker   = a.Thread()
		entered  = Event()
		release  = Event()
		finished = Event()
		called   = Event()
		outcomes = []
		worker.start()

		with tempfile.TemporaryDirectory(dir=a.__path__) as root:
			directory = a.Directory(a, root, 'almasi.' + os.path.basename(root))
			directory.save('probe.txt', 'initial')
			path = directory.join('probe.txt')
			callback = partial(cls._notify, worker, entered, release, finished, outcomes, called)
			view = directory.view('*.txt', callback)
			assert view['probe'] == 'initial'
			directory.save('probe.txt', 'changed')
			publisher = Thread(target=cls._publish, args=(path,))
			publisher.start()

			try:
				assert entered.wait(10)
				del view
				worker.stop()
			finally:
				release.set()
				publisher.join(timeout=10)
				worker.stop()

			assert finished.wait(10)
			assert not publisher.is_alive()
			assert len(outcomes) == 1 and not called.is_set()
			cls._check(outcomes[0], expected)

	# Verify pre-shutdown, stopping, stopped, input rejection and restart refusal.
	# ----------------------------------------------------------------------
	@classmethod
	def run(cls, expected):
		worker = a.Thread()
		called = Event()
		first  = worker.run(called.set, delay=60)
		worker.start()

		try:
			assert worker.run(pow, 2, 3).get_result(timeout=5) == 8
			inside = worker.run(cls._stop_inside, worker, called).get_result(timeout=5)
		finally:
			worker.stop()

		assert first.status == a.Future.CANCELLED
		cls._check(inside, expected)
		cls._check(cls._submit(worker, called.set), expected)
		assert not called.is_set()

		for operation, delay, error_type in ((None, 0, TypeError), (bool, -1, ValueError)):
			try:
				worker.run(operation, delay=delay)
			except error_type:
				invalid = True
			else:
				invalid = False

			assert invalid

		try:
			worker.start()
		except RuntimeError:
			refused = True
		else:
			refused = False

		assert refused
		cls._check_view(expected)
		print('THREAD_SHUTDOWN_SYMMETRY', expected, 'PASS', flush=True)


if __name__ == '__main__':
	parser = argparse.ArgumentParser()
	parser.add_argument('expected', choices=('rejected', 'cancelled'))
	Experiment.run(parser.parse_args().expected)
