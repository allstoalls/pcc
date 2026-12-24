"""Signal numbers, names and Python signal handlers.

The operating system's handler only records an arrival
(``pcc/runtime/py/freestanding_signal_flags.py``). The main thread runs the
Python handler at the next function entry, loop back edge or return from an
interruptible wait, as CPython runs it between bytecode instructions.

Importing this module gives SIGINT the handler that raises
KeyboardInterrupt. In a program that never imports it, Ctrl-C ends the
process, where CPython would raise KeyboardInterrupt. ``asyncio`` imports it.

Not provided: ``pthread_kill``, ``pthread_sigmask``, ``sigpending`` and
``sigwait`` raise NotImplementedError, and ``setitimer`` and
``siginterrupt`` are missing. Waiting for a child process or a lock is not
interrupted; the handler runs when the wait ends.
"""
from __future__ import annotations

import os
import sys

from pcc.extern import c_int, c_int64, c_uint32, c_void, extern, c_obj


_signal_disposition: "extern" = extern("pcc_signal_disposition", (c_int64,), c_int64)
_signal_set_disposition: "extern" = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)
_signal_swap_wakeup_fd: "extern" = extern("pcc_signal_swap_wakeup_fd", (c_int64,), c_int64)
_signal_arrive: "extern" = extern("pcc_signal_arrive", (c_int64,), c_void)
_signal_on_main_thread: "extern" = extern("py_signal_on_main_thread", (), c_int64)
_signal_set_deliver: "extern" = extern("py_signal_set_deliver", (c_obj,), c_void)
_signal_set_interrupt_raises: "extern" = extern("py_signal_set_interrupt_raises", (c_int64,), c_void)
_errno_get: "extern" = extern("pcc_errno_get", (), c_int)
_sleep_interruptible: "extern" = extern("pcc_platform_sleep_interruptible_ns", (c_int64,), c_int64)
_alarm: "extern" = extern("alarm", (c_uint32,), c_uint32)


SIG_DFL = 0
SIG_IGN = 1

SIGINT = 2
SIGILL = 4
SIGFPE = 8
SIGSEGV = 11
SIGTERM = 15

if sys.platform != "win32":
    SIGHUP = 1
    SIGQUIT = 3
    SIGTRAP = 5
    SIGABRT = 6
    SIGIOT = SIGABRT
    SIGKILL = 9
    SIGPIPE = 13
    SIGALRM = 14
    SIGTTIN = 21
    SIGTTOU = 22
    SIGXCPU = 24
    SIGXFSZ = 25
    SIGVTALRM = 26
    SIGPROF = 27
    SIGWINCH = 28

if sys.platform.startswith("darwin"):
    SIGEMT = 7
    SIGBUS = 10
    SIGSYS = 12
    SIGURG = 16
    SIGSTOP = 17
    SIGTSTP = 18
    SIGCONT = 19
    SIGCHLD = 20
    SIGCLD = SIGCHLD
    SIGIO = 23
    SIGPOLL = SIGIO
    SIGINFO = 29
    SIGUSR1 = 30
    SIGUSR2 = 31
    NSIG = 32
elif sys.platform.startswith("linux"):
    SIGBUS = 7
    SIGUSR1 = 10
    SIGUSR2 = 12
    SIGSTKFLT = 16
    SIGCHLD = 17
    SIGCLD = SIGCHLD
    SIGCONT = 18
    SIGSTOP = 19
    SIGTSTP = 20
    SIGURG = 23
    SIGIO = 29
    SIGPOLL = SIGIO
    SIGPWR = 30
    SIGSYS = 31
    SIGRTMIN = 34
    SIGRTMAX = 64
    NSIG = 65
elif sys.platform == "win32":
    SIGBREAK = 21
    SIGABRT = 22
    CTRL_C_EVENT = 0
    CTRL_BREAK_EVENT = 1
    NSIG = 23
else:
    raise NotImplementedError("signal has no numbers for " + sys.platform)


