"""The bundled C headers describe glibc's ABI when the target is Linux.

The expected numbers are what GCC prints for glibc 2.36 on x86-64 and glibc
2.39 on AArch64. The other targets keep their own values.
"""

import sys

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

X86 = "x86_64-unknown-linux-gnu"
ARM = "aarch64-unknown-linux-gnu"
DARWIN = "arm64-apple-darwin"
WINDOWS = "x86_64-pc-windows-msvc"

INCLUDES = "".join("#include <%s>\n" % name for name in (
    "stddef.h", "stdint.h", "inttypes.h", "stdio.h", "stdlib.h", "float.h", "limits.h", "errno.h",
    "fcntl.h", "time.h", "signal.h", "locale.h", "langinfo.h", "dlfcn.h", "pthread.h", "semaphore.h",
    "wchar.h", "wctype.h", "unistd.h", "poll.h", "sys/types.h", "sys/stat.h", "sys/time.h",
    "sys/select.h", "sys/resource.h", "sys/socket.h", "sys/un.h", "sys/wait.h", "netinet/in.h", "netdb.h",
))

# name -> value, or name -> (x86-64, AArch64)
LINUX_CONSTANTS = {
    "O_APPEND": 0o2000, "O_NONBLOCK": 0o4000, "O_CREAT": 0o100, "O_SYNC": 0o4010000,
    "O_DIRECTORY": (0o200000, 0o40000), "O_NOFOLLOW": (0o400000, 0o100000), "O_DIRECT": (0o40000, 0o200000),
    "O_TMPFILE": (0o20200000, 0o20040000), "O_LARGEFILE": 0,
    "F_GETLK": 5, "F_SETLK": 6, "F_SETLKW": 7, "F_RDLCK": 0, "F_WRLCK": 1, "F_UNLCK": 2,
    "F_DUPFD_CLOEXEC": 1030, "AT_FDCWD": -100, "S_IFSOCK": 0o140000,
    "FD_SETSIZE": 1024, "NFDBITS": 64, "RLIMIT_NOFILE": 7,
    "AF_UNIX": 1, "AF_INET6": 10, "SOL_SOCKET": 1, "SO_REUSEADDR": 2, "SO_REUSEPORT": 15, "SO_ERROR": 4,
    "SO_KEEPALIVE": 9, "MSG_NOSIGNAL": 0x4000, "IPV6_V6ONLY": 26, "AI_ADDRCONFIG": 0x20, "EAI_NONAME": -2,
    "LC_CTYPE": 0, "LC_NUMERIC": 1, "LC_TIME": 2, "LC_COLLATE": 3, "LC_MONETARY": 4, "LC_MESSAGES": 5, "LC_ALL": 6,
    "CODESET": 14, "RTLD_LOCAL": 0, "RTLD_GLOBAL": 256, "RTLD_NOW": 2,
    "BUFSIZ": 8192, "FOPEN_MAX": 16, "FILENAME_MAX": 4096, "L_tmpnam": 20,
    "PATH_MAX": 4096, "NAME_MAX": 255, "STDERR_FILENO": 2, "_SC_OPEN_MAX": 4, "POLLRDHUP": 0x2000,
    "ESRCH": 3, "EDOM": 33, "ENOTEMPTY": 39, "ELOOP": 40, "EILSEQ": 84, "ENOTSUP": 95, "EADDRINUSE": 98,
    "ECONNRESET": 104, "ENOTCONN": 107, "ESTALE": 116, "EHWPOISON": 133,
    "SIGCONT": 18, "SIGSTOP": 19, "SIGIO": 29, "NSIG": 65, "SA_RESTART": 0x10000000,
    "INT_FAST16_MAX": 2**63 - 1, "INT_FAST32_MAX": 2**63 - 1, "UINT_FAST16_MAX": 2**64 - 1,
    "LDBL_MANT_DIG": (64, 113), "LDBL_DIG": (18, 33), "LDBL_DECIMAL_DIG": (21, 36), "DECIMAL_DIG": (21, 36),
    "LDBL_MAX_EXP": 16384, "LDBL_MIN_EXP": -16381, "LDBL_MAX_10_EXP": 4932, "LDBL_MIN_10_EXP": -4931,
    "WIFEXITED(0x2a00)": 1, "WEXITSTATUS(0x2a00)": 42, "WIFSIGNALED(0x8b)": 1, "WTERMSIG(0x8b)": 11,
    "WCOREDUMP(0x8b)": 128, "WCOREDUMP(0x0b)": 0, "WIFSTOPPED(0x137f)": 1, "WSTOPSIG(0x137f)": 19,
    "WIFSIGNALED(0x137f)": 0, "WIFEXITED(0x137f)": 0, "WIFCONTINUED(0xffff)": 1, "WIFSTOPPED(0x0b)": 0,
}
LINUX_SIZES = {
    "dev_t": 8, "ino_t": 8, "mode_t": 4, "nlink_t": (8, 4), "uid_t": 4, "gid_t": 4, "blksize_t": (8, 4),
    "blkcnt_t": 8, "useconds_t": 4, "suseconds_t": 8, "timer_t": 8, "caddr_t": 8, "rlim_t": 8, "fd_mask": 8,
    "__off_t": 8, "__loff_t": 8, "__dev_t": 8, "sa_family_t": 2, "wctype_t": 8, "mbstate_t": 8, "fpos_t": 16,
    "div_t": 8, "ldiv_t": 16, "lldiv_t": 16, "imaxdiv_t": 16, "sem_t": 32, "stack_t": 24, "siginfo_t": 128,
    "FILE": 216, "max_align_t": 32, "int_fast8_t": 1, "int_fast16_t": 8, "uint_fast32_t": 8,
    "pthread_t": 8, "pthread_attr_t": (56, 64), "pthread_mutex_t": (40, 48), "pthread_cond_t": 48,
    "pthread_mutexattr_t": (4, 8), "pthread_condattr_t": (4, 8), "pthread_key_t": 4, "pthread_once_t": 4,
    "pthread_rwlock_t": 56, "pthread_rwlockattr_t": 8, "pthread_barrier_t": 32, "pthread_barrierattr_t": (4, 8),
    "struct stat": (144, 128), "struct flock": 32, "struct timeval": 16, "struct rusage": 144, "fd_set": 128,
    "struct sigaction": 152, "struct sockaddr_storage": 128, "struct msghdr": 56, "struct cmsghdr": 16,
    "struct sockaddr_in": 16, "struct sockaddr_in6": 28, "struct sockaddr_un": 110, "struct addrinfo": 48,
    "struct rlimit": 16, "struct iovec": 16,
}
LINUX_OFFSETS = {
    "struct stat": {
        "st_dev": 0, "st_ino": 8, "st_nlink": (16, 20), "st_mode": (24, 16), "st_uid": (28, 24), "st_gid": (32, 28),
        "st_rdev": (40, 32), "st_size": 48, "st_blksize": 56, "st_blocks": 64,
        "st_atime": 72, "st_mtime": 88, "st_ctime": 104, "st_mtim": 88,
    },
    "struct flock": {"l_type": 0, "l_whence": 2, "l_start": 8, "l_len": 16, "l_pid": 24},
    "struct timeval": {"tv_usec": 8},
    "struct sigaction": {"sa_handler": 0, "sa_sigaction": 0, "sa_mask": 8, "sa_flags": 136, "sa_restorer": 144},
    "siginfo_t": {"si_signo": 0, "si_errno": 4, "si_code": 8, "si_pid": 16, "si_uid": 20, "si_status": 24,
                  "si_addr": 16, "si_value": 24, "si_band": 16, "si_fd": 24},
    "struct sockaddr_storage": {"ss_family": 0},
    "struct sockaddr_in": {"sin_family": 0, "sin_port": 2, "sin_addr": 4, "sin_zero": 8},
    "struct sockaddr_in6": {"sin6_family": 0, "sin6_port": 2, "sin6_flowinfo": 4, "sin6_addr": 8, "sin6_scope_id": 24},
    "struct sockaddr_un": {"sun_family": 0, "sun_path": 2},
    "struct addrinfo": {"ai_addrlen": 16, "ai_addr": 24, "ai_canonname": 32, "ai_next": 40},
}
LINUX_ALIGNMENTS = {"struct in6_addr": 4, "mbstate_t": 4, "div_t": 4, "pthread_mutexattr_t": 4, "sem_t": 8}
LINUX_UNSIGNED = ("dev_t", "mode_t", "nlink_t", "uid_t", "gid_t", "useconds_t", "rlim_t", "wctype_t", "sa_family_t")
LINUX_ABSENT = ("O_BINARY", "F_FULLFSYNC", "S_IFWHT", "SO_NOSIGPIPE", "EAUTH")

