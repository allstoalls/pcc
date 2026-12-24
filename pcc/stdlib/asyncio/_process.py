"""Child processes and pipes of the event loop, on the runtime's system calls.

subprocess.Popen has no pipes to a running child yet, so the loop starts its
children with this one. It has the options and the errors of CPython's Popen;
an option that it cannot carry out raises NotImplementedError.
"""

import errno
import os
import stat
import sys

from pcc.extern import c_int64, c_ptr, c_rawptr, extern
from pcc.unsafe import (
    close, fd_control, free, kevent_call, kqueue_create, load_i32, malloc,
    null, pidfd_open, ptr_add, spawn_process_redirect, stack_alloc, store_i32,
    store_i64, store_ptr, write_no_sigpipe,
)

_waitpid = extern("pcc_platform_waitpid", (c_int64, c_rawptr, c_int64), c_int64)
_raise_errno = extern("py_os_raise_errno", (c_int64,), c_int64)
_bytes_data = extern("py_bytes_data_ptr", (c_ptr,), c_rawptr)

_DARWIN = sys.platform == 'darwin'

PIPE = -1
STDOUT = -2
DEVNULL = -3

_NEW_SESSION = 1
_ONLY_STANDARD_STREAMS = 2


class Popen:
    """A child process whose standard streams may be pipes."""

    def __init__(self, args, bufsize=-1, executable=None,
                 stdin=None, stdout=None, stderr=None,
                 preexec_fn=None, close_fds=True,
                 shell=False, cwd=None, env=None, universal_newlines=None,
                 startupinfo=None, creationflags=0,
                 restore_signals=True, start_new_session=False,
                 pass_fds=(), *, user=None, group=None, extra_groups=None,
                 encoding=None, errors=None, text=None, umask=-1, pipesize=-1,
                 process_group=None):
        for name, given in (
                ('preexec_fn', preexec_fn is not None),
                ('pass_fds', bool(pass_fds)),
                ('user', user is not None),
                ('group', group is not None),
                ('extra_groups', extra_groups is not None),
                ('umask', umask != -1),
                ('pipesize', pipesize != -1),
                ('process_group', process_group is not None)):
            if given:
                raise NotImplementedError(f'a child process with {name}')
        if startupinfo is not None:
            raise ValueError('startupinfo is only supported on Windows platforms')
        if creationflags != 0:
            raise ValueError('creationflags is only supported on Windows platforms')
        if stdout is not None and stdout == STDOUT:
            raise ValueError('STDOUT can only be used for stderr')

        self.args = args
        self.pid = None
        self.returncode = None
        self.stdin = None
        self.stdout = None
        self.stderr = None

        if isinstance(args, (str, bytes)):
            command = [args]
        elif isinstance(args, os.PathLike):
            if shell:
                raise TypeError('path-like args is not allowed when shell is true')
            command = [args]
        else:
            command = list(args)
        if shell:
            command = ['/bin/sh', '-c'] + command
            if executable is not None:
                command[0] = executable
        if executable is None:
            executable = command[0]

        flags = 0
        if start_new_session:
            flags |= _NEW_SESSION
        if close_fds:
            flags |= _ONLY_STANDARD_STREAMS
        # The child's ends, which this process closes, and its own ends.
        child_ends = []
        own_ends = []
        try:
            child_in = self._stream(stdin, 0, child_ends, own_ends)
            child_out = self._stream(stdout, 1, child_ends, own_ends)
            if stderr is not None and stderr == STDOUT:
                child_err = child_out
                if child_err < 0:
                    child_err = _above_standard(1, child_ends)
            else:
                child_err = self._stream(stderr, 2, child_ends, own_ends)
            self.pid = _spawn(command, executable, cwd, env,
                              child_in, child_out, child_err, flags)
        except BaseException:
            for file in (self.stdin, self.stdout, self.stderr):
                if file is not None:
                    file.close()
            for fd in own_ends:
                close(fd)
            raise
        finally:
            for fd in child_ends:
                close(fd)

    def __repr__(self):
        text = f'<{self.__class__.__name__}: returncode: {self.returncode} args: {self.args!r}>'
        if len(text) > 80:
            text = text[:76] + '...>'
        return text

    def _stream(self, target, number, child_ends, own_ends):
        """The descriptor for the child's stream NUMBER, -1 to inherit it."""
        if target is None:
            return -1
        if isinstance(target, int):
            if target == DEVNULL:
                fd = os.open(os.devnull, os.O_RDWR)
                child_ends.append(fd)
                return _above_standard(fd, child_ends)
            if target != PIPE:
                return _above_standard(target, child_ends)
            reader, writer = os.pipe()
            theirs, ours = (reader, writer) if number == 0 else (writer, reader)
            child_ends.append(theirs)
            own_ends.append(ours)
            if number == 0:
                self.stdin = os.fdopen(ours, 'wb', buffering=0)
            elif number == 1:
                self.stdout = os.fdopen(ours, 'rb', buffering=0)
            else:
                self.stderr = os.fdopen(ours, 'rb', buffering=0)
            own_ends.pop()
            return _above_standard(theirs, child_ends)
        return _above_standard(target.fileno(), child_ends)

    def poll(self):
        """The return code when the child has ended, else None."""
        if self.returncode is None:
            result = wait_for_exit(self.pid, False)
            if result is not None:
                # A status that something else has read is lost.
                self.returncode = 0 if result == ALREADY_READ else result
        return self.returncode

    def send_signal(self, signal):
        if self.poll() is None:
            try:
                os.kill(self.pid, signal)
            except ProcessLookupError:
                pass

    def terminate(self):
        self.send_signal(15)

    def kill(self):
        self.send_signal(9)


