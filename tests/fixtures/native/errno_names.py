# errno has this system's names and numbers, no others.
import errno
import os

names = [name for name in dir(errno) if name.startswith("E") or name.startswith("WSA")]
print(len(names), {name: getattr(errno, name) for name in names})
print(errno.errorcode)
print(errno.EAGAIN == errno.EWOULDBLOCK, errno.errorcode[errno.EAGAIN], errno.errorcode[errno.ENOTSUP], hasattr(errno, "EPERM"),
      hasattr(errno, "ENOSUCHNAME"), errno.__name__)
try:
    os.stat("/no/such/file")
except OSError as error:
    print(errno.errorcode[error.errno], error.errno == errno.ENOENT)
print([name for name in vars(errno) if not name.startswith(("_", "E", "WSA"))])