DARWIN_CONSTANTS = {
    "O_APPEND": 8, "O_NONBLOCK": 4, "O_CREAT": 0x200, "O_CLOEXEC": 0x1000000, "F_GETLK": 7, "F_SETLK": 8,
    "F_RDLCK": 1, "F_WRLCK": 3, "F_FULLFSYNC": 51, "S_IFWHT": 0o160000, "AF_INET6": 30, "SOL_SOCKET": 0xffff,
    "SO_REUSEADDR": 4, "SO_ERROR": 0x1007, "SO_NOSIGPIPE": 0x1022, "MSG_NOSIGNAL": 0x80000,
    "LC_ALL": 0, "LC_COLLATE": 1, "LC_CTYPE": 2, "LC_TIME": 5, "RTLD_GLOBAL": 8, "RTLD_LOCAL": 4,
    "BUFSIZ": 1024, "L_tmpnam": 1024, "INT_FAST16_MAX": 32767, "INT_FAST32_MAX": 2147483647,
    "LDBL_MANT_DIG": 53, "DECIMAL_DIG": 17, "EAGAIN": 35, "EDEADLK": 11, "ENOSYS": 78, "EAUTH": 80,
    "ENOTSUP": 45, "EOPNOTSUPP": 102, "ETIMEDOUT": 60, "SIGCHLD": 20,
}
DARWIN_SIZES = {
    "dev_t": 4, "mode_t": 2, "nlink_t": 2, "suseconds_t": 4, "sa_family_t": 1, "int_fast16_t": 2, "int_fast32_t": 4,
    "struct stat": 144, "struct flock": 24, "struct timeval": 16, "struct sockaddr_storage": 128,
    "struct sigaction": 16, "struct sockaddr_in": 16, "struct sockaddr_in6": 28,
    # libSystem writes these objects whole.
    "pthread_mutex_t": 64, "pthread_cond_t": 48, "pthread_rwlock_t": 200, "pthread_attr_t": 64,
    "pthread_mutexattr_t": 16, "pthread_condattr_t": 16, "pthread_once_t": 16, "pthread_key_t": 8,
    "mbstate_t": 128, "fpos_t": 8, "fd_set": 128, "siginfo_t": 104, "stack_t": 24, "rlim_t": 8, "div_t": 8, "lldiv_t": 16,
}
DARWIN_OFFSETS = {
    "struct stat": {"st_mode": 4, "st_nlink": 6, "st_ino": 8, "st_mtime": 48, "st_size": 96, "st_blksize": 112},
    "struct flock": {"l_start": 0, "l_type": 20}, "struct sockaddr_in": {"sin_family": 1, "sin_port": 2},
    "struct sockaddr_storage": {"ss_family": 1}, "struct addrinfo": {"ai_canonname": 24, "ai_addr": 32},
}
# The runtime has Linux's error numbers on Windows as well.
WINDOWS_CONSTANTS = {"O_APPEND": 8, "O_BINARY": 0, "BUFSIZ": 1024, "INT_FAST16_MAX": 32767, "EAGAIN": 11, "LC_ALL": 0}
WINDOWS_SIZES = {
    "mode_t": 2, "pthread_mutex_t": 8, "fpos_t": 8, "mbstate_t": 8, "long": 4, "int_fast32_t": 4,
    "off_t": 8, "div_t": 8, "ldiv_t": 8, "lldiv_t": 16,
}


