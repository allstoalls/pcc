"""Numbered POSIX calls over libSystem.

``pcc_posix_call`` performs the operation ``number`` and returns its result,
or a negative errno. An operation that Linux has as a system call bears its
x86-64 number here too, so ``pcc.stdlib.posix`` names one number for both
systems; ``freestanding_linux_posix`` is the other side. The numbers from 1000
are operations without such a system call. A pointer is passed as its address.

The errno is read in the same function as the call, so no other use of the C
library by this thread comes between them.
"""

from pcc import i64
from pcc.extern import (
    c_abi_export, c_int, c_int32, c_int64, c_ptr, c_uint16, c_uint32, c_void,
    extern,
)
from pcc.unsafe import (
    cstr, darwin_errno_location, global_addr, int_to_ptr, load_i8, load_i32, load_i64, open_file_flags,
    ptr_is_null, ptr_to_int, socket_open, socket_recvfrom, socket_sendto,
    stack_alloc, store_i32, store_i64, target_sys_platform,
)

__pcc_freestanding__ = True

read_c = extern("read", (c_int32, c_ptr, c_int64), c_int64)
write_c = extern("write", (c_int32, c_ptr, c_int64), c_int64)
close_c = extern("close", (c_int32,), c_int32)
lseek_c = extern("lseek", (c_int32, c_int64, c_int32), c_int64)
pipe_c = extern("pipe", (c_ptr,), c_int32)
ioctl_c = extern("ioctl", (c_int32, c_int64), c_int32, variadic=True)
pread_c = extern("pread", (c_int32, c_ptr, c_int64, c_int64), c_int64)
pwrite_c = extern("pwrite", (c_int32, c_ptr, c_int64, c_int64), c_int64)
readv_c = extern("readv", (c_int32, c_ptr, c_int32), c_int64)
writev_c = extern("writev", (c_int32, c_ptr, c_int32), c_int64)
preadv_c = extern("preadv", (c_int32, c_ptr, c_int32, c_int64), c_int64)
pwritev_c = extern("pwritev", (c_int32, c_ptr, c_int32, c_int64), c_int64)
sched_yield_c = extern("sched_yield", (), c_int32)
dup_c = extern("dup", (c_int32,), c_int32)
dup2_c = extern("dup2", (c_int32, c_int32), c_int32)
fcntl_c = extern("fcntl", (c_int32, c_int32), c_int32, variadic=True)
fork_c = extern("fork", (), c_int32)
execve_c = extern("execve", (c_ptr, c_ptr, c_ptr), c_int32)
wait4_c = extern("wait4", (c_int32, c_ptr, c_int32, c_ptr), c_int32)
waitid_c = extern("waitid", (c_int32, c_uint32, c_ptr, c_int32), c_int32)
kill_c = extern("kill", (c_int32, c_int32), c_int32)
flock_c = extern("flock", (c_int32, c_int32), c_int32)
fsync_c = extern("fsync", (c_int32,), c_int32)
truncate_c = extern("truncate", (c_ptr, c_int64), c_int32)
ftruncate_c = extern("ftruncate", (c_int32, c_int64), c_int32)
chdir_c = extern("chdir", (c_ptr,), c_int32)
fchdir_c = extern("fchdir", (c_int32,), c_int32)
fchmod_c = extern("fchmod", (c_int32, c_uint16), c_int32)
fchown_c = extern("fchown", (c_int32, c_uint32, c_uint32), c_int32)
umask_c = extern("umask", (c_uint16,), c_int32)
getrusage_c = extern("getrusage", (c_int32, c_ptr), c_int32)
getrlimit_c = extern("getrlimit", (c_int32, c_ptr), c_int32)
times_c = extern("times", (c_ptr,), c_int64)
getuid_c = extern("getuid", (), c_int32)
getgid_c = extern("getgid", (), c_int32)
geteuid_c = extern("geteuid", (), c_int32)
getegid_c = extern("getegid", (), c_int32)
setuid_c = extern("setuid", (c_uint32,), c_int32)
setgid_c = extern("setgid", (c_uint32,), c_int32)
seteuid_c = extern("seteuid", (c_uint32,), c_int32)
setegid_c = extern("setegid", (c_uint32,), c_int32)
setreuid_c = extern("setreuid", (c_uint32, c_uint32), c_int32)
setregid_c = extern("setregid", (c_uint32, c_uint32), c_int32)
setpgid_c = extern("setpgid", (c_int32, c_int32), c_int32)
getppid_c = extern("getppid", (), c_int32)
pthread_attr_init_c = extern("pthread_attr_init", (c_ptr,), c_int32)
pthread_attr_setstacksize_c = extern("pthread_attr_setstacksize", (c_ptr, c_int64), c_int32)
pthread_attr_destroy_c = extern("pthread_attr_destroy", (c_ptr,), c_int32)
pthread_get_stackaddr_np_c = extern("pthread_get_stackaddr_np", (c_int64,), c_ptr)
pthread_get_stacksize_np_c = extern("pthread_get_stacksize_np", (c_int64,), c_int64)
pthread_create_c = extern("pthread_create", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
getpgrp_c = extern("getpgrp", (), c_int32)
getpgid_c = extern("getpgid", (c_int32,), c_int32)
getsid_c = extern("getsid", (c_int32,), c_int32)
setsid_c = extern("setsid", (), c_int32)
getgroups_c = extern("getgroups", (c_int32, c_ptr), c_int32)
setgroups_c = extern("setgroups", (c_int32, c_ptr), c_int32)
initgroups_c = extern("initgroups", (c_ptr, c_int32), c_int32)
getgrouplist_c = extern("getgrouplist", (c_ptr, c_int32, c_ptr, c_ptr), c_int32)
statvfs_c = extern("statvfs", (c_ptr, c_ptr), c_int32)
fstatvfs_c = extern("fstatvfs", (c_int32, c_ptr), c_int32)
getpriority_c = extern("getpriority", (c_int32, c_uint32), c_int32)
setpriority_c = extern("setpriority", (c_int32, c_uint32, c_int32), c_int32)
priority_max_c = extern("sched_get_priority_max", (c_int32,), c_int32)
priority_min_c = extern("sched_get_priority_min", (c_int32,), c_int32)
chroot_c = extern("chroot", (c_ptr,), c_int32)
sync_c = extern("sync", (), c_void)
mkdirat_c = extern("mkdirat", (c_int32, c_ptr, c_uint16), c_int32)
mknodat_c = extern("mknodat", (c_int32, c_ptr, c_uint16, c_int32), c_int32)
mkfifoat_c = extern("mkfifoat", (c_int32, c_ptr, c_uint16), c_int32)
fchownat_c = extern("fchownat", (c_int32, c_ptr, c_uint32, c_uint32, c_int32), c_int32)
fstatat_c = extern("fstatat", (c_int32, c_ptr, c_ptr, c_int32), c_int32)
unlinkat_c = extern("unlinkat", (c_int32, c_ptr, c_int32), c_int32)
renameat_c = extern("renameat", (c_int32, c_ptr, c_int32, c_ptr), c_int32)
linkat_c = extern("linkat", (c_int32, c_ptr, c_int32, c_ptr, c_int32), c_int32)
symlinkat_c = extern("symlinkat", (c_ptr, c_int32, c_ptr), c_int32)
readlinkat_c = extern("readlinkat", (c_int32, c_ptr, c_ptr, c_int64), c_int64)
fchmodat_c = extern("fchmodat", (c_int32, c_ptr, c_uint16, c_int32), c_int32)
faccessat_c = extern("faccessat", (c_int32, c_ptr, c_int32, c_int32), c_int32)
utimensat_c = extern("utimensat", (c_int32, c_ptr, c_ptr, c_int32), c_int32)
futimens_c = extern("futimens", (c_int32, c_ptr), c_int32)
clock_getres_c = extern("clock_getres", (c_int32, c_ptr), c_int32)
clock_gettime_c = extern("clock_gettime", (c_int32, c_ptr), c_int32)
clock_settime_c = extern("clock_settime", (c_int32, c_ptr), c_int32)
getloadavg_c = extern("getloadavg", (c_ptr, c_int32), c_int32)
sysconf_c = extern("sysconf", (c_int32,), c_int64)
sysctlbyname_c = extern("sysctlbyname", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64), c_int32)
mach_host_self_c = extern("mach_host_self", (), c_uint32)
host_statistics64_c = extern("host_statistics64", (c_uint32, c_int32, c_ptr, c_ptr), c_int32)
mach_port_deallocate_c = extern("mach_port_deallocate", (c_uint32, c_uint32), c_int32)
confstr_c = extern("confstr", (c_int32, c_ptr, c_int64), c_int64)
pathconf_c = extern("pathconf", (c_ptr, c_int32), c_int64)
fpathconf_c = extern("fpathconf", (c_int32, c_int32), c_int64)
getlogin_c = extern("getlogin_r", (c_ptr, c_int64), c_int32)
fdopendir_c = extern("fdopendir", (c_int32,), c_ptr)
readdir_c = extern("readdir", (c_ptr,), c_ptr)
rewinddir_c = extern("rewinddir", (c_ptr,), c_void)
closedir_c = extern("closedir", (c_ptr,), c_int32)
ttyname_c = extern("ttyname_r", (c_int32, c_ptr, c_int64), c_int32)
ptsname_c = extern("ptsname_r", (c_int32, c_ptr, c_int64), c_int32)
posix_openpt_c = extern("posix_openpt", (c_int32,), c_int32)
grantpt_c = extern("grantpt", (c_int32,), c_int32)
unlockpt_c = extern("unlockpt", (c_int32,), c_int32)
login_tty_c = extern("login_tty", (c_int32,), c_int32)
chflags_c = extern("chflags", (c_ptr, c_uint32), c_int32)
lchflags_c = extern("lchflags", (c_ptr, c_uint32), c_int32)
lchmod_c = extern("lchmod", (c_ptr, c_uint16), c_int32)
nice_c = extern("nice", (c_int32,), c_int32)
lockf_c = extern("lockf", (c_int32, c_int32, c_int64), c_int32)
sendfile_c = extern("sendfile", (c_int32, c_int32, c_int64, c_ptr, c_ptr, c_int32), c_int32)
fcopyfile_c = extern("fcopyfile", (c_int32, c_int32, c_ptr, c_uint32), c_int32)
descriptors_c = extern("proc_pidinfo", (c_int32, c_int32, c_int64, c_ptr, c_int32), c_int32)
getpid_c = extern("getpid", (), c_int32)
system_c = extern("system", (c_ptr,), c_int32)
tcgetattr_c = extern("tcgetattr", (c_int32, c_ptr), c_int32)
tcsetattr_c = extern("tcsetattr", (c_int32, c_int32, c_ptr), c_int32)
tcsendbreak_c = extern("tcsendbreak", (c_int32, c_int32), c_int32)
tcdrain_c = extern("tcdrain", (c_int32,), c_int32)
tcflush_c = extern("tcflush", (c_int32, c_int32), c_int32)
tcflow_c = extern("tcflow", (c_int32, c_int32), c_int32)
# sigprocmask changes the mask of every thread there.
pthread_sigmask_c = extern("pthread_sigmask", (c_int32, c_ptr, c_ptr), c_int32)
sigpending_c = extern("sigpending", (c_ptr,), c_int32)
sigsuspend_c = extern("sigsuspend", (c_ptr,), c_int32)
sigwait_c = extern("sigwait", (c_ptr, c_ptr), c_int32)
siginterrupt_c = extern("siginterrupt", (c_int32, c_int32), c_int32)
getitimer_c = extern("getitimer", (c_int32, c_ptr), c_int32)
setitimer_c = extern("setitimer", (c_int32, c_ptr, c_ptr), c_int32)
alarm_c = extern("alarm", (c_uint32,), c_int32)
pause_c = extern("pause", (), c_int32)
setrlimit_c = extern("setrlimit", (c_int32, c_ptr), c_int32)
sigaction_c = extern("sigaction", (c_int, c_ptr, c_ptr), c_int)
poll_c = extern("poll", (c_ptr, c_uint32, c_int32), c_int32)
select_c = extern("select", (c_int32, c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
kqueue_c = extern("kqueue", (), c_int32)
kevent_c = extern("kevent", (c_int32, c_ptr, c_int32, c_ptr, c_int32, c_ptr), c_int32)
connect_c = extern("connect", (c_int64, c_ptr, c_int), c_int)
accept_c = extern("accept", (c_int64, c_ptr, c_ptr), c_int64)
sendmsg_c = extern("sendmsg", (c_int32, c_ptr, c_int32), c_int64)
recvmsg_c = extern("recvmsg", (c_int32, c_ptr, c_int32), c_int64)
shutdown_c = extern("shutdown", (c_int64, c_int), c_int)
bind_c = extern("bind", (c_int64, c_ptr, c_int), c_int)
listen_c = extern("listen", (c_int64, c_int), c_int)
getsockname_c = extern("getsockname", (c_int64, c_ptr, c_ptr), c_int)
getpeername_c = extern("getpeername", (c_int64, c_ptr, c_ptr), c_int)
socketpair_c = extern("socketpair", (c_int32, c_int32, c_int32, c_ptr), c_int32)
setsockopt_c = extern("setsockopt", (c_int64, c_int, c_int, c_ptr, c_int), c_int)
getsockopt_c = extern("getsockopt", (c_int64, c_int, c_int, c_ptr, c_ptr), c_int)
gethostname_c = extern("gethostname", (c_ptr, c_int64), c_int32)
sethostname_c = extern("sethostname", (c_ptr, c_int32), c_int32)
getaddrinfo_c = extern("getaddrinfo", (c_ptr, c_ptr, c_ptr, c_ptr), c_int32)
getnameinfo_c = extern("getnameinfo", (c_ptr, c_uint32, c_ptr, c_uint32, c_ptr, c_uint32, c_int32), c_int32)
gethostbyname_c = extern("gethostbyname", (c_ptr,), c_ptr)
gethostbyaddr_c = extern("gethostbyaddr", (c_ptr, c_uint32, c_int32), c_ptr)
sigaltstack_c = extern("sigaltstack", (c_ptr, c_ptr), c_int32)
pthread_self_c = extern("pthread_self", (), c_int64)
pthread_kill_c = extern("pthread_kill", (c_int64, c_int32), c_int32)
pthread_threadid_np_c = extern("pthread_threadid_np", (c_int64, c_ptr), c_int32)
pthread_setname_np_c = extern("pthread_setname_np", (c_ptr,), c_int32)
mmap_c = extern("mmap", (c_int64, c_int64, c_int32, c_int32, c_int32, c_int64), c_int64)
munmap_c = extern("munmap", (c_int64, c_int64), c_int32)
msync_c = extern("msync", (c_int64, c_int64, c_int32), c_int32)
madvise_c = extern("madvise", (c_int64, c_int64, c_int32), c_int32)


@c_abi_export("pcc_darwin_posix_result")
def _result(value: i64) -> i64:
    """``value``, or the negative errno when the C function reported failure."""
    if value >= 0:
        return value
    return 0 - load_i32(darwin_errno_location(), 0)


@c_abi_export("pcc_darwin_posix_value")
def _value(value: i64, output) -> i64:
    """Store a result that may itself be negative; the caller cleared errno."""
    store_i64(output, 0, value)
    if value == -1:
        return 0 - load_i32(darwin_errno_location(), 0)
    return 0


@c_abi_export("pcc_darwin_posix_file_call")
def _file_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    """The calls whose first operand is a descriptor and that transfer data."""
    result: i64 = 0
    if number == 0:
        result = read_c(a, int_to_ptr(b), c)
    elif number == 1:
        result = write_c(a, int_to_ptr(b), c)
    elif number == 3:
        result = close_c(a)
    elif number == 8:
        result = lseek_c(a, b, c)
    elif number == 9:
        result = mmap_c(a, b, c, d, e, f)
    elif number == 11:
        result = munmap_c(a, b)
    elif number == 16:
        result = ioctl_c(a, b, c)
    elif number == 17:
        result = pread_c(a, int_to_ptr(b), c, d)
    elif number == 18:
        result = pwrite_c(a, int_to_ptr(b), c, d)
    elif number == 19:
        result = readv_c(a, int_to_ptr(b), c)
    elif number == 20:
        result = writev_c(a, int_to_ptr(b), c)
    elif number == 22:
        result = pipe_c(int_to_ptr(a))
    elif number == 24:
        result = sched_yield_c()
    elif number == 26:
        result = msync_c(a, b, c)
    elif number == 28:
        result = madvise_c(a, b, c)
    elif number == 32:
        result = dup_c(a)
    elif number == 33:
        result = dup2_c(a, b)
    elif number == 39:
        result = getpid_c()
    elif number == 72:
        result = fcntl_c(a, b, c)
    elif number == 73:
        result = flock_c(a, b)
    elif number == 74:
        result = fsync_c(a)
    elif number == 76:
        result = truncate_c(int_to_ptr(a), b)
    elif number == 77:
        result = ftruncate_c(a, b)
    elif number == 80:
        result = chdir_c(int_to_ptr(a))
    elif number == 81:
        result = fchdir_c(a)
    elif number == 91:
        result = fchmod_c(a, b)
    elif number == 93:
        result = fchown_c(a, b, c)
    elif number == 95:
        result = umask_c(a)
        return result & 65535
    else:
        return -78  # ENOSYS
    return _result(result)


@c_abi_export("pcc_darwin_posix_process_call")
def _process_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    result: i64 = 0
    if number == 13:
        result = sigaction_c(a, int_to_ptr(b), int_to_ptr(c))
    elif number == 14:
        return -pthread_sigmask_c(a, int_to_ptr(b), int_to_ptr(c))
    elif number == 34:
        result = pause_c()
    elif number == 36:
        result = getitimer_c(a, int_to_ptr(b))
    elif number == 37:
        result = alarm_c(a)
        return result & 4294967295
    elif number == 38:
        result = setitimer_c(a, int_to_ptr(b), int_to_ptr(c))
    elif number == 57:
        if load_i8(target_sys_platform(), 0) == 105:  # iOS has no child processes
            return -78
        result = fork_c()
    elif number == 59:
        if load_i8(target_sys_platform(), 0) == 105:
            return -78
        result = execve_c(int_to_ptr(a), int_to_ptr(b), int_to_ptr(c))
    elif number == 61:
        result = wait4_c(a, int_to_ptr(b), c, int_to_ptr(d))
    elif number == 62:
        result = kill_c(a, b)
    elif number == 97:
        result = getrlimit_c(a, int_to_ptr(b))
    elif number == 98:
        result = getrusage_c(a, int_to_ptr(b))
    elif number == 100:
        result = times_c(int_to_ptr(a))
    elif number == 102:
        result = getuid_c()
        return result & 4294967295
    elif number == 104:
        result = getgid_c()
        return result & 4294967295
    elif number == 105:
        result = setuid_c(a)
    elif number == 106:
        result = setgid_c(a)
    elif number == 107:
        result = geteuid_c()
        return result & 4294967295
    elif number == 108:
        result = getegid_c()
        return result & 4294967295
    elif number == 109:
        result = setpgid_c(a, b)
    elif number == 110:
        result = getppid_c()
    elif number == 111:
        result = getpgrp_c()
    elif number == 112:
        result = setsid_c()
    elif number == 113:
        result = setreuid_c(a, b)
    elif number == 114:
        result = setregid_c(a, b)
    elif number == 115:
        result = getgroups_c(a, int_to_ptr(b))
    elif number == 116:
        result = setgroups_c(a, int_to_ptr(b))
    elif number == 121:
        result = getpgid_c(a)
    elif number == 124:
        result = getsid_c(a)
    elif number == 127:
        result = sigpending_c(int_to_ptr(a))
    elif number == 130:
        result = sigsuspend_c(int_to_ptr(a))
    elif number == 137:
        result = statvfs_c(int_to_ptr(a), int_to_ptr(b))
    elif number == 138:
        result = fstatvfs_c(a, int_to_ptr(b))
    elif number == 140:
        store_i32(darwin_errno_location(), 0, 0)
        result = getpriority_c(a, b)
        return _value(result, int_to_ptr(c))
    elif number == 141:
        result = setpriority_c(a, b, c)
    elif number == 146:
        result = priority_max_c(a)
    elif number == 147:
        result = priority_min_c(a)
    elif number == 160:
        result = setrlimit_c(a, int_to_ptr(b))
    elif number == 161:
        result = chroot_c(int_to_ptr(a))
    elif number == 162:
        sync_c()
        return 0
    elif number == 227:
        result = clock_settime_c(a, int_to_ptr(b))
    elif number == 228:
        result = clock_gettime_c(a, int_to_ptr(b))
    elif number == 229:
        result = clock_getres_c(a, int_to_ptr(b))
    elif number == 247:
        result = waitid_c(a, b, int_to_ptr(c), d)
    else:
        return -78  # ENOSYS
    return _result(result)


@c_abi_export("pcc_darwin_posix_socket_call")
def _socket_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    result: i64 = 0
    if number == 7:
        result = poll_c(int_to_ptr(a), b, c)
    elif number == 23:
        result = select_c(a, int_to_ptr(b), int_to_ptr(c), int_to_ptr(d), int_to_ptr(e))
    elif number == 41:
        return socket_open(a, b, c)
    elif number == 42:
        result = connect_c(a, int_to_ptr(b), c)
    elif number == 43:
        # The result is a C int; the rest of its register has no meaning.
        result = accept_c(a, int_to_ptr(b), int_to_ptr(c)) & 4294967295
        if result == 4294967295:
            result = -1
    elif number == 44:
        return socket_sendto(a, int_to_ptr(b), c, d, int_to_ptr(e), f)
    elif number == 45:
        return socket_recvfrom(a, int_to_ptr(b), c, d, int_to_ptr(e), int_to_ptr(f))
    elif number == 46:
        result = sendmsg_c(a, int_to_ptr(b), c)
    elif number == 47:
        result = recvmsg_c(a, int_to_ptr(b), c)
    elif number == 48:
        result = shutdown_c(a, b)
    elif number == 49:
        result = bind_c(a, int_to_ptr(b), c)
    elif number == 50:
        result = listen_c(a, b)
    elif number == 51:
        result = getsockname_c(a, int_to_ptr(b), int_to_ptr(c))
    elif number == 52:
        result = getpeername_c(a, int_to_ptr(b), int_to_ptr(c))
    elif number == 53:
        result = socketpair_c(a, b, c, int_to_ptr(d))
    elif number == 54:
        result = setsockopt_c(a, b, c, int_to_ptr(d), e)
    elif number == 55:
        result = getsockopt_c(a, b, c, int_to_ptr(d), int_to_ptr(e))
    elif number == 170:
        result = sethostname_c(int_to_ptr(a), b)
    else:
        return -78  # ENOSYS
    return _result(result)


@c_abi_export("pcc_darwin_posix_path_call")
def _path_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    """The calls that take a path beside a directory descriptor. AT_FDCWD is
    -2 here, and the flags have Darwin's values."""
    result: i64 = 0
    if number == 257:
        return open_file_flags(int_to_ptr(b), c, d, a)
    elif number == 258:
        result = mkdirat_c(a, int_to_ptr(b), c)
    elif number == 259:
        result = mknodat_c(a, int_to_ptr(b), c, d)
    elif number == 260:
        result = fchownat_c(a, int_to_ptr(b), c, d, e)
    elif number == 263:
        result = unlinkat_c(a, int_to_ptr(b), c)
    elif number == 264:
        result = renameat_c(a, int_to_ptr(b), c, int_to_ptr(d))
    elif number == 265:
        result = linkat_c(a, int_to_ptr(b), c, int_to_ptr(d), e)
    elif number == 266:
        result = symlinkat_c(int_to_ptr(a), b, int_to_ptr(c))
    elif number == 267:
        result = readlinkat_c(a, int_to_ptr(b), int_to_ptr(c), d)
    elif number == 268:
        result = fchmodat_c(a, int_to_ptr(b), c, d)
    elif number == 269:
        result = faccessat_c(a, int_to_ptr(b), c, d)
    elif number == 280:
        if b == 0:
            result = futimens_c(a, int_to_ptr(c))
        else:
            result = utimensat_c(a, int_to_ptr(b), int_to_ptr(c), d)
    elif number == 295:
        result = preadv_c(a, int_to_ptr(b), c, d)
    elif number == 296:
        result = pwritev_c(a, int_to_ptr(b), c, d)
    else:
        return -78  # ENOSYS
    return _result(result)


@c_abi_export("pcc_darwin_posix_library_call")
def _library_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    result: i64 = 0
    if number == 1000:
        result = getloadavg_c(int_to_ptr(a), b)
    elif number == 1001:
        store_i32(darwin_errno_location(), 0, 0)
        return _value(sysconf_c(a), int_to_ptr(b))
    elif number == 1002:
        store_i32(darwin_errno_location(), 0, 0)
        size: i64 = confstr_c(a, int_to_ptr(b), c)
        if size == 0:
            return 0 - load_i32(darwin_errno_location(), 0)
        return size
    elif number == 1003:
        store_i32(darwin_errno_location(), 0, 0)
        return _value(pathconf_c(int_to_ptr(a), b), int_to_ptr(c))
    elif number == 1004:
        store_i32(darwin_errno_location(), 0, 0)
        return _value(fpathconf_c(a, b), int_to_ptr(c))
    elif number == 1005:
        result = seteuid_c(a)
    elif number == 1006:
        result = setegid_c(a)
    elif number == 1007:
        result = initgroups_c(int_to_ptr(a), b)
    elif number == 1008:
        # -1 says that the array is too small, not that the call failed.
        result = getgrouplist_c(int_to_ptr(a), b, int_to_ptr(c), int_to_ptr(d))
        return result
    elif number == 1009:
        result = getlogin_c(int_to_ptr(a), b)
        return 0 - result
    elif number == 1010:
        stream = fdopendir_c(a)
        if ptr_is_null(stream):
            return 0 - load_i32(darwin_errno_location(), 0)
        return ptr_to_int(stream)
    elif number == 1011:
        store_i32(darwin_errno_location(), 0, 0)
        entry = readdir_c(int_to_ptr(a))
        if ptr_is_null(entry):
            return 0 - load_i32(darwin_errno_location(), 0)
        return ptr_to_int(entry)
    elif number == 1012:
        result = closedir_c(int_to_ptr(a))
    elif number == 1013:
        rewinddir_c(int_to_ptr(a))
        return 0
    elif number == 1015:
        result = ttyname_c(a, int_to_ptr(b), c)
        return 0 - result
    elif number == 1016:
        result = ptsname_c(a, int_to_ptr(b), c)
    elif number == 1017:
        result = posix_openpt_c(a)
    elif number == 1018:
        result = grantpt_c(a)
    elif number == 1019:
        result = unlockpt_c(a)
    elif number == 1020:
        result = login_tty_c(a)
    elif number == 1021:
        result = mkfifoat_c(a, int_to_ptr(b), c)
    elif number == 1023:
        result = chflags_c(int_to_ptr(a), b)
    elif number == 1024:
        result = lchflags_c(int_to_ptr(a), b)
    elif number == 1026:
        result = lchmod_c(int_to_ptr(a), b)
    elif number == 1027:
        store_i32(darwin_errno_location(), 0, 0)
        result = nice_c(a)
        return _value(result, int_to_ptr(b))
    elif number == 1028:
        result = lockf_c(a, b, c)
    elif number == 1031:
        # d is the length in and the number of bytes sent out, also on failure.
        result = sendfile_c(a, b, c, int_to_ptr(d), int_to_ptr(e), f)
    elif number == 1034:
        result = system_c(int_to_ptr(a))
    elif number == 1035:
        result = fcopyfile_c(a, b, int_to_ptr(0), c)
    elif number == 1040:
        result = tcgetattr_c(a, int_to_ptr(b))
    elif number == 1041:
        result = tcsetattr_c(a, b, int_to_ptr(c))
    elif number == 1042:
        result = tcsendbreak_c(a, b)
    elif number == 1043:
        result = tcdrain_c(a)
    elif number == 1044:
        result = tcflush_c(a, b)
    elif number == 1045:
        result = tcflow_c(a, b)
    elif number == 1050:
        return _signal_default(a)
    elif number == 1051:
        result = sigwait_c(int_to_ptr(a), int_to_ptr(b))
        return 0 - result
    elif number == 1052:
        result = siginterrupt_c(a, b)
    elif number == 1060:
        return _close_others(a, b, c)
    elif number == 1061:
        # F_SETFD: 0 keeps the descriptor open across an exec.
        result = fcntl_c(a, 2, 0 if b != 0 else 1)
    elif number == 1070:
        result = kqueue_c()
    elif number == 1071:
        result = kevent_c(a, int_to_ptr(b), c, int_to_ptr(d), e, int_to_ptr(f))
    elif number == 1072:
        result = gethostname_c(int_to_ptr(a), b)
    elif number == 1073 or number == 1074:
        # The result is an EAI_ number; EAI_SYSTEM (11) leaves an errno.
        if number == 1073:
            result = getaddrinfo_c(int_to_ptr(a), int_to_ptr(b), int_to_ptr(c), int_to_ptr(d))
        else:
            result = getnameinfo_c(int_to_ptr(a), b, int_to_ptr(c), d, int_to_ptr(e), 32, f)
        if result == 11:
            return 0 - load_i32(darwin_errno_location(), 0)
        return result
    elif number == 1075:
        return ptr_to_int(gethostbyname_c(int_to_ptr(a)))
    elif number == 1076:
        return ptr_to_int(gethostbyaddr_c(int_to_ptr(a), b, c))
    elif number == 1080:
        return _memory_headroom()
    elif number == 1262:
        return _stat_record(a, int_to_ptr(b), c, int_to_ptr(d))
    else:
        return -78  # ENOSYS
    return _result(result)


@c_abi_export("pcc_darwin_posix_memory_headroom")
def _memory_headroom() -> i64:
    """Ordinary worker admission, in bytes. Zero keeps the unknown-host policy."""
    pressure = stack_alloc(4)
    length = stack_alloc(8)
    store_i64(length, 0, 4)
    name = cstr("kern.memorystatus_vm_pressure_level")
    if sysctlbyname_c(name, pressure, length, int_to_ptr(0), 0) != 0:
        return 0
    if load_i64(length, 0) != 4 or load_i32(pressure, 0) != 1:
        return 0
    page_size: i64 = sysconf_c(29)  # _SC_PAGESIZE
    if page_size <= 0 or page_size > 65536:
        return 0

    # mach/host_info.h: HOST_VM_INFO64 (4), REV1_COUNT (38 integer_t).
    # Only the fixed prefix through total_uncompressed_pages is requested.
    stats = stack_alloc(152)
    count = stack_alloc(4)
    store_i32(count, 0, 38)
    host: i64 = mach_host_self_c()
    if host == 0:
        return 0
    status: i64 = host_statistics64_c(host, 4, stats, count)
    task: i64 = load_i32(global_addr("mach_task_self_"), 0)
    if mach_port_deallocate_c(task, host) != 0 or status != 0 or load_i32(count, 0) != 38:
        return 0
    # mach/vm_statistics.h: free_count already includes speculative pages.
    # Limit the inactive estimate to non-speculative file-backed pages.
    # Never add purgeable pages, which can overlap these counts.
    available: i64 = load_i32(stats, 0) & 4294967295
    inactive: i64 = load_i32(stats, 8) & 4294967295
    speculative: i64 = load_i32(stats, 92) & 4294967295
    external: i64 = load_i32(stats, 136) & 4294967295
    if speculative > available or speculative > external:
        return 0
    file_pages: i64 = external - speculative
    if inactive <= file_pages:
        return (available + inactive) * page_size
    return (available + file_pages) * page_size


@c_abi_export("pcc_darwin_posix_signal_default")
def _signal_default(number: i64) -> i64:
    # struct sigaction: the handler, a 32-bit mask and 32-bit flags.
    action = stack_alloc(16)
    store_i64(action, 0, 0)
    store_i64(action, 8, 0)
    result: i64 = sigaction_c(number, action, int_to_ptr(0))
    return _result(result)


@c_abi_export("pcc_system_thread_identity")
def pcc_system_thread_identity() -> i64:
    """The calling thread, for pcc_system_thread_signal."""
    return pthread_self_c()


@c_abi_export("pcc_system_thread_number")
def pcc_system_thread_number() -> i64:
    """The number by which the system's tools show the calling thread."""
    number = stack_alloc(8)
    store_i64(number, 0, 0)
    pthread_threadid_np_c(0, number)
    return load_i64(number, 0)


@c_abi_export("pcc_system_thread_set_name")
def pcc_system_thread_set_name(name: c_ptr) -> i64:
    """Give the calling thread the name that the system's tools show. 0 or a
    negative errno."""
    error: i64 = pthread_setname_np_c(name)
    return 0 - error


@c_abi_export("pcc_system_thread_signal")
def pcc_system_thread_signal(thread: i64, number: i64) -> i64:
    """0 or a negative errno. The thread must not have ended."""
    result: i64 = pthread_kill_c(thread, number)
    return 0 - result


@c_abi_export("pcc_system_alternate_stack")
def pcc_system_alternate_stack(address: i64, size: i64) -> i64:
    """Handlers installed for it run on this memory in the calling thread."""
    stack = stack_alloc(24)
    store_i64(stack, 0, address)
    store_i64(stack, 8, size)
    store_i64(stack, 16, 0)
    result: i64 = sigaltstack_c(stack, int_to_ptr(0))
    return _result(result)


@c_abi_export("pcc_system_action_flags")
def pcc_system_action_flags(action, restart: i64) -> None:
    """SA_ONSTACK with SA_RESTART, or with SA_NODEFER."""
    store_i32(action, 12, 3 if restart != 0 else 17)


@c_abi_export("pcc_darwin_posix_close_others")
def _close_others(start: i64, keep: i64, count: i64) -> i64:
    """Close every descriptor from ``start`` on but the ``count`` 64-bit ones
    at ``keep``. The kernel's own list names the open ones (PROC_PIDLISTFDS,
    pairs of a descriptor and its type)."""
    entries = stack_alloc(16384)
    process: i64 = getpid_c()
    last: i64 = start - 1
    while True:
        size: i64 = descriptors_c(process, 1, 0, entries, 16384)
        if size <= 0:
            return _result(-1)
        highest: i64 = last
        offset: i64 = 0
        while offset < size:
            fd: i64 = load_i32(entries, offset)
            offset = offset + 8
            if fd <= last:
                continue
            if fd > highest:
                highest = fd
            kept: i64 = 0
            index: i64 = 0
            while index < count:
                if load_i64(int_to_ptr(keep), index * 8) == fd:
                    kept = 1
                index = index + 1
            if kept == 0:
                close_c(fd)
        if size < 16384:
            return 0
        if highest == last:
            break
        last = highest
    # More descriptors stay open than the list holds.
    limit = stack_alloc(16)
    result: i64 = getrlimit_c(8, limit)
    if result < 0:
        return _result(result)
    fd = last + 1
    while fd < load_i64(limit, 0) and fd < 1048576:
        close_c(fd)
        fd = fd + 1
    return 0


@c_abi_export("pcc_darwin_posix_stat_record")
def _stat_record(directory: i64, name, flags: i64, record) -> i64:
    """fstatat, written as the record of ``pcc.unsafe.fstat_fields``."""
    status = stack_alloc(144)
    result: i64 = fstatat_c(directory, name, status, flags)
    if result < 0:
        return _result(result)
    store_i64(record, 0, load_i32(status, 4) & 65535)
    store_i64(record, 8, load_i64(status, 8))
    store_i64(record, 16, load_i32(status, 0))
    store_i64(record, 24, (load_i32(status, 4) >> 16) & 65535)
    store_i64(record, 32, load_i32(status, 16) & 4294967295)
    store_i64(record, 40, load_i32(status, 20) & 4294967295)
    store_i64(record, 48, load_i64(status, 96))
    # Access, modification and change time: seconds and nanoseconds each.
    offset: i64 = 0
    while offset < 48:
        store_i64(record, 56 + offset, load_i64(status, 32 + offset))
        offset = offset + 8
    store_i64(record, 104, load_i32(status, 112))
    store_i64(record, 112, load_i64(status, 104))
    store_i64(record, 120, load_i32(status, 24))
    store_i64(record, 128, load_i32(status, 116) & 4294967295)
    store_i64(record, 136, load_i32(status, 120) & 4294967295)
    store_i64(record, 144, load_i64(status, 80))
    store_i64(record, 152, load_i64(status, 88))
    return 0


@c_abi_export("pcc_posix_call")
def pcc_posix_call(number: i64, a: i64, b: i64, c: i64, d: i64, e: i64, f: i64) -> i64:
    if number >= 1000:
        return _library_call(number, a, b, c, d, e, f)
    if number >= 257:
        return _path_call(number, a, b, c, d, e, f)
    result: i64 = _file_call(number, a, b, c, d, e, f)
    if result == -78:
        result = _socket_call(number, a, b, c, d, e, f)
    if result == -78:
        return _process_call(number, a, b, c, d, e, f)
    return result


@c_abi_export("pcc_thread_stack_bounds")
def pcc_thread_stack_bounds(bounds: c_ptr) -> None:
    """The lowest and the highest address of the calling thread's stack."""
    thread: i64 = pthread_self_c()
    high: i64 = ptr_to_int(pthread_get_stackaddr_np_c(thread))
    store_i64(bounds, 0, high - pthread_get_stacksize_np_c(thread))
    store_i64(bounds, 8, high)


@c_abi_export("pcc_os_thread_create")
def pcc_os_thread_create(output: c_ptr, function: c_ptr, argument: c_ptr) -> i64:
    """Start a thread with a stack of 16 MB, like CPython on this system. The
    system's 512 KB do not hold the 1000 calls that a program may nest."""
    store_i32(global_addr("pcc_counts_alone"), 0, 0)
    store_i32(global_addr("pcc_one_runs"), 0, 0)
    store_i32(global_addr("pcc_sole_thread"), 0, -1)
    attributes = stack_alloc(64)
    result: i64 = pthread_attr_init_c(attributes)
    if result != 0:
        return result
    pthread_attr_setstacksize_c(attributes, 16777216)
    result = pthread_create_c(output, attributes, function, argument)
    pthread_attr_destroy_c(attributes)
    return result