def _signal_name(number):
    if sys.platform == "win32":
        return {
            0: "CTRL_C_EVENT",
            1: "CTRL_BREAK_EVENT",
            2: "SIGINT",
            4: "SIGILL",
            8: "SIGFPE",
            11: "SIGSEGV",
            15: "SIGTERM",
            21: "SIGBREAK",
            22: "SIGABRT",
        }.get(number)
    common = {
        1: "SIGHUP",
        2: "SIGINT",
        3: "SIGQUIT",
        4: "SIGILL",
        5: "SIGTRAP",
        6: "SIGABRT",
        8: "SIGFPE",
        9: "SIGKILL",
        11: "SIGSEGV",
        13: "SIGPIPE",
        14: "SIGALRM",
        15: "SIGTERM",
        21: "SIGTTIN",
        22: "SIGTTOU",
        24: "SIGXCPU",
        25: "SIGXFSZ",
        26: "SIGVTALRM",
        27: "SIGPROF",
        28: "SIGWINCH",
    }
    name = common.get(number)
    if name is not None:
        return name
    if sys.platform.startswith("darwin"):
        return {
            7: "SIGEMT",
            10: "SIGBUS",
            12: "SIGSYS",
            16: "SIGURG",
            17: "SIGSTOP",
            18: "SIGTSTP",
            19: "SIGCONT",
            20: "SIGCHLD",
            23: "SIGIO",
            29: "SIGINFO",
            30: "SIGUSR1",
            31: "SIGUSR2",
        }.get(number)
    return {
        7: "SIGBUS",
        10: "SIGUSR1",
        12: "SIGUSR2",
        16: "SIGSTKFLT",
        17: "SIGCHLD",
        18: "SIGCONT",
        19: "SIGSTOP",
        20: "SIGTSTP",
        23: "SIGURG",
        29: "SIGIO",
        30: "SIGPWR",
        31: "SIGSYS",
        34: "SIGRTMIN",
        64: "SIGRTMAX",
    }.get(number)


class Signals:
    """Small IntEnum-compatible view used by Meson's status formatter."""

    def __init__(self, value):
        number = int(value)
        name = _signal_name(number)
        if name is None:
            raise ValueError(str(value) + " is not a valid Signals")
        self._value = number
        self._name = name

    @property
    def name(self):
        return self._name

    @property
    def value(self):
        return self._value

    def __int__(self):
        return self._value

    def __index__(self):
        return self._value

    def __eq__(self, other):
        try:
            return self._value == int(other)
        except (TypeError, ValueError):
            return False

    def __hash__(self):
        return hash(self._value)

    def __repr__(self):
        return "<Signals." + self._name + ": " + str(self._value) + ">"

    def __str__(self):
        return str(self._value)


def valid_signals():
    values = set()
    if sys.platform == "win32":
        return {SIGINT, SIGILL, SIGFPE, SIGSEGV, SIGTERM, SIGBREAK, SIGABRT}
    if sys.platform.startswith("darwin"):
        number = 1
        while number < NSIG:
            values.add(number)
            number += 1
        return values
    number = 1
    while number < 32:
        values.add(number)
        number += 1
    number = 34
    while number < NSIG:
        values.add(number)
        number += 1
    return values


_DESCRIPTIONS = {
    "SIGHUP": "Hangup",
    "SIGINT": "Interrupt",
    "SIGQUIT": "Quit",
    "SIGILL": "Illegal instruction",
    "SIGTRAP": "Trace/breakpoint trap",
    "SIGABRT": "Aborted",
    "SIGBUS": "Bus error",
    "SIGFPE": "Floating point exception",
    "SIGKILL": "Killed",
    "SIGUSR1": "User defined signal 1",
    "SIGSEGV": "Segmentation fault",
    "SIGUSR2": "User defined signal 2",
    "SIGPIPE": "Broken pipe",
    "SIGALRM": "Alarm clock",
    "SIGTERM": "Terminated",
    "SIGSTKFLT": "Stack fault",
    "SIGCHLD": "Child exited",
    "SIGCONT": "Continued",
    "SIGSTOP": "Stopped (signal)",
    "SIGTSTP": "Stopped",
    "SIGTTIN": "Stopped (tty input)",
    "SIGTTOU": "Stopped (tty output)",
    "SIGURG": "Urgent I/O condition",
    "SIGXCPU": "CPU time limit exceeded",
    "SIGXFSZ": "File size limit exceeded",
    "SIGVTALRM": "Virtual timer expired",
    "SIGPROF": "Profiling timer expired",
    "SIGWINCH": "Window changed",
    "SIGIO": "I/O possible",
    "SIGPWR": "Power failure",
    "SIGSYS": "Bad system call",
}

