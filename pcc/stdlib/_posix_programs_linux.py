"""The Linux side of the calls of ``_posix_programs``."""
from pcc.unsafe import load_i32, stack_alloc

import _posixcall as _k

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

CLD_CONTINUED = 6
CLD_DUMPED = 3
CLD_EXITED = 1
CLD_KILLED = 2
CLD_STOPPED = 5
CLD_TRAPPED = 4
POSIX_SPAWN_CLOSE = 1
POSIX_SPAWN_CLOSEFROM = 3
POSIX_SPAWN_DUP2 = 2
POSIX_SPAWN_OPEN = 0
P_ALL = 0
P_PGID = 2
P_PID = 1
P_PIDFD = 3
WCONTINUED = 8
WEXITED = 4
WNOHANG = 1
WNOWAIT = 16777216
WSTOPPED = 2
WUNTRACED = 2


def _pseudo_terminal_name(fd):
    number = stack_alloc(8)
    _k.check(_k.call(16, fd, 0x80045430, number, 0, 0, 0))  # TIOCGPTN
    return "/dev/pts/" + str(load_i32(number, 0))


def _prepare_pseudo_terminal(fd):
    _k.check(_k.call(1019, fd, 0, 0, 0, 0, 0))
