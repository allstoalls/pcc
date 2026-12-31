"""This module provides mechanisms to use signal handlers in Python.

Functions:

alarm() -- cause SIGALRM after a specified time [Unix only]
setitimer() -- cause a signal (described below) after a specified
               float time and the timer may restart then [Unix only]
getitimer() -- get current value of timer [Unix only]
signal() -- set the action for a given signal
getsignal() -- get the signal action for a given signal
pause() -- wait until a signal arrives [Unix only]
default_int_handler() -- default SIGINT handler

signal constants:
SIG_DFL -- used to refer to the system default handler
SIG_IGN -- used to ignore the signal
NSIG -- number of defined signals
SIGINT, SIGTERM, etc. -- signal numbers

itimer constants:
ITIMER_REAL -- decrements in real time, and delivers SIGALRM upon
               expiration
ITIMER_VIRTUAL -- decrements only when the process is executing,
               and delivers SIGVTALRM upon expiration
ITIMER_PROF -- decrements both when the process is executing and
               when the system is executing on behalf of the process.
               Coupled with ITIMER_VIRTUAL, this timer is usually
               used to profile the time spent by the application
               in user and kernel space. SIGPROF is delivered upon
               expiration.


*** IMPORTANT NOTICE ***
A signal handler function is called with two arguments:
the first is the signal number, the second is the interrupted stack frame."""
# CPython 3.15.3's Modules/signalmodule.c. The operating system's handler
# only records an arrival (pcc/runtime/py/freestanding_signal_flags.py). The
# main thread runs the Python handler at the next function entry, loop back
# edge or return from an interruptible wait, as CPython runs it between
# bytecode instructions.
import sys as _sys

from pcc.extern import c_int, c_int64, c_obj, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = True

_disposition = extern("pcc_signal_disposition", (c_int64,), c_int64)
_set_disposition = extern("pcc_signal_set_disposition", (c_int64, c_int64), c_int64)
_swap_wakeup_fd = extern("pcc_signal_swap_wakeup_fd", (c_int64,), c_int64)
_arrive = extern("pcc_signal_arrive", (c_int64,), c_void)
_on_main_thread = extern("py_signal_on_main_thread", (), c_int64)
_set_deliver = extern("py_signal_set_deliver", (c_obj,), c_void)
_set_interrupt_raises = extern("py_signal_set_interrupt_raises", (c_int64,), c_void)
_errno = extern("pcc_errno_get", (), c_int)
_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
_sleep = extern("pcc_platform_sleep_interruptible_ns", (c_int64,), c_int64)
_thread_signal = extern("pcc_thread_signal", (c_int64, c_int64), c_int64)
_monotonic = extern("pcc_platform_monotonic_ns", (), c_int64)

# Tests of sys.platform written out are decided when a program is compiled, so
# that its Windows form does not refer to functions that Windows lacks.

SIG_DFL = 0
SIG_IGN = 1

if _sys.platform == "win32":
    from os import kill as _kill, getpid as _getpid, strerror as _strerror
    from operator import index as _int

    SIGINT = 2
    SIGILL = 4
    SIGFPE = 8
    SIGSEGV = 11
    SIGTERM = 15
    SIGBREAK = 21
    SIGABRT = 22
    CTRL_C_EVENT = 0
    CTRL_BREAK_EVENT = 1
    NSIG = 23
    _VALID = (SIGABRT, SIGBREAK, SIGFPE, SIGILL, SIGINT, SIGSEGV, SIGTERM)
