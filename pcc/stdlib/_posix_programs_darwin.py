"""The macOS side of the calls of ``_posix_programs``."""

import _posixcall as _k
from _posix_darwin import _filled_name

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
POSIX_SPAWN_DUP2 = 2
POSIX_SPAWN_OPEN = 0
P_ALL = 0
P_PGID = 2
P_PID = 1
WCONTINUED = 16
WEXITED = 4
WNOHANG = 1
WNOWAIT = 32
WSTOPPED = 8
WUNTRACED = 2


def _pseudo_terminal_name(fd):
    return _filled_name(1016, fd)


def _prepare_pseudo_terminal(fd):
    _k.check(_k.call(1018, fd, 0, 0, 0, 0, 0))
    _k.check(_k.call(1019, fd, 0, 0, 0, 0, 0))
