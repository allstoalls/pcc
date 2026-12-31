"""The part of ``posix`` that starts programs and waits for them.

A program links this module when it may name one of its functions, as it does
``_posix_system``.
"""
import sys as _sys

from pcc.extern import c_int64, c_void, extern
from pcc.unsafe import free, load_i32, malloc, ptr_is_null, stack_alloc, store_i64

import _posixcall as _k
from _pcc_warn import warn as _warn
from _thread import _after_fork as _threads_after_fork, get_ident as _get_ident
from pcc.stdlib import _structseq
from posix import (
    O_CLOEXEC, O_NOCTTY, O_RDWR, _WITH_FD, _create_environ, _environ_snapshot, _exit, _owned,
    close, getgid, getpid, getuid, kill, pipe, read,
)

# CPython has these functions in C, in the module posix.
__name__ = "posix"
__pcc_builtin_functions__ = True

if _sys.platform in ("darwin", "ios"):
    from _posix_programs_darwin import *
    from _posix_programs_darwin import _prepare_pseudo_terminal, _pseudo_terminal_name
else:
    from _posix_programs_linux import *
    from _posix_programs_linux import _prepare_pseudo_terminal, _pseudo_terminal_name

_thread_signal = extern("pcc_thread_signal", (c_int64, c_int64), c_int64)
_fork_exec = extern(
    "pcc_posix_fork_exec",
    (c_int64, c_int64, c_int64, c_int64, c_int64, c_int64), c_int64)
_child_steps = extern("pcc_posix_child_steps", (c_int64, c_int64, c_int64), c_int64)
_child_exec = extern("pcc_posix_child_exec", (c_int64, c_int64, c_int64, c_int64), c_int64)


class _Strings:
    """A null-terminated vector of C strings, as execve takes them."""
    __slots__ = ("values", "address")

    def __init__(self, values):
        self.values = values  # keeps the bytes alive
        self.address = malloc(len(values) * 8 + 8)
        if ptr_is_null(self.address):
            raise MemoryError()
        offset = 0
        for value in values:
            store_i64(self.address, offset, _k.bytes_address(value))
            offset += 8
        store_i64(self.address, offset, 0)

    def release(self):
        free(self.address)
        self.address = 0


class _Program:
    """A program to execute after a list of steps, ready before the fork.

    ``paths`` are the files to try and ``environment`` the "name=value"
    strings, all of them bytes. ``steps`` are tuples of the words that
    freestanding_posix_process describes; a text or a path in one is bytes.
    A failure goes to the descriptor ``report``.
    """
    __slots__ = ("paths", "arguments", "environment", "count", "records", "held")

    def __init__(self, paths, arguments, environment, steps):
        self.paths = _Strings(paths)
        self.arguments = _Strings(arguments)
        self.environment = _Strings(environment)
        self.count = len(steps)
        self.held = []
        self.records = malloc(len(steps) * 64 + 8)
        if ptr_is_null(self.records):
            raise MemoryError()
        offset = 0
        for step in steps:
            for place in range(8):
                word = step[place] if place < len(step) else 0
                if isinstance(word, bytes):
                    self.held.append(word)
                    word = _k.bytes_address(word)
                store_i64(self.records, offset, word)
                offset += 8

    def start(self, report):
        """Fork; the child takes the steps and executes the program. The
        process id, or a negative errno."""
        return _fork_exec(self.records, self.count, self.paths.address, self.arguments.address,
                          self.environment.address, report)

    def take_steps(self, report):
        """Take the steps in this process; whether all of them succeeded."""
        return _child_steps(self.records, self.count, report) == 0

    def execute(self, report):
        """Execute the program in this process; it returns only on failure."""
        _child_exec(self.paths.address, self.arguments.address, self.environment.address, report)

    def release(self):
        for vector in (self.paths, self.arguments, self.environment):
            vector.release()
        free(self.records)
        self.records = 0


def _start_program(paths, arguments, environment, steps=(), report=-1):
    """Start a program in a new process and return its id or a negative errno."""
    program = _Program(paths, arguments, environment, steps)
    result = program.start(report)
    program.release()
    return result