else:
    import _posixcall as _k
    from _posixcall import int_argument as _int, message as _strerror
    from _thread import get_ident as _get_ident
    from pcc.unsafe import load_i32, load_i64, malloc, free, ptr_add, ptr_to_int, store_i64

    SIGHUP = 1
    SIGINT = 2
    SIGQUIT = 3
    SIGILL = 4
    SIGTRAP = 5
    SIGABRT = 6
    SIGIOT = 6
    SIGFPE = 8
    SIGKILL = 9
    SIGSEGV = 11
    SIGPIPE = 13
    SIGALRM = 14
    SIGTERM = 15
    SIGTTIN = 21
    SIGTTOU = 22
    SIGXCPU = 24
    SIGXFSZ = 25
    SIGVTALRM = 26
    SIGPROF = 27
    SIGWINCH = 28
    if _sys.platform in ("darwin", "ios"):
        SIGEMT = 7
        SIGBUS = 10
        SIGSYS = 12
        SIGURG = 16
        SIGSTOP = 17
        SIGTSTP = 18
        SIGCONT = 19
        SIGCHLD = 20
        SIGIO = 23
        SIGINFO = 29
        SIGUSR1 = 30
        SIGUSR2 = 31
        NSIG = 32
        SIG_BLOCK = 1
        SIG_UNBLOCK = 2
        SIG_SETMASK = 3
        _VALID = range(1, 32)
        _NONBLOCK = 4
    else:
        SIGBUS = 7
        SIGUSR1 = 10
        SIGUSR2 = 12
        SIGSTKFLT = 16
        SIGCHLD = 17
        SIGCLD = 17
        SIGCONT = 18
        SIGSTOP = 19
        SIGTSTP = 20
        SIGURG = 23
        SIGIO = 29
        SIGPOLL = 29
        SIGPWR = 30
        SIGSYS = 31
        SIGRTMIN = 34
        SIGRTMAX = 64
        NSIG = 65
        SIG_BLOCK = 0
        SIG_UNBLOCK = 1
        SIG_SETMASK = 2
        # The C library keeps 32 and 33 for itself.
        _VALID = (*range(1, 32), *range(34, 65))
        _NONBLOCK = 2048
    ITIMER_REAL = 0
    ITIMER_VIRTUAL = 1
    ITIMER_PROF = 2

    class ItimerError(OSError):
        pass

    ItimerError.__module__ = "signal"

# The system's descriptions; Darwin adds the number to each.
_DESCRIPTIONS = {
    2: "Interrupt",
    4: "Illegal instruction",
    8: "Floating point exception",
    11: "Segmentation fault",
    15: "Terminated",
}
if _sys.platform == "win32":
    _DESCRIPTIONS[SIGFPE] = "Floating-point exception"
    _DESCRIPTIONS[SIGABRT] = "Aborted"
else:
    _DESCRIPTIONS.update({
        SIGHUP: "Hangup",
        SIGQUIT: "Quit",
        SIGTRAP: "Trace/BPT trap" if _sys.platform in ("darwin", "ios") else "Trace/breakpoint trap",
        SIGABRT: "Abort trap" if _sys.platform in ("darwin", "ios") else "Aborted",
        SIGBUS: "Bus error",
        SIGKILL: "Killed",
        SIGUSR1: "User defined signal 1",
        SIGUSR2: "User defined signal 2",
        SIGPIPE: "Broken pipe",
        SIGALRM: "Alarm clock",
        SIGCHLD: "Child exited",
        SIGCONT: "Continued",
        SIGSTOP: "Suspended (signal)" if _sys.platform in ("darwin", "ios") else "Stopped (signal)",
        SIGTSTP: "Suspended" if _sys.platform in ("darwin", "ios") else "Stopped",
        SIGTTIN: "Stopped (tty input)",
        SIGTTOU: "Stopped (tty output)",
        SIGURG: "Urgent I/O condition",
        SIGXCPU: "Cputime limit exceeded" if _sys.platform in ("darwin", "ios") else "CPU time limit exceeded",
        SIGXFSZ: "Filesize limit exceeded" if _sys.platform in ("darwin", "ios") else "File size limit exceeded",
        SIGVTALRM: "Virtual timer expired",
        SIGPROF: "Profiling timer expired",
        SIGWINCH: "Window size changes" if _sys.platform in ("darwin", "ios") else "Window changed",
        SIGIO: "I/O possible",
        SIGSYS: "Bad system call",
    })
    if _sys.platform in ("darwin", "ios"):
        _DESCRIPTIONS[SIGEMT] = "EMT trap"
        _DESCRIPTIONS[SIGINFO] = "Information request"
    else:
        _DESCRIPTIONS[SIGSTKFLT] = "Stack fault"
        _DESCRIPTIONS[SIGPWR] = "Power failure"


def _number(signalnum):
    number = _int(signalnum)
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
            frame = _sys._getframe(1)
        except ValueError:
            frame = None
        handler(number, frame)