def _object(source, target):
    evaluator = CEvaluator(backend="self", target_triple=target)
    units = evaluator.compile_translation_units(
        [TranslationUnit("headers.c", "headers.c", source)], use_system_cpp=False, use_compile_cache=False,
    )
    return emit_owned_object(units[0][1], target)


def _checks(constants, sizes, offsets, index=0):
    def pick(value):
        return value[index] if isinstance(value, tuple) else value

    lines = []
    for name, value in constants.items():
        value = pick(value)
        text = "%dULL" % value if value >= 2**63 else str(value)
        lines.append('_Static_assert((%s) == %s, "%s");' % (name, text, name))
    for name, value in sizes.items():
        lines.append('_Static_assert(sizeof(%s) == %d, "sizeof %s");' % (name, pick(value), name))
    for record, fields in offsets.items():
        for field, value in fields.items():
            lines.append('_Static_assert(offsetof(%s, %s) == %d, "%s.%s");' % (record, field, pick(value), record, field))
    return lines


@pytest.mark.parametrize("target", (X86, ARM))
def test_linux_headers_match_glibc(target):
    lines = _checks(LINUX_CONSTANTS, LINUX_SIZES, LINUX_OFFSETS, 0 if target == X86 else 1)
    for name, value in LINUX_ALIGNMENTS.items():
        lines.append('_Static_assert(_Alignof(%s) == %d, "alignment of %s");' % (name, value, name))
    for name in LINUX_UNSIGNED:
        lines.append('_Static_assert((%s)-1 > (%s)0, "%s is unsigned");' % (name, name, name))
    for name in LINUX_ABSENT:
        lines.append("#ifdef %s\n#error %s is not a Linux name\n#endif" % (name, name))
    lines.append('_Static_assert(sizeof(PRIdFAST16) == 3 && sizeof(SCNxFAST32) == 3, "fast formats");')
    assert _object(INCLUDES + "\n".join(lines) + "\nint main(void) { return 0; }\n", target)