_live_threads = extern("pcc_thread_live_count", (), c_int64)
_collector_state = extern("pcc_gc_cycle_full_counter", (c_int64,), c_int64)
_fork_process = extern("pcc_posix_fork", (), c_int64)
_fork_process_beside = extern("pcc_posix_fork_beside", (), c_int64)
_signals_after_fork = extern("py_signal_after_fork", (), c_void)
_imports_after_fork = extern("py_compiled_imports_after_fork", (), c_void)
_virtual_threads_after_fork = extern("py_virtual_thread_after_fork", (), c_void)
EX_OK = 0
EX_USAGE = 64
EX_DATAERR = 65
EX_NOINPUT = 66
EX_NOUSER = 67
EX_NOHOST = 68
EX_UNAVAILABLE = 69
EX_SOFTWARE = 70
EX_OSERR = 71
EX_OSFILE = 72
EX_CANTCREAT = 73
EX_IOERR = 74
EX_TEMPFAIL = 75
EX_PROTOCOL = 76
EX_NOPERM = 77
EX_CONFIG = 78
_WAITID_FIELDS = ("si_pid", "si_uid", "si_signo", "si_status", "si_code")


class waitid_result(tuple):
    """waitid_result: Result from waitid.

    This object may be accessed either as a tuple of
      (si_pid, si_uid, si_signo, si_status, si_code),
    or via the attributes si_pid, si_uid, and so on.

    See os.waitid for more information.
    """
    __module__ = "posix"
    __slots__ = ()
    __pcc_struct_sequence__ = True
    __match_args__ = _WAITID_FIELDS
    n_fields = 5
    n_sequence_fields = 5
    n_unnamed_fields = 0

    def __new__(cls, sequence, dict={}):
        return _structseq.new(cls, sequence, dict, _WAITID_FIELDS, 5, "posix.waitid_result")

    si_pid = _structseq.named(0)
    si_uid = _structseq.named(1)
    si_signo = _structseq.named(2)
    si_status = _structseq.named(3)
    si_code = _structseq.named(4)

    def __repr__(self):
        return _structseq.described(self, "posix.waitid_result", _WAITID_FIELDS)

    def __reduce__(self):
        return type(self), (tuple(self), {})


def posix_openpt(oflag, /):
    """Open and return a file descriptor for a master pseudo-terminal device."""
    flags = _k.int_argument(oflag)
    if _k.DARWIN:
        result = _k.check(_k.call(1017, flags, 0, 0, 0, 0, 0))
    else:
        result = _k.check(_k.call(257, _k.AT_FDCWD, _k.bytes_address(b"/dev/ptmx"), flags,
                                  0, 0, 0))
    _k.call(1061, result, 0, 0, 0, 0, 0)
    return result


def grantpt(fd, /):
    """Grant access to the slave pseudo-terminal device."""
    _k.check(_k.call(1018, _k.int_argument(fd), 0, 0, 0, 0, 0))


def unlockpt(fd, /):
    """Unlock a pseudo-terminal master/slave pair."""
    _k.check(_k.call(1019, _k.int_argument(fd), 0, 0, 0, 0, 0))


def ptsname(fd, /):
    """Return the name of the slave pseudo-terminal device."""
    return _pseudo_terminal_name(_k.int_argument(fd))


def openpty():
    """Open a pseudo-terminal."""
    controller = posix_openpt(O_RDWR | O_NOCTTY)
    try:
        _prepare_pseudo_terminal(controller)
        name = _pseudo_terminal_name(controller).encode()
        terminal = _k.check(_k.call(257, _k.AT_FDCWD, _k.bytes_address(name),
                                    O_RDWR | O_NOCTTY | O_CLOEXEC, 0, 0, 0))
    except OSError:
        _k.call(3, controller, 0, 0, 0, 0, 0)
        raise
    return controller, terminal


def login_tty(fd, /):
    """Prepare the tty of which fd is a file descriptor for a new login session."""
    _k.check(_k.call(1020, _k.int_argument(fd), 0, 0, 0, 0, 0))


def _wait_status(status):
    return _k.int_argument(status)


def WCOREDUMP(status, /):
    """Return True if the process returning status was dumped to a core file."""
    return _wait_status(status) & 0x80 != 0


