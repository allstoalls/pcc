"""subprocess for a Windows program: run, check_output, check_call and a
command-only Popen, over the runtime's process functions."""
# CPython's subprocess.py stands on _winapi, which pcc does not have yet.

from __future__ import annotations

from pcc.extern import extern, c_int, c_int64, c_ptr, c_obj, c_rawptr, c_void

py_subprocess_check_output = extern(
    "py_subprocess_check_output",
    (c_ptr,),
    c_obj,
)
py_subprocess_run = extern(
    "py_subprocess_run",
    (c_ptr, c_int),
    c_int64,
)
py_subprocess_run_timeout = extern(
    "py_subprocess_run_timeout",
    (c_ptr, c_int, c_int64),
    c_int64,
)
py_subprocess_run_env = extern(
    "py_subprocess_run_env",
    (c_ptr, c_int, c_obj),
    c_int64,
)
# Redirected streams: start returns a malloc-owned handle (see
# py_process_substrate); read returns NEW bytes or None per stream.
py_subprocess_capture_start = extern(
    "py_subprocess_capture_start",
    (c_obj, c_obj, c_obj, c_int64, c_int64),
    c_rawptr,
)
py_subprocess_capture_start_redirected = extern(
    "py_subprocess_capture_start_redirected",
    (c_obj, c_obj, c_obj, c_int64, c_int64, c_int64, c_int64),
    c_rawptr,
)
py_subprocess_capture_pid = extern("py_subprocess_capture_pid", (c_rawptr,), c_int64)
_errno_public = extern("pcc_errno_public", (c_int64,), c_int64)
py_subprocess_capture_wait = extern(
    "py_subprocess_capture_wait", (c_rawptr, c_int64), c_int64
)
py_subprocess_capture_read = extern(
    "py_subprocess_capture_read", (c_rawptr, c_int64), c_obj
)
py_subprocess_capture_close = extern("py_subprocess_capture_close", (c_rawptr,), c_void)

_TIMEOUT_RETURN_CODE = -124
# The Windows platform redirect ABI uses bit 2 for an explicit application and
# raw cmd.exe command line (not a vector to CRT-quote).
_SHELL_RAW_COMMAND = 4


class CalledProcessError(Exception):
    def __init__(self, returncode: int, cmd, output=None, stderr=None) -> None:
        super().__init__(returncode, cmd, output, stderr)
        self.returncode = returncode
        self.cmd = cmd
        self.output = output
        self.stderr = stderr

    def __str__(self) -> str:
        code = self.returncode
        if isinstance(code, int) and code < 0:
            import signal
            try:
                name = repr(signal.Signals(-code))
            except ValueError:
                return f"Command '{self.cmd}' died with unknown signal {-code}."
            return f"Command '{self.cmd}' died with {name}."
        return f"Command {self.cmd!r} returned non-zero exit status {code}."

    @property
    def stdout(self):
        # Alias for output, as in CPython.
        return self.output

    @stdout.setter
    def stdout(self, value):
        self.output = value


class TimeoutExpired(Exception):
    def __init__(self, cmd, timeout, output=None, stderr=None) -> None:
        super().__init__(cmd, timeout, output, stderr)
        self.cmd = cmd
        self.timeout = timeout
        self.output = output
        self.stderr = stderr

    def __str__(self) -> str:
        return f"Command '{self.cmd}' timed out after {self.timeout} seconds"

    @property
    def stdout(self):
        return self.output

    @stdout.setter
    def stdout(self, value):
        self.output = value


class CompletedProcess:
    def __init__(self, args, returncode: int, stdout=None, stderr=None) -> None:
        self.args = args
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr

    def check_returncode(self) -> None:
        if self.returncode != 0:
            raise CalledProcessError(
                self.returncode,
                self.args,
                self.stdout,
                self.stderr,
            )


PIPE = -1
STDOUT = -2
DEVNULL = -3