# Where Darwin's text differs from the GNU C library's. It also appends the
# number to every description.
_DARWIN_DESCRIPTIONS = {
    "SIGTRAP": "Trace/BPT trap",
    "SIGABRT": "Abort trap",
    "SIGEMT": "EMT trap",
    "SIGSTOP": "Suspended (signal)",
    "SIGTSTP": "Suspended",
    "SIGXCPU": "Cputime limit exceeded",
    "SIGXFSZ": "Filesize limit exceeded",
    "SIGWINCH": "Window size changes",
    "SIGINFO": "Information request",
}


def strsignal(signalnum):
    number = _signal_number(signalnum)
    name = _signal_name(number)
    if sys.platform == "darwin":
        text = _DARWIN_DESCRIPTIONS.get(name)
        if text is None:
            text = _DESCRIPTIONS.get(name)
        if text is None:
            return "Unknown signal: " + str(number)
        return text + ": " + str(number)
    if sys.platform == "win32" and number == SIGFPE:
        return "Floating-point exception"
    text = _DESCRIPTIONS.get(name)
    if text is None and sys.platform == "win32":
        return None
    if text is None:
        if name is None and number < 34:
            return "Unknown signal " + str(number)
        return "Real-time signal " + str(number - 34)
    return text


def _signal_number(signalnum):
    number = int(signalnum)
    if number < 1 or number >= NSIG:
        raise ValueError("signal number out of range")
    return number


# The handler registered for each signal whose handler this program set.
_handlers = {}


def _deliver(number):
    """Called by the runtime on the main thread for a signal that arrived."""
    handler = _handlers.get(number)
    if callable(handler):
        try:
            frame = sys._getframe(1)
        except ValueError:
            frame = None
        handler(number, frame)


def _run_waiting_handlers():
    """A function entry is a point where waiting handlers run."""


def default_int_handler(signalnum, frame):
    """The default handler for SIGINT installed by Python.

    It raises KeyboardInterrupt.
    """
    raise KeyboardInterrupt


def _install(number, handler):
    if handler == SIG_DFL:
        disposition = 0
    elif handler == SIG_IGN:
        disposition = 1
    else:
        disposition = 2
    if _signal_set_disposition(number, disposition) != 0:
        error = _errno_get()
        raise OSError(error, os.strerror(error))
    _handlers[number] = handler
    if number == SIGINT:
        _signal_set_interrupt_raises(1 if handler is default_int_handler else 0)


def signal(signalnum, handler):
    """Set the action for the given signal and return the previous one.

    The action is SIG_DFL, SIG_IGN or a callable. A callable is called with
    the signal number and the interrupted stack frame.
    """
    number = int(signalnum)
    if handler != SIG_DFL and handler != SIG_IGN and not callable(handler):
        raise TypeError(
            "signal handler must be signal.SIG_IGN, signal.SIG_DFL, or a callable object"
        )
    if not _signal_on_main_thread():
        raise ValueError("signal only works in main thread of the main interpreter")
    if sys.platform == "win32" and number not in valid_signals():
        raise ValueError("invalid signal value")
    previous = getsignal(number)
    _run_waiting_handlers()
    _install(number, handler)
    return previous


def getsignal(signalnum):
    """The current action: SIG_DFL, SIG_IGN, a callable, or None if unknown."""
    number = _signal_number(signalnum)
    if number in _handlers:
        return _handlers[number]
    disposition = _signal_disposition(number)
    if disposition == 0:
        return SIG_DFL
    if disposition == 1:
        return SIG_IGN
    return None