def WIFCONTINUED(status):
    """Return True if a particular process was continued from a job control stop.

    Return True if the process returning status was continued from a
    job control stop.
    """
    number = _wait_status(status)
    if _k.DARWIN:
        return number & 0x7F == 0x7F and number >> 8 == 0x13
    return number == 0xFFFF


def WIFSTOPPED(status):
    """Return True if the process returning status was stopped."""
    number = _wait_status(status)
    if _k.DARWIN:
        return number & 0x7F == 0x7F and number >> 8 != 0x13
    return number & 0xFF == 0x7F


def WIFSIGNALED(status):
    """Return True if the process returning status was terminated by a signal."""
    return _wait_status(status) & 0x7F not in (0, 0x7F)


def WIFEXITED(status):
    """Return True if the process returning status exited via the exit() system call."""
    return _wait_status(status) & 0x7F == 0


def WEXITSTATUS(status):
    """Return the process return code from status."""
    return _wait_status(status) >> 8 & 0xFF


def WTERMSIG(status):
    """Return the signal that terminated the process that provided the status value."""
    return _wait_status(status) & 0x7F


def WSTOPSIG(status):
    """Return the signal that stopped the process that provided the status value."""
    number = _wait_status(status) >> 8
    return number if _k.DARWIN else number & 0xFF


def waitstatus_to_exitcode(status):
    """Convert a wait status to an exit code.

    On Unix:

    * If WIFEXITED(status) is true, return WEXITSTATUS(status).
    * If WIFSIGNALED(status) is true, return -WTERMSIG(status).
    * Otherwise, raise a ValueError.

    On Windows, return status shifted right by 8 bits.

    On Unix, if the process is being traced or if waitpid() was called with
    WUNTRACED option, the caller must first check if WIFSTOPPED(status) is
    true.  This function must not be called if WIFSTOPPED(status) is true.
    """
    number = _wait_status(status)
    if WIFEXITED(number):
        return WEXITSTATUS(number)
    if WIFSIGNALED(number):
        return -WTERMSIG(number)
    if WIFSTOPPED(number):
        raise ValueError("process stopped by delivery of signal " + str(WSTOPSIG(number)))
    raise ValueError("invalid wait status: " + str(number))


def _wait_process(pid, options, usage):
    status = stack_alloc(8)
    store_i64(status, 0, 0)
    found = _k.check(_k.system_call(61, pid, status, options, usage))
    return found, load_i32(status, 0)


def wait():
    """Wait for completion of a child process.

    Returns a tuple of information about the child process:
        (pid, status)
    """
    return _wait_process(-1, 0, 0)


def waitpid(pid, options, /):
    """Wait for completion of a given child process.

    Returns a tuple of information regarding the child process:
        (pid, status)

    The options argument is ignored on Windows.
    """
    return _wait_process(_k.int_argument(pid), _k.int_argument(options), 0)


def _wait_with_usage(pid, options):
    import resource

    usage = stack_alloc(144)
    offset = 0
    while offset < 144:
        store_i64(usage, offset, 0)
        offset += 8
    found, status = _wait_process(pid, options, usage)
    return found, status, resource._usage_result(usage)


def wait3(options):
    """Wait for completion of a child process.

    Returns a tuple of information about the child process:
      (pid, status, rusage)
    """
    return _wait_with_usage(-1, _k.int_argument(options))


def wait4(pid, options):
    """Wait for completion of a specific child process.

    Returns a tuple of information about the child process:
      (pid, status, rusage)
    """
    return _wait_with_usage(_k.int_argument(pid), _k.int_argument(options))


def waitid(idtype, id, options, /):
    """Returns the result of waiting for a process or processes.

      idtype
        Must be one of be P_PID, P_PGID or P_ALL.
      id
        The id to wait on.
      options
        Constructed from the ORing of one or more of WEXITED, WSTOPPED
        or WCONTINUED and additionally may be ORed with WNOHANG or WNOWAIT.

    Returns either waitid_result or None if WNOHANG is specified and there are
    no children in a waitable state.
    """
    record = stack_alloc(128)  # siginfo_t
    offset = 0
    while offset < 128:
        store_i64(record, offset, 0)
        offset += 8
    _k.check(_k.system_call(247, _k.int_argument(idtype), _k.int_argument(id), record,
                            _k.int_argument(options)))
    first = 12 if _k.DARWIN else 16
    pid = load_i32(record, first)
    if pid == 0:
        return None
    return waitid_result((pid, _k.identifier_value(load_i32(record, first + 4) & 0xFFFFFFFF),
                          load_i32(record, 0), load_i32(record, first + 8),
                          load_i32(record, 8)))