ALREADY_READ = -256


def wait_for_exit(pid, block):
    """The exit code of child PID: None while it runs, ALREADY_READ when
    another call has taken it."""
    status = stack_alloc(8)
    store_i32(status, 0, 0)
    waited = _waitpid(pid, status, 0 if block else 1)  # WNOHANG
    if waited == 0:
        return None
    if waited < 0:
        if waited != -errno.ECHILD:
            _raise_errno(-waited)
        return ALREADY_READ
    code = load_i32(status, 0)
    number = code & 127
    return -number if number else code >> 8 & 255


def watch_exit(pid):
    """A descriptor that is readable once child PID has ended.

    None says that the child has already ended. OSError says that this system
    has no such descriptor.
    """
    if not _DARWIN:
        fd = pidfd_open(pid, 0)
        if fd < 0:
            _raise_errno(-fd)
        return fd
    queue = kqueue_create()
    if queue < 0:
        _raise_errno(-queue)
    event = stack_alloc(32)
    store_i64(event, 0, pid)
    store_i32(event, 8, 0x0011fffb)  # EVFILT_PROC, EV_ADD | EV_ONESHOT
    store_i32(event, 12, -0x80000000)  # NOTE_EXIT
    store_i64(event, 16, 0)
    store_i64(event, 24, 0)
    status = kevent_call(queue, event, 1, null(), 0, null())
    if status < 0:
        close(queue)
        if status == -errno.ESRCH:
            return None
        _raise_errno(-status)
    fd_control(queue, 2, 1)  # F_SETFD, FD_CLOEXEC
    return queue


def prepare_writer(fd):
    """Make write() to FD report a missing reader without a signal."""
    if _DARWIN:
        fd_control(fd, 73, 1)  # F_SETNOSIGPIPE


def write(fd, data):
    """os.write(), but a pipe without a reader only raises BrokenPipeError."""
    if isinstance(data, memoryview):
        data = bytes(data)
    count = write_no_sigpipe(fd, _bytes_data(data), len(data))
    if count < 0:
        _raise_errno(-count)
    return count


