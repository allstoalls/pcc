"""Live binary stdout and stderr pipes for Darwin's posix_spawn.

The child changes directory through file actions. Do not change the parent's
directory or environment, or hold a temporary output file until child exit.
"""
from pcc.extern import c_int, c_int16, c_int64, c_obj, c_rawptr, c_str, c_void, extern
from pcc.unsafe import (
    fd_control, load_i32, load_ptr, null, ptr_is_null, stack_alloc, store_ptr,
)
import os
import sys

_pipe = extern("pipe", (c_rawptr,), c_int)
_errno = extern("pcc_errno_get", (), c_int)
_actions_init = extern("posix_spawn_file_actions_init", (c_rawptr,), c_int)
_actions_destroy = extern("posix_spawn_file_actions_destroy", (c_rawptr,), c_int)
_chdir = extern("posix_spawn_file_actions_addchdir_np", (c_rawptr, c_str), c_int)
_dup2 = extern("posix_spawn_file_actions_adddup2", (c_rawptr, c_int, c_int), c_int)
_attributes_init = extern("posix_spawnattr_init", (c_rawptr,), c_int)
_attributes_destroy = extern("posix_spawnattr_destroy", (c_rawptr,), c_int)
_flags = extern("posix_spawnattr_setflags", (c_rawptr, c_int16), c_int)
_spawn = extern("posix_spawn", (c_rawptr, c_rawptr, c_rawptr, c_rawptr, c_rawptr, c_rawptr), c_int)
_vector = extern("pcc_process_build_exec_argv", (c_obj,), c_rawptr)
_free_vector = extern("pcc_process_free_exec_argv", (c_rawptr, c_int64), c_void)
_wait = extern("pcc_platform_waitpid", (c_int64, c_rawptr, c_int64), c_int64)
_kill = extern("pcc_platform_kill", (c_int64, c_int64), c_int64)


def _check(code):
    if code:
        raise OSError(code, "posix_spawn file action failed")


def _make_pipe():
    if sys.platform != "darwin":
        raise NotImplementedError("live pipes require Darwin")
    pair = stack_alloc(8)
    if _pipe(pair) < 0:
        raise OSError(_errno(), "pipe failed")
    reader = load_i32(pair, 0)
    writer = load_i32(pair, 4)
    try:
        # Both descriptors belong to the parent. Only dup2 actions below
        # make a standard descriptor visible in the child.
        for fd in (reader, writer):
            status = fd_control(fd, 2, 1)  # F_SETFD, FD_CLOEXEC
            if status < 0:
                raise OSError(-status, "cannot protect pipe descriptor")
        return os.fdopen(reader, "rb", buffering=0), writer
    except BaseException:
        os.close(reader)
        os.close(writer)
        raise


def _launch(args, environment, cwd, stdin, stdout, stderr):
    if sys.platform != "darwin":
        raise NotImplementedError("live process creation requires Darwin")
    actions = stack_alloc(8)
    attributes = stack_alloc(8)
    pid = stack_alloc(4)
    _check(_actions_init(actions))
    try:
        _check(_attributes_init(attributes))
        try:
            _check(_flags(attributes, 0x4000))  # POSIX_SPAWN_CLOEXEC_DEFAULT
            _check(_chdir(actions, cwd))
            _check(_dup2(actions, stdin, 0))
            _check(_dup2(actions, stdout, 1))
            _check(_dup2(actions, stderr, 2))
            argv = _vector(args)
            if ptr_is_null(argv):
                raise MemoryError("cannot allocate argument vector")
            try:
                empty = stack_alloc(8)
                store_ptr(empty, 0, null())
                envp = empty
                if environment:
                    envp = _vector(environment)
                    if ptr_is_null(envp):
                        raise MemoryError("cannot allocate environment vector")
                try:
                    error = _spawn(pid, load_ptr(argv, 0), actions, attributes, argv, envp)
                    if error == 2:
                        raise FileNotFoundError(error, "No such file or directory", args[0])
                    if error:
                        raise OSError(error, "posix_spawn failed", args[0])
                    return load_i32(pid, 0)
                finally:
                    if environment:
                        _free_vector(envp, len(environment))
            finally:
                _free_vector(argv, len(args))
        finally:
            _attributes_destroy(attributes)
    finally:
        _actions_destroy(actions)


def start(args, env, cwd):
    if not isinstance(args, (list, tuple)) or not args:
        raise TypeError("expected a nonempty argument sequence")
    if not isinstance(cwd, str) or not isinstance(env, dict):
        raise NotImplementedError("piped Popen requires an explicit directory and environment")
    if not args[0].startswith('/') or not cwd.startswith('/'):
        raise NotImplementedError("piped Popen requires absolute paths")
    environment = []
    for key, value in env.items():
        if '=' in key:
            raise ValueError("illegal environment variable name")
        environment.append(key + '=' + value)
    command = list(args)
    for item in command + environment + [cwd]:
        if not isinstance(item, str):
            raise TypeError("expected string arguments")
        if '\0' in item:
            raise ValueError("embedded null byte")

    # Open the null input first so a pipe end never aliases its dup2 target.
    stdin = os.open('/dev/null', os.O_RDONLY)
    try:
        if stdin < 3:
            raise NotImplementedError("piped Popen requires open standard descriptors")
        out, out_fd = _make_pipe()
        try:
            err, err_fd = _make_pipe()
            try:
                pid = _launch(command, environment, cwd, stdin, out_fd, err_fd)
            except BaseException:
                err.close()
                raise
            finally:
                os.close(err_fd)
        except BaseException:
            out.close()
            raise
        finally:
            os.close(out_fd)
    finally:
        os.close(stdin)
    return pid, out, err


def poll(pid):
    status = stack_alloc(4)
    waited = _wait(pid, status, 1)  # WNOHANG
    if waited < 0:
        raise OSError(-waited, "waitpid failed")
    if waited == 0:
        return None
    code = load_i32(status, 0)
    signal = code & 127
    return -signal if signal else (code >> 8) & 255


def signal_child(pid, number):
    status = _kill(pid, number)
    if status < 0 and status != -3:
        raise OSError(-status, "cannot signal child")