def _argument_list(argv, function):
    """The bytes of an argument list; ``function`` names it in a message."""
    if not isinstance(argv, (tuple, list)):
        raise TypeError(function + ": argv must be a tuple or list")
    if not argv:
        raise ValueError(function + ": argv must not be empty")
    arguments = [_k.converted(argument) for argument in argv]
    if not arguments[0]:
        raise ValueError(function + ": argv first element cannot be empty")
    return arguments


def _environment_list(environment):
    """The "name=value" strings of a mapping, or of the process for None."""
    entries = []
    if environment is None:
        for name, value in _create_environ().items():
            entries.append(name + b"=" + value)
        return entries
    names = list(environment.keys())
    values = list(environment.values())
    for place in range(len(names)):
        name = _k.converted(names[place])
        value = _k.converted(values[place])
        if not name or b"=" in name[1:]:
            raise ValueError("illegal environment variable name")
        entries.append(name + b"=" + value)
    return entries


def _execute(name, arguments, environment):
    vector = _Strings(arguments)
    entries = _Strings(environment)
    result = _k.call(59, _k.bytes_address(name), vector.address, entries.address, 0, 0, 0)
    vector.release()
    entries.release()
    return result


def execv(path, argv, /):
    """Execute an executable path with arguments, replacing current process.

      path
        Path of executable file.
      argv
        Tuple or list of strings.
    """
    name = _k.encoded(path, "execv")
    if not isinstance(argv, (tuple, list)):
        raise TypeError("execv() arg 2 must be a tuple or list")
    if not argv:
        raise ValueError("execv() arg 2 must not be empty")
    arguments = [_k.converted(argument) for argument in argv]
    if not arguments[0]:
        raise ValueError("execv() arg 2 first element cannot be empty")
    _k.fail(_execute(name, arguments, _environment_list(None)))


def execve(path, argv, env):
    """Execute an executable path with arguments, replacing current process.

      path
        Path of executable file.
      argv
        Tuple or list of strings.
      env
        Dictionary of strings mapping to strings.
    """
    if not _k.DARWIN and _k.names_descriptor(path):
        name = b"/proc/self/fd/" + str(_k.path_descriptor(path)).encode()
    else:
        name = _k.encoded(path, "execve", "path",
                          "string, bytes or os.PathLike" if _k.DARWIN else _WITH_FD)
    if not isinstance(argv, (tuple, list)):
        raise TypeError("execve: argv must be a tuple or list")
    if not argv:
        raise ValueError("execve: argv must not be empty")
    if not hasattr(type(env), "__getitem__"):
        raise TypeError("execve: environment must be a mapping object")
    arguments = _argument_list(argv, "execve")
    result = _execute(name, arguments, _environment_list(env))
    if result == -2 and not _k.DARWIN and _k.names_descriptor(path):
        # /proc has no entry for a descriptor that is not open: ask for its flags.
        state = _k.call(72, _k.path_descriptor(path), 1, 0, 0, 0, 0)
        if state < 0:
            result = state
    _k.fail(result, _k.shown(path))


def _started_program(paths, arguments, environment, steps=()):
    """The id of a new process, for os.spawnv() and os.popen()."""
    return _k.check(_start_program(paths, arguments, environment, steps))