def _run_waiting_handlers():
    """A function entry is a point where waiting handlers run."""


def default_int_handler(signalnum, frame, /):
    """The default handler for SIGINT installed by Python.

It raises KeyboardInterrupt."""
    _int(signalnum)
    raise KeyboardInterrupt


def _install(number, handler, disposition):
    if _set_disposition(number, disposition) != 0:
        error = _errno_public(_errno())
        raise OSError(error, _strerror(error))
    _handlers[number] = handler
    if number == SIGINT:
        _set_interrupt_raises(1 if handler is default_int_handler else 0)


def signal(signalnum, handler, /):
    """Set the action for the given signal.

The action can be SIG_DFL, SIG_IGN, or a callable Python object.
The previous action is returned.  See getsignal() for possible return
values.

*** IMPORTANT NOTICE ***
A signal handler function is called with two arguments: the first is
the signal number, the second is the interrupted stack frame."""
    number = _int(signalnum)
    if _sys.platform == "win32" and number not in _VALID:
        raise ValueError("invalid signal value")
    if not _on_main_thread():
        raise ValueError("signal only works in main thread of the main interpreter")
    number = _number(number)
    if callable(handler):
        disposition = 2
    elif type(handler) is int and (handler == SIG_IGN or handler == SIG_DFL):
        disposition = handler
    else:
        raise TypeError("signal handler must be signal.SIG_IGN, signal.SIG_DFL, or a callable object")
    _run_waiting_handlers()
    previous = getsignal(number)
    _install(number, handler, disposition)
    return previous


def getsignal(signalnum, /):
    """Return the current action for the given signal.

The return value can be:
  SIG_IGN -- if the signal is being ignored
  SIG_DFL -- if the default action for the signal is in effect
  None    -- if an unknown handler is in effect
  anything else -- the callable Python object used as a handler"""
    number = _number(signalnum)
    if number in _handlers:
        return _handlers[number]
    disposition = _disposition(number)
    if disposition == 0:
        return SIG_DFL
    if disposition == 1:
        return SIG_IGN
    return None


def raise_signal(signalnum, /):
    """Send a signal to the executing process."""
    number = _int(signalnum)
    if _sys.platform != "win32":
        _k.check(_thread_signal(_get_ident(), number))
    elif 0 < number < NSIG and _disposition(number) == 2:
        _arrive(number)
    else:
        _kill(_getpid(), number)
    _run_waiting_handlers()


def set_wakeup_fd(fd, /, *, warn_on_full_buffer=True):
    """Sets the fd to be written to (with the signal number) when a signal comes in.

A library can use this to wakeup select or poll.
The previous fd or -1 is returned.

The fd must be non-blocking."""
    # A number that does not fit is dropped without the warning that CPython
    # prints for warn_on_full_buffer.
    number = _int(fd)
    if not _on_main_thread():
        raise ValueError("set_wakeup_fd only works in main thread of the main interpreter")
    if number != -1:
        if _sys.platform == "win32":
            from os import fstat
            fstat(number)
        elif not _k.check(_k.call(72, number, 3, 0, 0, 0, 0)) & _NONBLOCK:  # F_GETFL
            raise ValueError("the fd " + str(number) + " must be in non-blocking mode")
    return _swap_wakeup_fd(number)


def strsignal(signalnum, /):
    """Return the system description of the given signal.

Returns the description of signal *signalnum*, such as "Interrupt"
for :const:`SIGINT`. Returns :const:`None` if *signalnum* has no
description. Raises :exc:`ValueError` if *signalnum* is invalid."""
    number = _number(signalnum)
    if number >= 34:
        return "Real-time signal " + str(number - 34)
    text = _DESCRIPTIONS.get(number)
    if _sys.platform in ("darwin", "ios") and text is not None:
        return text + ": " + str(number)
    return text


def valid_signals():
    """Return a set of valid signal numbers on this platform.

The signal numbers returned by this function can be safely passed to
functions like `pthread_sigmask`."""
    return set(_VALID)


