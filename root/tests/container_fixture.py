import os
import sys
import time
from contextlib import suppress


if __name__ == '__main__':
	_, operation = sys.argv
	if operation == 'environment':
		print(os.getcwd(), os.environ['EXEC_PROBE'])
	elif operation in ('tail', 'fail'):
		print('out')
		print('err', file=sys.stderr)
		if operation == 'fail':
			sys.exit(7)
		time.sleep(600)
	elif operation == 'ready':
		path = os.environ['ALMASI_READY_FIFO']
		time.sleep(0.5)
		with suppress(FileExistsError):
			os.mkfifo(path, 0o600)
		fd = os.open(path, os.O_RDWR)
		try:
			time.sleep(600)
		finally:
			os.close(fd)