def _file_action(action):
    """The child's step of one posix_spawn file action."""
    if not isinstance(action, tuple) or not action:
        raise TypeError("Each file_actions element must be a non-empty tuple")
    kind = _k.int_argument(action[0])
    if kind == POSIX_SPAWN_OPEN:
        if len(action) != 5:
            raise TypeError("A open file_action tuple must have 5 elements")
        target = _k.int_argument(action[1])
        name = _k.converted(action[2])
        flags = _k.int_argument(action[3])
        mode = _k.index(action[4]) & 0xFFFFFFFF
        return (2000, name, flags, mode, target, 0, 0, _k.AT_FDCWD)
    if kind == POSIX_SPAWN_CLOSE:
        if len(action) != 2:
            raise TypeError("A close file_action tuple must have 2 elements")
        # The GNU C library ignores a descriptor that is not open.
        return (3, _k.int_argument(action[1]), 0, 0, 0, 0, 0 if _k.DARWIN else 1)
    if kind == POSIX_SPAWN_DUP2:
        if len(action) != 3:
            raise TypeError("A dup2 file_action tuple must have 3 elements")
        return (2001, _k.int_argument(action[1]), _k.int_argument(action[2]))
    if kind == 3 and not _k.DARWIN:  # POSIX_SPAWN_CLOSEFROM
        if len(action) != 2:
            raise TypeError("A closefrom file_action tuple must have 2 elements")
        return (1060, _k.int_argument(action[1]))
    raise TypeError("Unknown file_actions identifier")


def _scheduler_steps(scheduler):
    if scheduler is None:
        return []
    if not isinstance(scheduler, tuple) or len(scheduler) != 2:
        raise TypeError("scheduler must be a tuple")
    if _k.DARWIN:
        raise NotImplementedError("The scheduler option is not supported in this system.")
    policy, parameters = scheduler
    # Named, not imported: a program that spawns need not link _posix_system.
    if type(parameters).__name__ != "sched_param" or type(parameters).__module__ != "posix":
        raise TypeError("must have a sched_param object")
    priority = _k.int_argument(parameters.sched_priority).to_bytes(4, "little", signed=True)
    if policy is None:
        return [(142, 0, priority)]
    return [(144, 0, _k.int_argument(policy), priority)]


_unchanged = object()


def _spawn(function, path, argv, env, file_actions, setpgroup, resetids, setsid, setsigmask,
           setsigdef, scheduler):
    name = _k.encoded(path, function)
    if not isinstance(argv, (tuple, list)):
        raise TypeError(function + ": argv must be a tuple or list")
    if not argv:
        raise ValueError(function + ": argv must not be empty")
    if env is not None and not hasattr(type(env), "__getitem__"):
        raise TypeError(function + ": environment must be a mapping object or None")
    arguments = _argument_list(argv, function)
    environment = _environment_list(env)
    actions = []
    if file_actions is not None:
        if not hasattr(type(file_actions), "__getitem__"):
            raise TypeError("file_actions must be a sequence or None")
        actions = [_file_action(action) for action in file_actions]
    # In the order in which the C libraries apply the attributes.
    steps = [] if setsigdef is None else [
        (1050, _k.signal_number(number)) for number in setsigdef]
    mask = None if setsigmask is None else _k.signal_mask(setsigmask)
    if setpgroup is not _unchanged:
        group = _k.int_argument(setpgroup)
    steps += _scheduler_steps(scheduler)
    if setsid:
        steps.append((112,))
    if setpgroup is not _unchanged:
        steps.append((109, 0, group))
    if resetids:
        steps.append((1005, getuid()))
        steps.append((1006, getgid()))
    steps += actions
    if mask is not None:
        steps.append((14, _k.SIG_SETMASK, mask.to_bytes(8, "little"), 0, 8))
    paths = [name]
    if function == "posix_spawnp" and b"/" not in name:
        search = _owned(_environ_snapshot()).get("PATH", "/usr/bin:/bin")
        paths = [(folder.encode("utf-8", "surrogateescape") or b".") + b"/" + name
                 for folder in search.split(":")]
    result = _started(paths, arguments, environment, steps)
    if result < 0:
        _k.fail(result, _k.shown(path))
    return result


