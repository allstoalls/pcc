"""fcntl: commands, ioctl, both kinds of lock, their errors and warnings."""
import fcntl
import os
import struct
import sys
import termios
import warnings

NAME = "file_control.tmp"


def attempt(function, *arguments):
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        try:
            result = function(*arguments)
        except Exception as error:
            result = type(error).__name__, str(error)
    print(function.__name__, str(arguments[1:])[:60], result, [(w.category.__name__, str(w.message)) for w in seen])


print([name for name in dir(fcntl) if name[0] != "_"])
print({name: value for name, value in vars(fcntl).items() if isinstance(value, int)} == {
    name: getattr(fcntl, name) for name in dir(fcntl) if name.isupper() and name[0] != "_"})
print(sorted((name, getattr(fcntl, name)) for name in dir(fcntl) if name[:2] in ("F_", "FD", "LO")))
for function in (fcntl.fcntl, fcntl.ioctl, fcntl.flock, fcntl.lockf, fcntl):
    print(function.__doc__)

file = open(NAME, "w+b")
file.write(b"0123456789")
file.flush()
fd = file.fileno()
print(fcntl.fcntl(fd, fcntl.F_SETFD, 1), fcntl.fcntl(file, fcntl.F_GETFD))
print(fcntl.fcntl(fd, fcntl.F_SETFD, 0), fcntl.fcntl(file, fcntl.F_GETFD))
print(fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE, fcntl.fcntl(fd, fcntl.F_SETFL, os.O_NONBLOCK), os.get_blocking(fd))
copy = fcntl.fcntl(fd, fcntl.F_DUPFD, 50)
print(copy, os.get_inheritable(copy), os.close(copy))
copy = fcntl.fcntl(fd, fcntl.F_DUPFD_CLOEXEC, 60)
print(copy, os.get_inheritable(copy), os.close(copy))
if sys.platform == "darwin":
    found = fcntl.fcntl(fd, fcntl.F_GETPATH, bytes(1024))
    print(type(found), found.rstrip(b"\0").endswith(NAME.encode()))
    lock = struct.pack("qqihh", 0, 0, 0, fcntl.F_WRLCK, 0)
else:
    lock = struct.pack("hhqqi", fcntl.F_WRLCK, 0, 0, 0, 0)
print(len(fcntl.fcntl(fd, fcntl.F_SETLK, lock)) == len(lock), len(fcntl.fcntl(fd, fcntl.F_GETLK, lock)) == len(lock))
print(fcntl.lockf(file, fcntl.LOCK_EX | fcntl.LOCK_NB), fcntl.lockf(fd, fcntl.LOCK_UN),
      fcntl.lockf(fd, fcntl.LOCK_SH, 5, 1, os.SEEK_SET), fcntl.lockf(fd, fcntl.LOCK_UN, 5, 1, 0))
print(fcntl.flock(file, fcntl.LOCK_EX), fcntl.flock(fd, fcntl.LOCK_UN), fcntl.lockf(fd, fcntl.LOCK_EX))
sys.stdout.flush()
pid = os.fork()
if pid == 0:
    try:
        fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os._exit(7)
    os._exit(1)
print(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]))

read, write = os.pipe()
os.write(write, b"abc")
count = bytearray(4)
print(fcntl.ioctl(read, termios.FIONREAD, count), int.from_bytes(count, sys.byteorder))
print(fcntl.ioctl(read, termios.FIONREAD, bytes(4)) == count == fcntl.ioctl(read, termios.FIONREAD, count, False))
print(fcntl.ioctl(read, termios.FIOCLEX))

for arguments in ((99, 1), ("x", 1), (object(), 1), (-1, 1), (2 ** 40, 1), (fd, "x"), (fd, 9999), (fd, 2 ** 40),
                  (fd, 1, "x"), (fd, 9, "\xe9"), (fd, 1, 1.5), (fd, 1, None), (fd, True, True), (fd, 1, -1),
                  (fd, 1, 2 ** 32 - 1), (fd, 1, 2 ** 32), (fd, 1, -2 ** 31 - 1), (fd, 1, 2 ** 40), (fd, 1, bytes(2000))):
    attempt(fcntl.fcntl, *arguments)
for arguments in ((99, 1), ("x", 1), (True, 9), (fd, termios.TIOCGWINSZ, bytes(8)), (read, termios.FIONREAD, bytes(1025)),
                  (read, 1, "x"), (read, 1.5), (read, -1), (read, 2 ** 64), (fd, 2 ** 40), (read, 9, 2 ** 40),
                  (read, 9, None), (read, 9, 1.5), (read, termios.FIONREAD, "abcd")):
    attempt(fcntl.ioctl, *arguments)
for arguments in ((99, 2), ("x", 2), (fd, 99), (fd, 0), (fd, 2 ** 40), (fd, 1, "x"), (fd, 1, 0, 0, 9), (fd, 2, 2 ** 70),
                  (fd, 2, 0, 0, "x"), (fd, 6, -1, 0), (fd, 8)):
    attempt(fcntl.lockf, *arguments)
for arguments in ((99, 2), ("x", 2), (fd, 64), (fd, 2 ** 40), (fd, 8)):
    attempt(fcntl.flock, *arguments)
file.close()
os.remove(NAME)
