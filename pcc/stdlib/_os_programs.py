"""The functions of ``os`` that replace the process or start another one.

A program links this module when it may name one of them
(pcc.frontends.python.pipeline_os_links). They reach the other functions of
``os`` through the module, so a replaced ``os.execv`` or ``os.waitpid`` counts.
"""
import os as _os
import sys as _sys

if _sys.platform != "win32":
    from _posix_programs import _environment_list, _started_program

__all__ = ["execl", "execle", "execlp", "execlpe", "execvp", "execvpe"]
if _sys.platform != "win32":
    __all__ += ["P_WAIT", "P_NOWAIT", "P_NOWAITO", "spawnv", "spawnve", "spawnvp", "spawnvpe",
                "spawnl", "spawnle", "spawnlp", "spawnlpe", "popen"]


def execl(file, *args):
    """execl(file, *args)

    Execute the executable file with argument list args, replacing the
    current process. """
    _os.execv(file, args)


def execle(file, *args):
    """execle(file, *args, env)

    Execute the executable file with argument list args and
    environment env, replacing the current process. """
    env = args[-1]
    _os.execve(file, args[:-1], env)


def execlp(file, *args):
    """execlp(file, *args)

    Execute the executable file (which is searched for along $PATH)
    with argument list args, replacing the current process. """
    _os.execvp(file, args)


def execlpe(file, *args):
    """execlpe(file, *args, env)

    Execute the executable file (which is searched for along $PATH)
    with argument list args and environment env, replacing the current
    process. """
    env = args[-1]
    _os.execvpe(file, args[:-1], env)


def execvp(file, args):
    """execvp(file, args)

    Execute the executable file (which is searched for along $PATH)
    with argument list args, replacing the current process.
    args may be a list or tuple of strings. """
    _execvpe(file, args)


def execvpe(file, args, env):
    """execvpe(file, args, env)

    Execute the executable file (which is searched for along $PATH)
    with argument list args and environment env, replacing the
    current process.
    args may be a list or tuple of strings. """
    _execvpe(file, args, env)


def _execvpe(file, args, env=None):
    if env is not None:
        exec_func = _os.execve
        argrest = (args, env)
    else:
        exec_func = _os.execv
        argrest = (args,)
        env = _os.environ

    if _os.path.dirname(file):
        exec_func(file, *argrest)
        return
    saved_exc = None
    path_list = _os.get_exec_path(env)
    if _os.name != 'nt':
        file = _os.fsencode(file)
        path_list = map(_os.fsencode, path_list)
    for dir in path_list:
        fullname = _os.path.join(dir, file)
        try:
            exec_func(fullname, *argrest)
        except (FileNotFoundError, NotADirectoryError) as e:
            last_exc = e
        except OSError as e:
            last_exc = e
            if saved_exc is None:
                saved_exc = e
    if saved_exc is not None:
        raise saved_exc
    raise last_exc


P_WAIT = 0
P_NOWAIT = P_NOWAITO = 1

# XXX Should we support P_DETACH?  I suppose it could fork()**2
# and close the std I/O streams.  Also, P_OVERLAY is the same
# as execv*()?


def _spawnvef(mode, file, args, env, search):
    # Internal helper; search tells whether to look for the file in the
    # folders of PATH.
    if not isinstance(args, (tuple, list)):
        raise TypeError('argv must be a tuple or a list')
    if not args or not args[0]:
        raise ValueError('argv first element cannot be empty')
    # pcc: the runtime starts the program without Python code in a forked
    # child, so other threads may run. The child exits with 127 when it
    # cannot execute the file, or when an argument is no string.
    paths = arguments = environment = []
    try:
        name = _os.fsencode(file)
        if search and not _os.path.dirname(name):
            paths = [_os.path.join(_os.fsencode(dir), name) for dir in _os.get_exec_path(env)]
        else:
            paths = [name]
        arguments = [_os.fsencode(arg) for arg in args]
        environment = _environment_list(env)
    except Exception:
        paths = []
    pid = _started_program(paths, arguments, environment)
    if mode == P_NOWAIT:
        return pid # Caller is responsible for waiting!
    while 1:
        wpid, sts = _os.waitpid(pid, 0)
        if _os.WIFSTOPPED(sts):
            continue

        return _os.waitstatus_to_exitcode(sts)


