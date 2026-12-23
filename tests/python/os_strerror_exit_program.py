import errno
import os
import sys

print(os.strerror(errno.ENOENT), "|", os.strerror(errno.EACCES), "|", os.strerror(0))
print(os.strerror(99999), "|", os.strerror(-1))
for bad in ("2", 2.5, None, 1 << 40):
    try:
        print(os.strerror(bad))
    except (TypeError, OverflowError, ValueError) as error:
        print(type(error).__name__, error)
print("before", flush=True)
sys.stdout.write("kept only when flushed")
try:
    os._exit("x")
except TypeError as error:
    sys.stdout.write("\n")
    print(type(error).__name__, error, flush=True)
os._exit(6)
