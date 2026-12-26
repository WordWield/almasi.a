# ==============================================================================
# STREAM PERFORMANCE
# ==============================================================================
# PURPOSE:
# Compare ordinary append and byte-range reads of the same unbounded history.
# ==============================================================================
import json
import tempfile
import time
import sys

from functools import partial

from almasi import a


# Measure identical storage operations in the two implementations.
# ----------------------------------------------------------------------
def measure(size, count, operation, directory):
	stream = directory.touch('data.stream') if hasattr(a.Directory, 'touch') else a.Stream()
	data   = b'x' * size
	is_file = not isinstance(stream, a.Stream)
	write = partial(stream.append, binary=True) if is_file else stream.write
	read  = partial(stream.read, binary=True, position=0, length=size) if is_file else partial(stream.read, 0, size)

	if operation == 'read':
		write(data)

	started = time.perf_counter_ns()

	if operation == 'write':
		for _ in range(count):
			write(data)
	else:
		for _ in range(count):
			assert len(read()) == size

	return (time.perf_counter_ns() - started) / count / 1000


# Use an isolated library directory for every timed case.
# ----------------------------------------------------------------------
def run():
	size, count, operation = sys.argv[1:]

	with tempfile.TemporaryDirectory() as root:
		directory = a.Directory(a, root, 'benchmark')
		elapsed   = measure(int(size), int(count), operation, directory)

	print(json.dumps({'wall': elapsed}))


if __name__ == '__main__':
	run()