def raise_signal(signalnum):
    """Send a signal to the calling process and run its handler."""
    number = int(signalnum)
    if number > 0 and number < NSIG and _signal_disposition(number) == 2:
        _signal_arrive(number)
    else:
        os.kill(os.getpid(), number)
    _run_waiting_handlers()


def alarm(seconds):
    """Arrange for SIGALRM to arrive after the given number of seconds."""
    if sys.platform == "win32":
        raise NotImplementedError("signal.alarm is not available on Windows")
    value = int(seconds)
    if value < 0 or value > 4294967295:
        raise OverflowError("alarm timeout does not fit unsigned int")
    return _alarm(value)


def pause():
    """Wait until a signal arrives."""
    while _sleep_interruptible(3600 * 1000000000) == 0:
        pass
    _run_waiting_handlers()


def set_wakeup_fd(fd, *, warn_on_full_buffer=True):
    """Set the descriptor that receives each signal's number as one byte.

    Return the previous one, or -1. The descriptor must be non-blocking; a
    byte that does not fit is dropped without the warning CPython prints.
    """
    if not _signal_on_main_thread():
        raise ValueError(
            "set_wakeup_fd only works in main thread of the main interpreter"
        )
    number = int(fd)
    if number != -1:
        os.fstat(number)
    return _signal_swap_wakeup_fd(number)


def pthread_kill(thread_id, signalnum):
    raise NotImplementedError("pthread signal delivery is not yet runtime-owned")


def pthread_sigmask(how, mask):
    raise NotImplementedError("pthread signal masks are not yet runtime-owned")


def sigpending():
    raise NotImplementedError("pending signal sets are not yet runtime-owned")


def sigwait(sigset):
    raise NotImplementedError("synchronous signal waits are not yet runtime-owned")


if sys.implementation.name == "pcc":
    _signal_set_deliver(_deliver)
    if getsignal(SIGINT) == SIG_DFL:
        _install(SIGINT, default_int_handler)


__all__ = [
    "Signals",
    "SIG_DFL",
    "SIG_IGN",
    "NSIG",
    "SIGINT",
    "SIGILL",
    "SIGABRT",
    "SIGFPE",
    "SIGSEGV",
    "SIGTERM",
    "signal",
    "getsignal",
    "valid_signals",
    "strsignal",
    "raise_signal",
    "alarm",
    "pause",
    "default_int_handler",
    "pthread_kill",
    "pthread_sigmask",
    "sigpending",
    "sigwait",
    "set_wakeup_fd",
]

if sys.platform != "win32":
    __all__ += [
        "SIGHUP",
        "SIGQUIT",
        "SIGTRAP",
        "SIGIOT",
        "SIGKILL",
        "SIGPIPE",
        "SIGALRM",
        "SIGTTIN",
        "SIGTTOU",
        "SIGXCPU",
        "SIGXFSZ",
        "SIGVTALRM",
        "SIGPROF",
        "SIGWINCH",
    ]

if sys.platform.startswith("darwin"):
    __all__ += [
        "SIGEMT",
        "SIGBUS",
        "SIGSYS",
        "SIGURG",
        "SIGSTOP",
        "SIGTSTP",
        "SIGCONT",
        "SIGCHLD",
        "SIGCLD",
        "SIGIO",
        "SIGPOLL",
        "SIGINFO",
        "SIGUSR1",
        "SIGUSR2",
    ]
elif sys.platform == "win32":
    __all__ += ["SIGBREAK", "CTRL_C_EVENT", "CTRL_BREAK_EVENT"]
else:
    __all__ += [
        "SIGBUS",
        "SIGUSR1",
        "SIGUSR2",
        "SIGSTKFLT",
        "SIGCHLD",
        "SIGCLD",
        "SIGCONT",
        "SIGSTOP",
        "SIGTSTP",
        "SIGURG",
        "SIGIO",
        "SIGPOLL",
        "SIGPWR",
        "SIGSYS",
        "SIGRTMIN",
        "SIGRTMAX",
    ]
