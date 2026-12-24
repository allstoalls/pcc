"""A program whose reader goes away gets an exception, not a signal."""
import os
import signal
import sys

print(signal.getsignal(signal.SIGPIPE) == signal.SIG_IGN, file=sys.stderr)
reader, writer = os.pipe()
os.close(reader)
try:
    os.write(writer, b"lost")
except BrokenPipeError as error:
    print(error, file=sys.stderr)
number = 0
try:
    while True:
        print("line", number)
        number += 1
except BrokenPipeError as error:
    print(type(error).__name__, number > 0, file=sys.stderr)
os._exit(3)
