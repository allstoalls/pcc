"""Windows subprocess: host checks of the real provider.

The host model substitutes only the OS boundary; it is not a Windows run.
The Windows wheel gate runs the real shell suffix using test_platform_machine_provider.
"""
import importlib.util
import locale
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
STDLIB = ROOT / "pcc" / "stdlib"
RUNTIME = ROOT / "pcc" / "runtime" / "py"


def _load(path):
    spec = importlib.util.spec_from_file_location("_windows_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def provider():
    module = _load(STDLIB / "_subprocess_windows.py")
    module._errno_public = lambda number: number
    return module


@pytest.mark.parametrize("image, valid", [
    (r"C:\Windows\System32\cmd.exe", True),
    (r"D:/Windows with spaces/cmd.exe", True),
    (r"\\server\share\cmd.exe", True),
    ("cmd.exe", False),
    (r"C:cmd.exe", False),
    (r"\Windows\System32\cmd.exe", False),
    (r"\..\cmd.exe", False),
    (r"\\?\C:\cmd.exe", False),
    (r"\\.\C:\cmd.exe", False),
    (r"\\server", False),
    ("\\\\server\\", False),
    (r"\\server\\cmd.exe", False),
    ('C:\\Windows\\bad"cmd.exe', False),
    ("C:\\bad\rcmd.exe", False),
    ("", False),
])
def test_absolute_shell_path_agrees_at_api_and_owned_boundary(provider, monkeypatch, image, valid):
    # Evaluate the actual raw owner with its memory read primitives replaced.
    import pcc.unsafe as unsafe
    monkeypatch.setattr(unsafe, "define_global_ptr_null", lambda *args: None)
    monkeypatch.setattr(unsafe, "define_global_i8", lambda *args: None)
    process = _load(RUNTIME / "freestanding_windows_process.py")
    monkeypatch.setattr(process, "ptr_is_null", lambda p: p is None)
    monkeypatch.setattr(process, "length", len)
    monkeypatch.setattr(process, "load_i8", lambda p, i: p[i])
    assert provider._shell_absolute(image) is valid
    assert bool(process.shell_application_absolute(image.replace("/", "\\").encode())) is valid


def test_shell_keeps_cmd_grammar_and_parent_application(provider, monkeypatch):
    app = r"C:\Windows with spaces\cmd.exe"
    command = r'echo "a b" & echo %PCC_TEST% ^| echo x' + "\\"
    monkeypatch.setenv("ComSpec", app)
    monkeypatch.setenv("SystemRoot", r"X:\other")
    assert provider._shell_command(command) == [app, '"' + app + '" /d /c "' + command + '"']
    monkeypatch.delenv("ComSpec")
    monkeypatch.setenv("SystemRoot", r"R:/Windows")
    assert provider._shell_command("ver") == [
        r"R:\Windows\System32\cmd.exe", '"R:\\Windows\\System32\\cmd.exe" /d /c "ver"',
    ]
    for invalid in ("cmd.exe", r"C:cmd.exe", '"C:\\cmd.exe"', r"\cmd.exe"):
        monkeypatch.setenv("ComSpec", invalid)
        with pytest.raises(FileNotFoundError):
            provider._shell_command("ver")
    monkeypatch.delenv("ComSpec")
    monkeypatch.setenv("SystemRoot", "relative")
    with pytest.raises(FileNotFoundError):
        provider._shell_command("ver")
    assert not provider._shell_absolute("C:\\bad\0cmd.exe")
    with pytest.raises(ValueError, match="null"):
        provider._shell_command("ver\0")
    with pytest.raises(NotImplementedError, match="command string"):
        provider._shell_command(["ver"])


def _capture_model(module, monkeypatch, *, pid=17, rc=0, data=b"caf\xe9\r\n", failure=None):
    events = []
    def start(args, env, cwd, input_fd, output, error, flags):
        events.append(("start", args, env, cwd, input_fd, output, error, flags))
        if failure is not None:
            raise failure
        return 101
    monkeypatch.setattr(module, "py_subprocess_capture_start_redirected", start)
    monkeypatch.setattr(module, "py_subprocess_capture_start", lambda *args: events.append(("old", args)) or 101)
    monkeypatch.setattr(module, "py_subprocess_capture_pid", lambda handle: pid)
    monkeypatch.setattr(module, "py_subprocess_capture_wait", lambda handle, timeout: events.append(("wait", handle, timeout)) or rc)
    monkeypatch.setattr(module, "py_subprocess_capture_read", lambda handle, stream: data if stream == 1 else None)
    monkeypatch.setattr(module, "py_subprocess_capture_close", lambda handle: events.append(("close_capture", handle)))
    monkeypatch.setattr(os, "open", lambda path, flags: events.append(("open", path, flags)) or 41)
    monkeypatch.setattr(os, "close", lambda fd: events.append(("close_fd", fd)))
    monkeypatch.setattr(locale, "getencoding", lambda: "cp1252")
    monkeypatch.setenv("ComSpec", r"C:\Windows\System32\cmd.exe")
    return events


def test_stock_platform_arguments_use_owned_shell_and_locale(provider, monkeypatch):
    events = _capture_model(provider, monkeypatch)
    environment = {"ComSpec": r"X:\untrusted\cmd.exe", "PATH": r"X:\untrusted"}
    out = provider.check_output("ver", stdin=provider.DEVNULL, stderr=provider.DEVNULL,
                                text=True, encoding="locale", shell=True,
                                env=environment, cwd=r"X:\child", timeout=2)
    assert out == "café\n"
    assert events == [
        ("open", os.devnull, os.O_RDONLY),
        ("start", [r"C:\Windows\System32\cmd.exe", '"C:\\Windows\\System32\\cmd.exe" /d /c "ver"'],
         environment, r"X:\child", 41, -2, -3, 4),
        ("close_fd", 41),
        ("wait", 101, 2000),
        ("close_capture", 101),
    ]


@pytest.mark.parametrize("pid, failure, expected", [
    (-2, None, FileNotFoundError),
    (-9, None, OSError),
    (17, RuntimeError("spawn failure"), RuntimeError),
])
def test_owned_stdin_null_descriptor_closed_on_spawn_error(provider, monkeypatch, pid, failure, expected):
    events = _capture_model(provider, monkeypatch, pid=pid, failure=failure)
    with pytest.raises(expected) as caught:
        provider.run("ver", stdin=provider.DEVNULL, stderr=provider.DEVNULL, shell=True)
    if pid == -2:
        assert caught.value.filename == r"C:\Windows\System32\cmd.exe"
    assert events[-1] == (("close_fd", 41) if failure else ("close_capture", 101))
    assert events.count(("close_fd", 41)) == 1
    assert not any(e[0] == "wait" for e in events)


def test_borrowed_stdin_and_original_command_preserved(provider, monkeypatch):
    events = _capture_model(provider, monkeypatch, rc=4)
    class File:
        def fileno(self):
            return 52
    with pytest.raises(provider.CalledProcessError) as caught:
        provider.run("exit /b 4", shell=True, stdin=File(), check=True)
    assert (caught.value.cmd, caught.value.returncode) == ("exit /b 4", 4)
    assert events[0][-4:] == (52, -1, -1, 4)
    assert not any(e[0] in ("open", "close_fd") for e in events)
    events.clear()
    result = provider.run(["program.exe"], stdin=0)
    assert result.returncode == 4 and events[0][-4:] == (0, -1, -1, 0)
    events.clear()
    provider.run(["program.exe"], stdout=provider.PIPE)
    assert events[0][0] == "old"


@pytest.mark.parametrize("kwargs", [
    {"stdin": -1}, {"input": b"data"}, {"creationflags": 0},
    {"shell": True, "stdin": -2}, {"shell": True, "stdout": -2},
])
def test_unsupported_options_fail_before_open_or_spawn(provider, monkeypatch, kwargs):
    events = _capture_model(provider, monkeypatch)
    with pytest.raises((NotImplementedError, ValueError)):
        provider.run("ver", **kwargs)
    assert not events


@pytest.mark.parametrize("value", [1.5, "41", None, -1, -3])
def test_invalid_file_descriptor_does_not_spawn_or_close(provider, monkeypatch, value):
    events = _capture_model(provider, monkeypatch)
    class File:
        def fileno(self):
            return value
    error = ValueError if isinstance(value, int) else TypeError
    with pytest.raises(error):
        provider.run("ver", shell=True, stdin=File())
    assert not events


def test_timeout_and_text_errors_use_original_command(provider, monkeypatch):
    events = _capture_model(provider, monkeypatch, rc=-1000, data=b"line\r\n")
    with pytest.raises(provider.TimeoutExpired) as caught:
        provider.run("ver", shell=True, text=True, timeout=0.125, stdout=provider.PIPE)
    assert (caught.value.cmd, caught.value.timeout, caught.value.output) == ("ver", 0.125, "line\n")
    assert ("wait", 101, 125) in events and events[-1] == ("close_capture", 101)
    assert provider._translate_output(b"\x81\r\n", "locale", "replace") == "\ufffd\n"
    with pytest.raises(UnicodeDecodeError):
        provider._translate_output(b"\x81", "locale", "strict")
    monkeypatch.setattr(locale, "getencoding", lambda: "cp999999")
    with pytest.raises(LookupError):
        provider._translate_output(b"a", "locale", "strict")


@pytest.mark.parametrize("page", [1252, 936, 65001])
def test_windows_locale_uses_actual_ansi_code_page(monkeypatch, page):
    module = _load(STDLIB / "_locale_windows.py")
    assert module._get_acp.symbol == "GetACP"
    monkeypatch.setattr(module, "_get_acp", lambda: page)
    assert module._ansi_encoding() == "cp" + str(page)


@pytest.mark.parametrize("raw_mode,failure", [
    (True, None), (False, None), (True, "duplicate"), (True, "create"),
])
def test_actual_windows_spawn_owner_handle_scope_and_raw_command(monkeypatch, raw_mode, failure):
    """Exercise the exact low-level owner with simulated Win32 calls.

    The new path changes only the command buffer and show flag: the owner
    must still duplicate only stdin/stdout/stderr, restrict inheritance to
    those duplicates and close them on success *and* each tested failure.
    """
    import pcc.unsafe as unsafe

    monkeypatch.setattr(unsafe, "define_global_ptr_null", lambda *args: None)
    monkeypatch.setattr(unsafe, "define_global_i8", lambda *args: None)
    process = _load(RUNTIME / "freestanding_windows_process.py")

    class Memory:
        def __init__(self, size=0, tag=None):
            self.data = {}
            self.tag = tag

    def unpack(pointer, offset=0):
        if isinstance(pointer, tuple):
            return pointer[0], pointer[1] + offset
        return pointer, offset

    def store(pointer, index, value):
        block, offset = unpack(pointer, index)
        block.data[offset] = value

    def load(pointer, index):
        block, offset = unpack(pointer, index)
        return block.data.get(offset, 0)

    allocations = []
    freed = []
    closed = []
    duplicates = []
    inherited = []
    calls = []
    children = []

    def alloc(size=0, tag=None):
        value = Memory(size, tag)
        allocations.append(value)
        return value

    def release(value):
        if value is not None:
            assert value in allocations and value not in freed
            freed.append(value)

    def duplicate(owner, source, target, out, access, inherit, options):
        assert (owner, target, access, inherit, options) == (501, 501, 0, 1, 2)
        if failure == "duplicate" and source == 12:
            return 0
        value = source + 1000
        duplicates.append(value)
        store(out, 0, value)
        return 1

    def initialize(attributes, count, flags, size):
        assert count == 1 and flags == 0
        if attributes is None:
            store(size, 0, 64)
            return 0
        return 1

    def update(attributes, flags, attribute, handles, byte_count, a, b):
        assert flags == 0 and attribute == 131074 and (a, b) == (None, None)
        inherited.extend(load(handles, n) for n in range(0, byte_count, 8))
        return 1

    def create(image, command, security, thread_security, inherit, flags,
               environment, directory, startup, info):
        assert image.tag == ("utf16", application)
        assert command.tag == (("utf16", raw_command) if raw_mode else ("crt", argv))
        assert security is None and thread_security is None
        assert inherit == 1 and flags == 1028 | 524288
        assert environment.tag == ("env", envp)
        assert directory.tag == ("utf16", cwd)
        assert load(startup, 0) == 112 and load(startup, 60) == (257 if raw_mode else 256)
        assert [load(startup, n) for n in (80, 88, 96)] == [1011, 1012, 1013]
        assert inherited == duplicates == [1011, 1012, 1013]
        calls.append("create")
        if failure == "create":
            return 0
        store(info, 0, 601)
        store(info, 8, 602)
        store(info, 16, 603)
        return 1

    replacements = {
        "malloc": alloc, "free": release, "stack_alloc": Memory,
        "store_i8": store, "store_i32": store, "store_i64": store, "store_ptr": store,
        "load_i8": load, "load_i32": load, "load_i64": load, "load_ptr": load,
        "ptr_add": lambda p, i: unpack(p, i), "ptr_is_null": lambda p: p is None,
        "ptr_to_int": lambda p: p, "null": lambda: None,
        "utf16": lambda p: alloc(tag=("utf16", p)),
        "command_line": lambda p: alloc(tag=("crt", p)),
        "environment_block": lambda p: alloc(tag=("env", p)),
        "shell_application_absolute": lambda path: int(path == application),
        "GetCurrentProcess": lambda: 501, "DuplicateHandle": duplicate,
        "InitializeProcThreadAttributeList": initialize, "UpdateProcThreadAttribute": update,
        "DeleteProcThreadAttributeList": lambda p: calls.append("delete_attributes"),
        "CloseHandle": lambda p: closed.append(p) or 1,
        "CreateJobObjectW": lambda *args: 604,
        "SetInformationJobObject": lambda *args: 1,
        "CreateProcessW": create,
        "error": lambda: -2 if failure == "create" else -9,
        "AssignProcessToJobObject": lambda a, b: int((a, b) == (604, 601)),
        "ResumeThread": lambda thread: int(thread == 602),
        "lock": lambda: None, "unlock": lambda: None,
        "global_load_ptr": lambda name: None,
        "global_store_ptr": lambda name, pointer: children.append(pointer),
    }
    for name, value in replacements.items():
        monkeypatch.setattr(process, name, value)
    application = r"C:\Windows\System32\cmd.exe"
    raw_command = '"' + application + '" /d /c "ver"'
    argv = [application, raw_command]
    envp = ["PATH=child"]
    cwd = r"X:\child"
    result = process.spawn_with_command(application, argv, envp, 11, 12, 13,
                                        cwd, raw_command if raw_mode else None)
    if failure == "duplicate":
        assert result == -9 and calls == [] and inherited == []
        assert closed == [1011]
    elif failure == "create":
        assert result == -2 and calls == ["create", "delete_attributes"]
        assert closed == [1011, 1012, 1013, 604]
    else:
        assert result == 603 and calls == ["create", "delete_attributes"]
        assert closed == [1011, 1012, 1013, 602]
        assert len(children) == 1
        assert [load(children[0], n) for n in (8, 16, 24)] == [603, 601, 604]
    assert not {11, 12, 13} & set(closed)  # caller handles stay borrowed
    assert set(allocations) - set(freed) == set(children)


@pytest.mark.parametrize("target,args,flags,expected", [
    (b"win32", [b"C:\\Windows\\cmd.exe", b"raw"], 4, 17),
    (b"win32", [b"C:\\Windows\\cmd.exe"], 4, -22),
    (b"win32", [b"C:\\Windows\\cmd.exe", b"raw", b"extra"], 4, -22),
    (b"win32", [b"C:\\Windows\\cmd.exe", b"raw"], 5, -22),
    (b"win32", [b"C:\\Windows\\cmd.exe", b"raw"], 8, -22),
    (b"linux", [b"C:\\Windows\\cmd.exe", b"raw"], 4, -22),
])
def test_actual_capture_owner_raw_mode_never_searches_and_keeps_nul_distinct(
        monkeypatch, target, args, flags, expected):
    import pcc.unsafe as unsafe

    for name in ("define_global_ptr_null", "define_global_i32", "define_global_i64"):
        monkeypatch.setattr(unsafe, name, lambda *args: None)
    capture = _load(RUNTIME / "py_process_substrate.py")
    events = []

    def store(block, offset, value):
        block[offset] = value

    def load(block, offset):
        return block[offset]

    def memcpy(block, value, size):
        block["bytes"] = value[:size]

    def never(*args):
        raise AssertionError("raw cmd.exe application must not be searched or resolved against cwd")

    def spawn(path, items, env, directory, stdin_fd, stdout_fd, stderr_fd, mode, error_fd):
        events.append(("spawn", path["bytes"], env, directory["bytes"],
                       stdin_fd, stdout_fd, stderr_fd, mode, error_fd))
        assert items[0] == args[0] and items[8] == args[1]
        return 17

    replacements = {
        "malloc": lambda size: {}, "stack_alloc": lambda size: {},
        "free": lambda block: None, "null": lambda: None,
        "ptr_is_null": lambda p: p is None, "ptr_eq": lambda a, b: a is b,
        "_none": lambda: None, "store_i64": store, "store_ptr": store, "store_i8": store,
        "load_i64": load, "load_ptr": load, "load_i8": load,
        "target_sys_platform": lambda: target, "strlen": len, "memcpy": memcpy,
        "py_str_utf8": lambda p: p, "py_obj_len": len,
        "platform_env_snapshot": lambda: [b"parent environment"],
        "_build_exec_env": lambda mapping: [b"child environment"],
        "build_exec_argv": lambda values: {8 * i: value for i, value in enumerate(values)},
        "free_exec_argv": lambda items, count: None,
        "platform_env_snapshot_free": lambda env: None,
        "platform_process_resolve": never, "access": never,
        "cstr": lambda value: value,
        "open_file": lambda path, mode, disposition: events.append(
            ("open", path, mode, disposition)) or 55,
        "spawn_process_redirect": spawn,
        "close": lambda fd: events.append(("close", fd)),
    }
    for name, value in replacements.items():
        monkeypatch.setattr(capture, name, value)
    handle = capture.py_subprocess_capture_start_redirected(
        args, {"ComSpec": "untrusted"}, b"X:\\child", 41, 52, -3, flags)
    assert capture.py_subprocess_capture_pid(handle) == expected
    capture.py_subprocess_capture_close(handle)
    if expected == 17:
        assert events == [
            ("open", "NUL", 1, 0),
            ("spawn", args[0], [b"child environment"], b"X:\\child",
             41, 52, 55, 4, -1),
            ("close", 55),
        ]
    else:
        assert not events



@pytest.mark.parametrize("argv,flags", [
    (None, 4),
    ({0: b"C:\\Windows\\cmd.exe"}, 4),
    ({0: None, 8: b"raw"}, 4),
    ({0: b"C:\\Windows\\cmd.exe", 8: b"raw", 16: b"extra"}, 4),
    ({0: b"C:\\Windows\\cmd.exe", 8: b"raw"}, 5),
])
def test_raw_windows_redirect_rejects_invalid_vector_and_flags(monkeypatch, argv, flags):
    import pcc.unsafe as unsafe

    monkeypatch.setattr(unsafe, "define_global_ptr_null", lambda *args: None)
    monkeypatch.setattr(unsafe, "define_global_i8", lambda *args: None)
    process = _load(RUNTIME / "freestanding_windows_process.py")
    monkeypatch.setattr(process, "GetStdHandle", lambda fd: 11)
    monkeypatch.setattr(process, "fd_handle", lambda fd: 11)
    monkeypatch.setattr(process, "ptr_is_null", lambda ptr: ptr is None)
    monkeypatch.setattr(process, "ptr_to_int", lambda ptr: ptr)
    monkeypatch.setattr(process, "load_ptr", lambda ptr, offset: ptr.get(offset))
    def never(*args):
        raise AssertionError("invalid raw redirect attempted to spawn")
    monkeypatch.setattr(process, "spawn", never)
    monkeypatch.setattr(process, "spawn_with_command", never)
    assert process.spawn_process_redirect(b"C:\\Windows\\cmd.exe", argv, None, None,
                                         -1, -1, -1, flags, -1) == -22