def _stream_spec(value, name) -> int:
    if value is None:
        return -1
    if value == PIPE:
        return -2
    if value == DEVNULL:
        return -3
    if value == STDOUT:
        if name == "stderr":
            return -4
        raise ValueError("STDOUT can only be used for stderr")
    if isinstance(value, int):
        if value < 0:
            raise ValueError("invalid " + name + " file descriptor")
        return value
    return value.fileno()


def _translate_output(data, encoding, errors):
    # Popen.communicate's text mode: decode, then universal newlines.
    if data is None:
        return None
    if encoding == "locale":
        import locale
        encoding = locale.getencoding()
    text = data.decode("utf-8" if encoding is None else encoding,
                       "strict" if errors is None else errors)
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _shell_absolute(path):
    # The Windows shell must never be found relative to the parent's CWD,
    # the child's CWD, or PATH. Accept drive-rooted paths and ordinary UNC
    # paths, not drive-relative, root-relative or device namespace paths.
    if not path or '"' in path:
        return False
    for ch in path:
        if ord(ch) < 32:
            return False
    path = path.replace("/", "\\")
    if len(path) >= 3 and path[0] in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ" \
            and path[1:3] == ":\\":
        return True
    if path.startswith("\\\\"):
        parts = path[2:].split("\\")
        return (len(parts) >= 2 and parts[0] not in ("", ".", "?")
                and bool(parts[1]))
    return False


def _shell_command(args):
    import os

    if not isinstance(args, str):
        raise NotImplementedError("Windows subprocess shell= requires a command string")
    if "\0" in args:
        raise ValueError("embedded null character")
    # Like CPython, use the parent's environment even when env= replaces
    # the child's. An invalid explicit ComSpec is not a request to search.
    application = os.environ.get("ComSpec")
    if not application:
        root = os.environ.get("SystemRoot")
        if not _shell_absolute(root):
            raise FileNotFoundError(2, "No fully qualified Windows shell")
        application = root.rstrip("\\/") + "\\System32\\cmd.exe"
    if not _shell_absolute(application):
        raise FileNotFoundError(2, "No fully qualified Windows shell", application)
    application = application.replace("/", "\\")
    # cmd.exe parses a *command string*, not CRT-quoted argv elements.
    # /d disables AutoRun; the outer quotes are the /c command boundary.
    # The caller explicitly chose shell=True, so leave the interior intact.
    return [application, '"' + application + '" /d /c "' + args + '"']


def _input_descriptor(stdin):
    if stdin is None:
        return -1
    if stdin == DEVNULL:
        return -3
    if stdin == PIPE:
        raise NotImplementedError("subprocess stdin=PIPE is not implemented")
    if stdin == STDOUT:
        raise ValueError("STDOUT can only be used for stderr")
    spec = stdin if isinstance(stdin, int) else stdin.fileno()
    if not isinstance(spec, int):
        raise TypeError("stdin file descriptor must be an integer")
    if spec < 0:
        raise ValueError("invalid stdin file descriptor")
    return spec


def _program_name(args):
    if isinstance(args, str):
        return args
    return str(args[0])