def _started(paths, arguments, environment, steps):
    """_start_program, with the errno of a step or of the exec as the result."""
    receiver, sender = pipe()
    try:
        # Above every descriptor that a step can name.
        lowest = 3
        for step in steps:
            if step[0] == 2000:
                lowest = max(lowest, step[4] + 1)
            elif step[0] == 2001:
                lowest = max(lowest, step[1] + 1, step[2] + 1)
            elif step[0] == 3:
                lowest = max(lowest, step[1] + 1)
        report = _k.check(_k.call(72, sender, 67 if _k.DARWIN else 1030, lowest, 0, 0, 0))
        # A step that closes the higher descriptors keeps the report.
        kept = report.to_bytes(8, "little")
        steps = [step + (kept, 1) if step[0] == 1060 else step for step in steps]
        try:
            pid = _start_program(paths, arguments, environment, steps, report)
        finally:
            close(report)
        close(sender)
        sender = -1
        if pid < 0:
            return pid
        message = b""
        while True:
            part = read(receiver, 256)
            if not part:
                break
            message += part
        if not message:
            return pid
        _k.system_call(61, pid)
        return -int(message.split(b":")[1], 16)
    finally:
        close(receiver)
        if sender >= 0:
            close(sender)


def posix_spawn(path, argv, env, /, *, file_actions=(), setpgroup=_unchanged, resetids=False,
                setsid=False, setsigmask=(), setsigdef=(), scheduler=None):
    """Execute the program specified by path in a new process.

    path
      Path of executable file.
    argv
      Tuple or list of strings.
    env
      Dictionary of strings mapping to strings.
    file_actions
      A sequence of file action tuples.
    setpgroup
      The pgroup to use with the POSIX_SPAWN_SETPGROUP flag.
    resetids
      If the value is `true` the POSIX_SPAWN_RESETIDS will be activated.
    setsid
      If the value is `true` the POSIX_SPAWN_SETSID or
      POSIX_SPAWN_SETSID_NP will be activated.
    setsigmask
      The sigmask to use with the POSIX_SPAWN_SETSIGMASK flag.
    setsigdef
      The sigmask to use with the POSIX_SPAWN_SETSIGDEF flag.
    scheduler
      A tuple with the scheduler policy (optional) and parameters.
    """
    return _spawn("posix_spawn", path, argv, env, file_actions, setpgroup, resetids, setsid,
                  setsigmask, setsigdef, scheduler)


def posix_spawnp(path, argv, env, /, *, file_actions=(), setpgroup=_unchanged, resetids=False,
                 setsid=False, setsigmask=(), setsigdef=(), scheduler=None):
    """Execute the program specified by path in a new process.

    path is searched in the folders of PATH; the parameters are those of
    posix_spawn().
    """
    return _spawn("posix_spawnp", path, argv, env, file_actions, setpgroup, resetids, setsid,
                  setsigmask, setsigdef, scheduler)


def system(command):
    """Execute the command in a subshell."""
    text = _k.converted(command)
    if _k.DARWIN:
        return _k.check(_k.call_blocking(1034, _k.bytes_address(text), 0, 0, 0, 0, 0))
    # This process ignores SIGINT and SIGQUIT while the shell runs, and the
    # shell gets their old actions. The kernel's struct sigaction has 32 bytes
    # and its signal sets 8.
    ignored = (1).to_bytes(8, "little") + bytes(24)
    interrupt = bytes(32)
    leave = bytes(32)
    _k.check(_k.call(13, 2, _k.bytes_address(ignored), _k.bytes_address(interrupt), 8, 0, 0))
    _k.check(_k.call(13, 3, _k.bytes_address(ignored), _k.bytes_address(leave), 8, 0, 0))
    try:
        pid = _k.check(_start_program(
            [b"/bin/sh"], [b"sh", b"-c", text], _environment_list(None),
            [(13, 2, interrupt, 0, 8), (13, 3, leave, 0, 8)]))
        return waitpid(pid, 0)[1]
    finally:
        _k.call(13, 2, _k.bytes_address(interrupt), 0, 8, 0, 0)
        _k.call(13, 3, _k.bytes_address(leave), 0, 8, 0, 0)


_before_fork = []
_after_fork_in_parent = []
_after_fork_in_child = []