@pytest.mark.parametrize("target,constants,sizes,offsets", (
    (DARWIN, DARWIN_CONSTANTS, DARWIN_SIZES, DARWIN_OFFSETS),
    (WINDOWS, WINDOWS_CONSTANTS, WINDOWS_SIZES, {}),
), ids=("darwin", "windows"))
def test_other_targets_keep_their_values(target, constants, sizes, offsets):
    lines = _checks(constants, sizes, offsets)
    assert _object(INCLUDES + "\n".join(lines) + "\nint main(void) { return 0; }\n", target)


@pytest.mark.parametrize("target", (X86, ARM))
def test_long_double_limits_stay_usable(target):
    # The AArch64 backend has no binary128 values yet. Programs that compare a
    # double with these limits still have to compile there.
    assert _object("""
#include <float.h>
int fits(double value) { return value <= (double)LDBL_MAX && value >= -(double)LDBL_MAX; }
double smallest(void) { return (double)LDBL_MIN + (double)LDBL_EPSILON; }
int main(void) { return !fits(1.0); }
""", target)


USES = r"""
#include <fcntl.h>
#include <pthread.h>
#include <signal.h>
#include <string.h>
#include <sys/select.h>
#include <sys/stat.h>
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static struct { char before; pthread_cond_t ready; char after; } shared = {1, PTHREAD_COND_INITIALIZER, 2};
static void ignore(int number) { (void)number; }
int main(void) {
    fd_set first, second;
    struct sigaction action = {.sa_handler = ignore, .sa_flags = 1};
    int fd, bits = 0;
    FD_ZERO(&first);
    second = first;
    FD_SET(0, &first); FD_SET(31, &first); FD_SET(63, &first); FD_SET(64, &first); FD_SET(1023, &first);
    for (fd = 0; fd < FD_SETSIZE; fd++) {
        bits += FD_ISSET(fd, &first);
        if (FD_ISSET(fd, &second)) return 1;
    }
    if (bits != 5) return 2;
    FD_CLR(1023, &first);
    if (FD_ISSET(1023, &first) || !FD_ISSET(64, &first)) return 3;
    if (pthread_mutex_lock(&lock) || pthread_mutex_trylock(&lock) == 0 || pthread_mutex_unlock(&lock)) return 4;
    if (shared.before != 1 || shared.after != 2 || pthread_cond_signal(&shared.ready)) return 5;
    if (action.sa_handler != ignore || action.sa_flags != 1 || (void *)action.sa_sigaction != (void *)ignore) return 6;
    return 0;
}
"""


@pytest.mark.pcc_gate(probe=lambda: sys.platform.startswith("linux"))
def test_linux_headers_run():
    from tests.owned_c_execution import compile_and_run_owned_c

    result = compile_and_run_owned_c(USES)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
