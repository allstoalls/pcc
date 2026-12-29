# The names of os and posix. A program that asks for them holds every part.
import os, posix, sys

# The headers of the kernel and of glibc that CPython was built with decide these.
BUILD = {"PIDFD_NONBLOCK", "POSIX_SPAWN_CLOSEFROM", "RWF_APPEND", "RWF_DSYNC", "RWF_HIPRI", "RWF_NOWAIT", "RWF_SYNC", "TFD_TIMER_CANCEL_ON_SET",
         "STATX_DIOALIGN", "STATX_DIO_READ_ALIGN", "STATX_MNT_ID_UNIQUE", "STATX_SUBVOL", "STATX_WRITE_ATOMIC"}
print(sorted(name for name in dir(os) if not name.startswith("_") and name not in BUILD | {"sys", "Mapping", "MutableMapping"}))
print(sorted(name for name in dir(posix) if not name.startswith("_") and name not in BUILD | {"environ"}))
print(sorted(set(os.__all__) - BUILD))
for names in (os.supports_fd, os.supports_dir_fd, os.supports_follow_symlinks, os.supports_effective_ids):
    print(sorted(function.__name__ for function in names))
print(os.PathLike[str], os.DirEntry[bytes], os.GenericAlias)
print([name for name in posix.__dict__ if name not in vars(os) and not name.startswith("_") and name != "environ"])
print(os.stat_result, os.statvfs_result, os.terminal_size, os.uname_result, os.times_result, os.waitid_result)
namespace = {}
exec("from os import *", namespace)
print(sorted(set(os.__all__) - set(namespace)), "fork" in namespace, "popen" in namespace, "sys" in namespace)