if _sys.platform != "win32":
    def alarm(seconds, /):
        """Arrange for SIGALRM to arrive after the given number of seconds."""
        return _k.call(37, _int(seconds), 0, 0, 0, 0, 0)

    def pause():
        """Wait until a signal arrives."""
        while _sleep(3600 * 1000000000) == 0:
            pass
        _run_waiting_handlers()

    def siginterrupt(signalnum, flag, /):
        """Change system call restart behaviour.

If flag is False, system calls will be restarted when interrupted by
signal sig, else system calls will be interrupted."""
        number = _int(signalnum)
        flag = _int(flag)
        _k.check(_k.call(1052, _number(number), 1 if flag else 0, 0, 0, 0, 0))

    def _nanoseconds(value):
        """A time in nanoseconds, rounded up."""
        if isinstance(value, int):
            result = _k.index(value) * 1000000000
        else:
            if getattr(type(value), "__float__", None) is None:
                raise TypeError("must be real number, not " + type(value).__name__)
            value = float(value)
            if value != value:
                raise ValueError("Invalid value NaN (not a number)")
            scaled = value * 1000000000.0
            if -9223372036854775808.0 <= scaled < 9223372036854775808.0:
                result = int(scaled)
                if result < scaled:
                    result += 1
            else:
                result = 1 << 63
        if not -(1 << 63) <= result < 1 << 63:
            raise OverflowError("timestamp out of range for C PyTime_t")
        return result

    def _seconds(record, offset):
        return float(load_i64(record, offset)) + load_i32(record, offset + 8) / 1000000.0

    def _timer(which, seconds, interval, change):
        record = malloc(64)
        try:
            if change:
                place = 0
                for value in (interval, seconds):
                    microseconds = -(-_nanoseconds(value) // 1000)
                    store_i64(record, place, microseconds // 1000000)
                    store_i64(record, place + 8, microseconds % 1000000)
                    place += 16
                result = _k.call(38, which, ptr_to_int(record), ptr_to_int(record) + 32, 0, 0, 0)
            else:
                result = _k.call(36, which, ptr_to_int(record) + 32, 0, 0, 0, 0)
            if result < 0:
                raise ItimerError(-result, _strerror(-result))
            return (_seconds(record, 48), _seconds(record, 32))
        finally:
            free(record)

    def setitimer(which, seconds, interval=0.0, /):
        """Sets given itimer (one of ITIMER_REAL, ITIMER_VIRTUAL or ITIMER_PROF).

The timer will fire after value seconds and after that every interval
seconds.  The itimer can be cleared by setting seconds to zero.

Returns old values as a tuple: (delay, interval)."""
        return _timer(_int(which), seconds, interval, True)

    def getitimer(which, /):
        """Returns current value of given itimer."""
        return _timer(_int(which), 0, 0, False)

    def pthread_kill(thread_id, signalnum, /):
        """Send a signal to a thread."""
        if not hasattr(type(thread_id), "__index__"):
            raise TypeError("pthread_kill() argument 1 must be int, not " + _k.type_name(thread_id))
        thread = _k.integer(thread_id)
        number = _int(signalnum)
        _sys.audit("signal.pthread_kill", thread, number)
        _k.check(_thread_signal(thread, number))
        _run_waiting_handlers()

    def _members(mask):
        return {number for number in range(1, NSIG) if mask >> number - 1 & 1}

    def pthread_sigmask(how, mask, /):
        """Fetch and/or change the signal mask of the calling thread."""
        how = _int(how)
        chosen = _k.signal_mask(mask)
        sets = malloc(16)
        try:
            store_i64(sets, 0, chosen)
            store_i64(sets, 8, 0)
            _k.check(_k.call(14, how, ptr_to_int(sets), ptr_to_int(sets) + 8, 0, 0, 0))
            previous = load_i64(sets, 8)
        finally:
            free(sets)
        _run_waiting_handlers()
        return _members(previous)

    def sigpending():
        """Examine pending signals.

Returns a set of signal numbers that are pending for delivery to
the calling thread."""
        sets = malloc(8)
        try:
            store_i64(sets, 0, 0)
            _k.check(_k.call(127, ptr_to_int(sets), 0, 0, 0, 0, 0))
            return _members(load_i64(sets, 0))
        finally:
            free(sets)

    def sigwait(sigset, /):
        """Wait for a signal.

Suspend execution of the calling thread until the delivery of one of the
signals specified in the signal set sigset.  The function accepts the
signal and returns the signal number."""
        chosen = _k.signal_mask(sigset)
        sets = malloc(16)
        try:
            store_i64(sets, 0, chosen)
            store_i64(sets, 8, 0)
            if _sys.platform in ("darwin", "ios"):
                _k.check(_k.call_blocking(1051, ptr_to_int(sets), ptr_to_int(sets) + 8, 0, 0, 0, 0))
                return load_i32(sets, 8)
            while True:
                result = _k.call_blocking(128, ptr_to_int(sets), 0, 0, 8, 0, 0)
                if result != -4:
                    return _k.check(result)
        finally:
            free(sets)


if _sys.platform != "win32" and _sys.platform not in ("darwin", "ios"):
    from pcc.stdlib import _structseq

    _FIELDS = ("si_signo", "si_code", "si_errno", "si_pid", "si_uid", "si_status", "si_band")

    class struct_siginfo(tuple):
        """struct_siginfo: Result from sigwaitinfo or sigtimedwait.

This object may be accessed either as a tuple of
(si_signo, si_code, si_errno, si_pid, si_uid, si_status, si_band),
or via the attributes si_signo, si_code, and so on."""

        __pcc_struct_sequence__ = True
        __slots__ = ()
        n_fields = 7
        n_sequence_fields = 7
        n_unnamed_fields = 0

        def __new__(cls, sequence, dict=None):
            return _structseq.new(cls, sequence, dict, _FIELDS, 7, "signal.struct_siginfo")

        si_signo = _structseq.named(0)
        si_code = _structseq.named(1)
        si_errno = _structseq.named(2)
        si_pid = _structseq.named(3)
        si_uid = _structseq.named(4)
        si_status = _structseq.named(5)
        si_band = _structseq.named(6)

        def __repr__(self):
            return _structseq.described(self, "signal.struct_siginfo", _FIELDS)

    struct_siginfo.__module__ = "signal"

    def _wait(sigset, deadline):
        """The siginfo of a signal in the set, or None at the deadline."""
        chosen = _k.signal_mask(sigset)
        record = malloc(152)
        try:
            store_i64(record, 0, chosen)
            limit = 0
            while True:
                if deadline is not None:
                    left = deadline - _monotonic()
                    if left < 0:
                        left = 0
                    limit = ptr_to_int(record) + 8
                    store_i64(record, 8, left // 1000000000)
                    store_i64(record, 16, left % 1000000000)
                result = _k.call_blocking(128, ptr_to_int(record), ptr_to_int(record) + 24, limit, 8, 0, 0)
                if result == -11 and deadline is not None:
                    return None
                if result != -4:
                    break
                _k.check_signals()
            _k.check(result)
            return struct_siginfo((
                load_i32(record, 24), load_i32(record, 32), load_i32(record, 28), load_i32(record, 40),
                load_i32(record, 44) & 0xffffffff, load_i32(record, 48), load_i64(record, 40)))
        finally:
            free(record)

    def sigwaitinfo(sigset, /):
        """Wait synchronously until one of the signals in *sigset* is delivered.

Returns a struct_siginfo containing information about the signal."""
        return _wait(sigset, None)

    def sigtimedwait(sigset, timeout, /):
        """Like sigwaitinfo(), but with a timeout.

The timeout is specified in seconds, rounded up to nanoseconds."""
        wait = _nanoseconds(timeout)
        if wait < 0:
            raise ValueError("timeout must be non-negative")
        return _wait(sigset, _monotonic() + wait)

    def pidfd_send_signal(pidfd, signalnum, siginfo=None, flags=0, /):
        """Send a signal to a process referred to by a pid file descriptor.

  pidfd
    A file descriptor referring to process
  signalnum
    Signal to be sent.
  siginfo
    Must be None.
  flags
    Flags"""
        pidfd = _int(pidfd)
        number = _int(signalnum)
        flags = _int(flags)
        if siginfo is not None:
            raise TypeError("siginfo must be None")
        _k.check(_k.call(424, pidfd, number, 0, flags, 0, 0))

if _sys.implementation.name == "pcc":
    _set_deliver(_deliver)
    if getsignal(SIGINT) == SIG_DFL:
        _install(SIGINT, default_int_handler, 2)
