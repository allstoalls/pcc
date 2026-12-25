"""A POSIX helper for the subprocess module."""
# The new process takes its steps in the runtime and runs no Python code, so
# other threads may run. Only ``preexec_fn`` needs ``os.fork()``, which refuses
# the call while they do.
import _posixcall as _k
# posix comes first: at its end it takes the names of _posix_programs.
from posix import _exit, fork as _fork
from _posix_programs import _Program, _environment_list

# CPython has these functions in C.
__pcc_builtin_functions__ = True


def _dup_above(descriptor, opened):
    """A copy above the standard descriptors, closed by an exec."""
    copy = _k.check(_k.call(72, descriptor, 67 if _k.DARWIN else 1030, 3, 0, 0, 0))
    opened.append(copy)
    return copy


def _bytes_list(values):
    len(values)  # refuses what is not a sequence
    for value in values:
        if not isinstance(value, bytes):
            raise TypeError("expected bytes, " + type(value).__name__ + " found")
    return list(values)


def _group_list(groups):
    """The groups as the array of gid_t that setgroups takes."""
    if not isinstance(groups, list):
        raise TypeError("setgroups argument must be a list")
    if len(groups) > (16 if _k.DARWIN else 65536):
        raise ValueError("too many extra_groups")
    numbers = []
    for group in groups:
        if not isinstance(group, int):
            raise TypeError("extra_groups must be integers")
        try:
            number = _k.identifier(group, "gid")
        except OverflowError:
            raise ValueError("invalid group id") from None
        numbers.append((number & 0xFFFFFFFF).to_bytes(4, "little"))
    return b"".join(numbers)


def fork_exec(args, executable_list, close_fds, pass_fds, cwd, env, p2cread, p2cwrite,
              c2pread, c2pwrite, errread, errwrite, errpipe_read, errpipe_write,
              restore_signals, call_setsid, pgid_to_set, gid, extra_groups, uid,
              child_umask, preexec_fn, /):
    """Spawn a fresh new child process.

    Fork a child process, close parent file descriptors as appropriate in
    the child and duplicate the few that are needed before calling exec() in
    the child process.

    If close_fds is True, close file descriptors 3 and higher, except those
    listed in the sorted tuple pass_fds.

    The preexec_fn, if supplied, will be called immediately before closing
    file descriptors and exec.

    WARNING: preexec_fn is NOT SAFE if your application uses threads.
             It may trigger infrequent, difficult to debug deadlocks.

    If an error occurs in the child process before the exec, it is
    serialized and written to the errpipe_write fd per subprocess.py.

    Returns: the child process's PID.

    Raises: Only on an error in the parent process."""
    if not isinstance(pass_fds, tuple):
        raise TypeError("fork_exec() argument 4 must be tuple, not " + _k.type_name(pass_fds))
    (p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, errpipe_read, errpipe_write,
     pgid_to_set, child_umask) = [_k.int_argument(number) for number in (
         p2cread, p2cwrite, c2pread, c2pwrite, errread, errwrite, errpipe_read, errpipe_write,
         pgid_to_set, child_umask)]
    if close_fds and errpipe_write < 3:
        raise ValueError("errpipe_write must be >= 3")
    previous = -1
    for descriptor in pass_fds:
        if not isinstance(descriptor, int) or not previous < descriptor <= 0x7FFFFFFF:
            raise ValueError("bad value(s) in fds_to_keep")
        previous = descriptor
    paths = _bytes_list(executable_list)
    try:
        args = iter(args)
    except TypeError:
        raise TypeError("argv must be a tuple") from None
    arguments = [_k.converted(argument) for argument in args]
    environment = None if env is None else _bytes_list(env)
    opened = []
    try:
        steps = [(1061, descriptor, 1) for descriptor in pass_fds if descriptor != errpipe_write]
        steps += [(3, descriptor) for descriptor in (p2cwrite, c2pread, errread, errpipe_read)
                  if descriptor != -1]
        # A source that is a standard descriptor would be overwritten.
        if c2pwrite == 0:
            c2pwrite = _dup_above(c2pwrite, opened)
        if errwrite == 0 or errwrite == 1:
            errwrite = _dup_above(errwrite, opened)
        steps += [(2001, source, target) for source, target in
                  ((p2cread, 0), (c2pwrite, 1), (errwrite, 2)) if source != -1]
        if cwd is not None:
            steps.append((80, _k.converted(cwd), 0, 0, 0, b"noexec:chdir"))
        if child_umask >= 0:
            steps.append((95, child_umask))
        if restore_signals:
            steps += [(1050, 13), (1050, 25)]  # SIGPIPE and SIGXFSZ
        if call_setsid:
            steps.append((112, 0, 0, 0, 0, 0, 1))
        if pgid_to_set >= 0:
            steps.append((109, 0, pgid_to_set, 0, 0, b"noexec"))
        if extra_groups is not None:
            groups = _group_list(extra_groups)
            steps.append((116, len(groups) // 4, groups, 0, 0, b"noexec"))
        if gid is not None:
            number = _k.identifier(gid, "gid")
            steps.append((114, number, number, 0, 0, b"noexec"))
        if uid is not None:
            number = _k.identifier(uid, "uid")
            steps.append((113, number, number, 0, 0, b"noexec"))
        final = []
        if close_fds:
            keep = b"".join([descriptor.to_bytes(8, "little") for descriptor in pass_fds])
            final.append((1060, 3, keep, len(pass_fds), 0, 0, 1))
        if preexec_fn is None:
            if environment is None:
                environment = _environment_list(None)
            program = _Program(paths, arguments, environment, steps + final)
            pid = program.start(errpipe_write)
            program.release()
            return _k.check(pid)
        return _fork_with_function(preexec_fn, paths, arguments, environment, steps, final,
                                   errpipe_write)
    finally:
        for descriptor in opened:
            _k.call(3, descriptor, 0, 0, 0, 0, 0)


def _fork_with_function(function, paths, arguments, environment, steps, final, report):
    program = _Program(paths, arguments, (), steps)
    pid = _fork()
    if pid:
        program.release()
        return pid
    try:
        if program.take_steps(report):
            try:
                function()
            except BaseException:
                text = b"SubprocessError:0:Exception occurred in preexec_fn."
                _k.call(1, report, _k.bytes_address(text), len(text), 0, 0, 0)
            else:
                if environment is None:
                    environment = _environment_list(None)  # as the function left it
                program = _Program(paths, arguments, environment, final)
                if program.take_steps(report):
                    program.execute(report)
    finally:
        _exit(255)
