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
reader, writer = os.pipe()
print(os.get_blocking(writer), os.set_blocking(writer, False), os.get_blocking(writer), os.get_blocking(reader))
os.set_blocking(writer, True)
print(os.get_blocking(writer))
try:
    os.get_blocking(10 ** 6)
except OSError as error:
    print("OSError", error.errno == errno.EBADF)
print("before", flush=True)
sys.stdout.write("kept only when flushed")
try:
    os._exit("x")
except TypeError as error:
    sys.stdout.write("\n")
    print(type(error).__name__, error, flush=True)
os._exit(6)