def _above_standard(fd, child_ends):
    # The child's streams are set one after the other, so none of them may
    # come from a descriptor that an earlier one replaces.
    if fd > 2:
        return fd
    copy = fd_control(fd, 67 if _DARWIN else 1030, 3)  # F_DUPFD_CLOEXEC
    if copy < 0:
        _raise_errno(-copy)
    child_ends.append(copy)
    return copy


def _encoded(value):
    value = os.fsencode(value)
    if b'\0' in value:
        raise ValueError('embedded null byte')
    return value


def _environment(env):
    entries = []
    for key, value in (os.environ if env is None else env).items():
        key = os.fsencode(key)
        if b'=' in key:
            raise ValueError('illegal environment variable name')
        entries.append(_encoded(key + b'=' + os.fsencode(value)))
    return entries


def _search_path(env):
    if env is None:
        env = os.environ
    value = env.get('PATH')
    if value is None:
        value = '/bin:/usr/bin'
    return os.fsencode(value).split(b':')


def _find_program(program, cwd, env):
    """The file to execute; its path starts in the child's directory."""
    if b'/' in program:
        return program
    denied = False
    for directory in _search_path(env):
        candidate = directory + b'/' + program if directory else program
        seen = candidate
        if cwd is not None and not candidate.startswith(b'/'):
            seen = cwd + b'/' + candidate
        try:
            mode = os.stat(os.fsdecode(seen)).st_mode
        except OSError:
            continue
        if stat.S_ISREG(mode) and os.access(os.fsdecode(seen), 1):
            # A name without a slash would be looked up again.
            return candidate if b'/' in candidate else b'./' + candidate
        denied = True
    code = errno.EACCES if denied else errno.ENOENT
    raise OSError(code, os.strerror(code), os.fsdecode(program))


def _check_directory(path):
    code = 0
    if not stat.S_ISDIR(os.stat(path).st_mode):
        code = errno.ENOTDIR
    elif not os.access(path, 1):
        code = errno.EACCES
    if code:
        raise OSError(code, os.strerror(code), path)


def _spawn(command, executable, cwd, env, child_in, child_out, child_err, flags):
    arguments = [_encoded(item) + b'\0' for item in command]
    entries = [entry + b'\0' for entry in _environment(env)]
    directory = None
    if cwd is not None:
        directory = _encoded(cwd)
        _check_directory(cwd)
    program = _find_program(_encoded(executable), directory, env)
    program_text = program + b'\0'
    directory_text = b'' if directory is None else directory + b'\0'

    failure = -1
    failure_writer = -1
    if not _DARWIN:
        failure, failure_writer = os.pipe()
    # The C arrays argv and envp, each up to its null pointer.
    strings = arguments + [None] + entries + [None]
    table = malloc(8 * len(strings))
    offset = 0
    for text in strings:
        if text is None:
            store_ptr(table, offset, null())
        else:
            store_ptr(table, offset, _bytes_data(text))
        offset += 8
    envp = ptr_add(table, 8 * len(arguments) + 8)
    try:
        report = -1
        if failure_writer >= 0:
            report = _above_standard(failure_writer, [])
        if directory is None:
            pid = spawn_process_redirect(
                _bytes_data(program_text), table, envp, null(),
                child_in, child_out, child_err, flags, report)
        else:
            pid = spawn_process_redirect(
                _bytes_data(program_text), table, envp, _bytes_data(directory_text),
                child_in, child_out, child_err, flags, report)
        if report >= 0 and report != failure_writer:
            close(report)
    finally:
        free(table)
        if failure_writer >= 0:
            close(failure_writer)
    code = -pid if pid < 0 else 0
    if failure >= 0:
        # The end of the file says that the program has started.
        try:
            reported = os.read(failure, 8) if code == 0 else b''
        finally:
            close(failure)
        if reported:
            wait_for_exit(pid, True)
            code = -int.from_bytes(reported, 'little', signed=True)
    if code:
        raise OSError(code, os.strerror(code), executable)
    return pid