def spawnv(mode, file, args):
    """spawnv(mode, file, args) -> integer

Execute file with arguments from args in a subprocess.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _spawnvef(mode, file, args, None, False)


def spawnve(mode, file, args, env):
    """spawnve(mode, file, args, env) -> integer

Execute file with arguments from args in a subprocess with the
specified environment.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _spawnvef(mode, file, args, env, False)

# Note: spawnvp[e] isn't currently supported on Windows


def spawnvp(mode, file, args):
    """spawnvp(mode, file, args) -> integer

Execute file (which is looked for along $PATH) with arguments from
args in a subprocess.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _spawnvef(mode, file, args, None, True)


def spawnvpe(mode, file, args, env):
    """spawnvpe(mode, file, args, env) -> integer

Execute file (which is looked for along $PATH) with arguments from
args in a subprocess with the supplied environment.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _spawnvef(mode, file, args, env, True)


def spawnl(mode, file, *args):
    """spawnl(mode, file, *args) -> integer

Execute file with arguments from args in a subprocess.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _os.spawnv(mode, file, args)


def spawnle(mode, file, *args):
    """spawnle(mode, file, *args, env) -> integer

Execute file with arguments from args in a subprocess with the
supplied environment.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    env = args[-1]
    return _os.spawnve(mode, file, args[:-1], env)


def spawnlp(mode, file, *args):
    """spawnlp(mode, file, *args) -> integer

Execute file (which is looked for along $PATH) with arguments from
args in a subprocess with the supplied environment.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    return _os.spawnvp(mode, file, args)


def spawnlpe(mode, file, *args):
    """spawnlpe(mode, file, *args, env) -> integer

Execute file (which is looked for along $PATH) with arguments from
args in a subprocess with the supplied environment.
If mode == P_NOWAIT return the pid of the process.
If mode == P_WAIT return the process's exit code if it exits normally;
otherwise return -SIG, where SIG is the signal that killed it. """
    env = args[-1]
    return _os.spawnvpe(mode, file, args[:-1], env)


# pcc: subprocess would come into every program that uses popen.
def popen(cmd, mode="r", buffering=-1):
    if not isinstance(cmd, str):
        raise TypeError("invalid cmd type (%s, expected string)" % type(cmd))
    if mode not in ("r", "w"):
        raise ValueError("invalid mode %r" % mode)
    if buffering == 0 or buffering is None:
        raise ValueError("popen() does not support unbuffered streams")
    receiver, sender = _os.pipe()
    ours, theirs = (receiver, sender) if mode == "r" else (sender, receiver)
    try:
        pid = _started_program(
            [b"/bin/sh"], [b"/bin/sh", b"-c", _os.fsencode(cmd)], _environment_list(None),
            # dup2, close the rest, and the default actions of SIGPIPE and SIGXFSZ
            [(2001, theirs, 1 if mode == "r" else 0), (1060, 3), (1050, 13), (1050, 25)])
    except BaseException:
        _os.close(ours)
        raise
    finally:
        _os.close(theirs)
    return _wrap_close(_os.fdopen(ours, mode, buffering), pid)


# Helper for popen() -- a proxy for a file whose close waits for the process
class _wrap_close:
    def __init__(self, stream, pid):
        self._stream = stream
        self._pid = pid
    def close(self):
        self._stream.close()
        if self._pid is None:
            returncode = self._returncode
        else:
            returncode = _os.waitstatus_to_exitcode(_os.waitpid(self._pid, 0)[1])
            self._pid = None
            self._returncode = returncode
        if returncode == 0:
            return None
        return returncode << 8  # Shift left to match old behavior
    def __enter__(self):
        return self
    def __exit__(self, *args):
        self.close()
    def __getattr__(self, name):
        return getattr(self._stream, name)
    def __iter__(self):
        return iter(self._stream)