def register_at_fork(*positional, before=_unchanged, after_in_child=_unchanged,
                     after_in_parent=_unchanged):
    """Register callables to be called when forking a new process.

      before
        A callable to be called in the parent before the fork() syscall.
      after_in_child
        A callable to be called in the child after fork().
      after_in_parent
        A callable to be called in the parent after fork().

    'before' callbacks are called in reverse order.
    'after_in_child' and 'after_in_parent' callbacks are called in order.
    """
    if positional:
        raise TypeError("register_at_fork() takes no positional arguments")
    if before is after_in_child is after_in_parent is _unchanged:
        raise TypeError("At least one argument is required.")
    for name, function in (("before", before), ("after_in_child", after_in_child),
                           ("after_in_parent", after_in_parent)):
        if function is not _unchanged and not callable(function):
            raise TypeError("'" + name + "' must be callable, not " + type(function).__name__)
    if before is not _unchanged:
        _before_fork.insert(0, before)
    if after_in_child is not _unchanged:
        _after_fork_in_child.append(after_in_child)
    if after_in_parent is not _unchanged:
        _after_fork_in_parent.append(after_in_parent)


def _forget_fork_hooks():
    """What a program's end does before its modules go: an object that only a
    hook holds would outlive the functions of this module."""
    for hooks in (_before_fork, _after_fork_in_parent, _after_fork_in_child):
        hooks.clear()


def _run_fork_hooks(hooks):
    for hook in list(hooks):
        try:
            hook()
        except BaseException as error:
            _sys.stderr.write("Exception ignored in atfork callback " + repr(hook) + ":\n")
            _sys.excepthook(type(error), error, error.__traceback__)


def _before_fork_calls():
    _run_fork_hooks(_before_fork)


def _after_fork_in_parent_calls():
    _run_fork_hooks(_after_fork_in_parent)


def _after_fork_in_child_calls(terminal=None):
    """The state of the program in the new process, then the hooks. The
    runtime works there already."""
    _signals_after_fork()
    _imports_after_fork()
    _virtual_threads_after_fork()
    if terminal is not None:
        login_tty(terminal)
    _threads_after_fork()
    _run_fork_hooks(_after_fork_in_child)


def _fork(name=None, terminal=None, beside=False):
    """fork() for the function ``name``, which warns when other threads run.
    The child has ``terminal`` before it runs any code of the program.

    The child has only the calling thread. The runtime makes its own locks and
    the collector work there. An object that another thread was using is as it
    was: a lock that the thread held stays locked, unless a hook frees it.
    """
    _before_fork_calls()
    # The collector's own thread is not the program's.
    threads = _live_threads() - _collector_state(5)
    pid = _fork_process_beside() if beside else _fork_process()
    if pid == 0:
        _after_fork_in_child_calls(terminal)
    else:
        _after_fork_in_parent_calls()
        if name is not None and threads > 1:
            _warn(DeprecationWarning, f"This process (pid={getpid()}) is multi-threaded, use of {name}() "
                                      "may lead to deadlocks in the child.")
    return _k.check(pid)


def _fork_beside():
    """Fork a process whose parent is the parent of this one. OSError where
    the system makes none."""
    return _fork(beside=True)


def fork():
    """Fork a child process.

    Return 0 to child process and PID of child to parent process.
    """
    return _fork("fork")


def forkpty():
    """Fork a new process with a new pseudo-terminal as controlling tty.

    Returns a tuple of (pid, master_fd).
    Like fork(), return pid of 0 to the child process,
    and pid of child to the parent process.
    To both, return fd of newly opened pseudo-terminal.
    """
    controller, terminal = openpty()
    try:
        pid = _fork("forkpty", terminal)
    except BaseException:
        close(controller)
        close(terminal)
        raise
    if pid == 0:
        close(controller)
        return 0, -1
    close(terminal)
    return pid, controller


def abort():
    """Abort the interpreter immediately.

    This function 'dumps core' or otherwise fails in the hardest way possible
    on the hosting operating system.  This function never returns.
    """
    unblocked = (32).to_bytes(8, "little")
    _k.call(14, 2 if _k.DARWIN else 1, _k.bytes_address(unblocked), 0, 8, 0, 0)
    # The program's handler runs first; the default action follows.
    _thread_signal(_get_ident(), 6)
    _k.call(1050, 6, 0, 0, 0, 0, 0)
    _thread_signal(_get_ident(), 6)
    _exit(127)