def _run_redirected(args, check, stdin, stdout, stderr, timeout, text, encoding,
                    errors, env, cwd, shell) -> CompletedProcess:
    out_spec = _stream_spec(stdout, "stdout")
    err_spec = _stream_spec(stderr, "stderr")
    in_spec = _input_descriptor(stdin)
    spawn_args = _shell_command(args) if shell else args
    timeout_ms = 0
    if timeout is not None:
        timeout_ms = int(timeout * 1000)
        if timeout_ms <= 0:
            timeout_ms = 1
    if cwd is not None:
        cwd = str(cwd)
    if shell or stdin is not None:
        # DEVNULL on stdin needs a readable handle, not the write-only NUL
        # shared by redirected outputs. Caller-supplied fds remain borrowed.
        if in_spec == -3:
            import os
            in_spec = os.open(os.devnull, os.O_RDONLY)
            try:
                handle = py_subprocess_capture_start_redirected(
                    spawn_args, env, cwd, in_spec, out_spec, err_spec,
                    _SHELL_RAW_COMMAND if shell else 0)
            finally:
                os.close(in_spec)
        else:
            handle = py_subprocess_capture_start_redirected(
                spawn_args, env, cwd, in_spec, out_spec, err_spec,
                _SHELL_RAW_COMMAND if shell else 0)
    else:
        handle = py_subprocess_capture_start(args, env, cwd, out_spec, err_spec)
    pid = py_subprocess_capture_pid(handle)
    if pid < 0:
        py_subprocess_capture_close(handle)
        if pid == -2:
            raise FileNotFoundError(2, "No such file or directory", _program_name(spawn_args))
        raise OSError(_errno_public(-pid), "subprocess spawn failed")
    try:
        returncode = py_subprocess_capture_wait(handle, timeout_ms)
        output = py_subprocess_capture_read(handle, 1)
        error_output = py_subprocess_capture_read(handle, 2)
    finally:
        py_subprocess_capture_close(handle)
    if text:
        output = _translate_output(output, encoding, errors)
        error_output = _translate_output(error_output, encoding, errors)
    if returncode == -1000:
        raise TimeoutExpired(args, timeout, output, error_output)
    result = CompletedProcess(args, returncode, output, error_output)
    if check:
        result.check_returncode()
    return result


def run(
    args,
    *,
    shell=False,
    check=False,
    capture_output=False,
    text=False,
    input=None,
    stdin=None,
    stdout=None,
    stderr=None,
    timeout=None,
    encoding=None,
    errors=None,
    universal_newlines=None,
    env=None,
    cwd=None,
    **kwargs,
) -> CompletedProcess:
    if input is not None:
        raise NotImplementedError("subprocess input= is not implemented")
    if kwargs:
        raise NotImplementedError("subprocess advanced options are not implemented")
    if capture_output:
        if stdout is not None or stderr is not None:
            raise ValueError(
                "stdout and stderr arguments may not be used with capture_output."
            )
        stdout = PIPE
        stderr = PIPE
    text_mode = (
        bool(text) or bool(universal_newlines)
        or encoding is not None or errors is not None
    )
    if (shell or stdin is not None or stdout is not None or stderr is not None
            or cwd is not None or (env is not None and timeout is not None)):
        return _run_redirected(args, check, stdin, stdout, stderr, timeout,
                               text_mode, encoding, errors, env, cwd, shell)
    capture = 0
    if env is not None:
        # CPython replaces the environment rather than extending it.
        rc = py_subprocess_run_env(args, capture, env)
    elif timeout is None:
        rc = py_subprocess_run(args, capture)
    else:
        timeout_ms = int(timeout * 1000)
        if timeout_ms <= 0:
            timeout_ms = 1
        rc = py_subprocess_run_timeout(args, capture, timeout_ms)
        if rc == _TIMEOUT_RETURN_CODE:
            raise TimeoutExpired(args, timeout)
    result = CompletedProcess(args, rc, None, None)
    if check:
        result.check_returncode()
    return result


def check_output(args, **kwargs):
    if kwargs:
        return run(args, stdout=PIPE, check=True, **kwargs).stdout
    return py_subprocess_check_output(args)


def check_call(args, **kwargs) -> int:
    result = run(args, check=True, **kwargs)
    return result.returncode


class Popen:
    """Runs the command to its end; streams and options are not implemented."""

    def __init__(self, args, **kwargs) -> None:
        if kwargs:
            raise NotImplementedError("unsupported Popen option: " + next(iter(kwargs)))
        self.args = args
        self.stdin = None
        self.stdout = None
        self.stderr = None
        self.pid = None
        self.returncode = py_subprocess_run(args, 0)

    def wait(self, timeout=None):
        return self.returncode

    def communicate(self, input=None, timeout=None):
        if input is not None:
            raise NotImplementedError("communicate with input is not implemented")
        return (None, None)

    def poll(self):
        return self.returncode

    def terminate(self):
        """Nothing to do: the process has ended."""

    kill = terminate
