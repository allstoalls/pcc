"""Execute the real getcwd error bodies over the existing owned ABI model.

These bounded host models prove error classification and balanced cleanup.
Actual target syscalls and emitted execution require a rebuilt owned runtime.
"""

import errno
import ast
import os
from pathlib import Path

import pytest

from tests.python.test_owned_fdopen_provider import FileRuntime
from tests.python.test_foreign_address_leases import _functions


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py"


def cwd_runtime():
    runtime = FileRuntime()
    runtime.load(RUNTIME / "py_os_substrate.py")
    runtime.load_selected(RUNTIME / "freestanding_errno.py", {"pcc_errno_exception_kind"})
    return runtime


@pytest.mark.parametrize("number,kind", ((errno.ENOENT, 34), (errno.EACCES, 36), (errno.ERANGE, 14)))
def test_platform_failure_keeps_errno_subclass_message_and_args(number, kind):
    runtime = cwd_runtime()
    runtime.errno = number
    runtime.ns["pcc_platform_getcwd"] = lambda buffer, size: None
    assert runtime.ns["py_os_getcwd_str"]() is None
    error = runtime.error
    assert error.value[0] == kind
    assert error.attrs["errno"] == number
    assert error.attrs["strerror"].value == os.strerror(number)
    assert error.attrs["args"].value[0] == number
    assert error.attrs["args"].value[1] is error.attrs["strerror"]
    assert not runtime.frames and not runtime.leases


def test_raw_buffer_allocation_failure_is_memory_error_not_stale_errno():
    runtime = cwd_runtime()
    runtime.errno = errno.ENOENT
    runtime.ns["malloc"] = lambda size: None
    def forbidden(buffer, size):
        raise AssertionError("platform must not receive a missing buffer")
    runtime.ns["pcc_platform_getcwd"] = forbidden
    assert runtime.ns["py_os_getcwd_str"]() is None
    assert runtime.error.value[0] == 19
    assert not runtime.frames and not runtime.leases


def successful_platform(runtime):
    def getcwd(buffer, size):
        value = b"/owned/current\0"
        assert size >= len(value)
        buffer.memory.data[buffer.offset:buffer.offset + len(value)] = value
        return buffer
    return getcwd


def test_success_returns_independent_boxed_strings_and_keeps_errno():
    runtime = cwd_runtime()
    runtime.errno = errno.EACCES
    runtime.ns["pcc_platform_getcwd"] = successful_platform(runtime)
    first = runtime.ns["py_os_getcwd_str"]()
    second = runtime.ns["py_os_getcwd_str"]()
    assert first.value == second.value == "/owned/current"
    assert first is not second
    assert runtime.errno == errno.EACCES and runtime.error is None
    assert not runtime.frames and not runtime.leases


def test_boxing_allocation_failure_has_a_pending_memory_error():
    runtime = cwd_runtime()
    runtime.ns["pcc_platform_getcwd"] = successful_platform(runtime)
    runtime.ns["py_str_new"] = lambda pointer, size: None
    assert runtime.ns["py_os_getcwd_str"]() is None
    assert runtime.error.value[0] == 19
    assert not runtime.frames and not runtime.leases


@pytest.mark.parametrize("allocation", ("py_exc_new", "py_str_new", "py_tuple_new"))
def test_error_construction_failure_releases_partial_owners(allocation):
    runtime = cwd_runtime()
    runtime.errno = errno.ENOENT
    runtime.ns["pcc_platform_getcwd"] = lambda buffer, size: None
    original = runtime.ns[allocation]
    first = True
    def fail_once(*args):
        nonlocal first
        if first:
            first = False
            return None
        return original(*args)
    runtime.ns[allocation] = fail_once
    assert runtime.ns["py_os_getcwd_str"]() is None
    assert runtime.error.value[0] == 19
    assert not runtime.frames and not runtime.leases


def test_platform_contract_failure_never_invents_errno():
    runtime = cwd_runtime()
    runtime.errno = 0
    runtime.ns["pcc_platform_getcwd"] = lambda buffer, size: None
    assert runtime.ns["py_os_getcwd_str"]() is None
    assert runtime.error.value[0] == 7
    assert "did not publish errno" in runtime.error.value[1]
    assert "errno" not in runtime.error.attrs
    assert not runtime.frames and not runtime.leases


@pytest.mark.parametrize("machine,number", (("x86_64", 79), ("aarch64", 17)))
@pytest.mark.parametrize("status", (-errno.ENOENT, -errno.EACCES, 14))
def test_linux_leaf_preserves_real_kernel_status(machine, number, status):
    calls, errors = [], []
    buffer = object()
    namespace = {
        "target_platform_machine": lambda: machine,
        "load_i8": lambda text, offset: ord(text[offset]),
        "syscall6": lambda *args: calls.append(args) or status,
        "pcc_errno_set": errors.append,
        "null": lambda: None,
    }
    _functions(RUNTIME / "freestanding_linux_libc.py", {"getcwd_c"}, namespace)
    result = namespace["getcwd_c"](buffer, 8192)
    assert result is (None if status < 0 else buffer)
    assert calls == [(number, buffer, 8192, 0, 0, 0, 0)]
    assert errors == ([-status] if status < 0 else [])


def _windows_functions(names, namespace):
    """Load functions of the Windows C library with its map of error codes."""
    _functions(RUNTIME / "freestanding_errno.py", {"pcc_errno_from_windows"}, namespace)
    namespace["errno_from_windows"] = namespace["pcc_errno_from_windows"]
    _functions(RUNTIME / "freestanding_windows.py", {"error", "error_code"} | names, namespace)
    namespace["note_error"] = lambda code, number: None


@pytest.mark.parametrize("scenario,counts,winerror,encoded,expected", (
    ("first-query", (0,), 5, 0, errno.EACCES),
    ("second-query", (5, 0), 3, 0, errno.ENOENT),
    ("wide-allocation", (5,), 5, 0, errno.ENOMEM),
    ("grown-buffer", (5, 6), 5, 0, errno.ERANGE),
    ("encoding-buffer", (5, 4), 122, 0, errno.ERANGE),
    ("encoding-api", (5, 4), 5, 0, errno.EACCES),
    ("success", (5, 4), 5, 4, None),
))
def test_windows_status_is_captured_before_free(scenario, counts, winerror, encoded, expected):
    queries = list(counts)
    errors, events = [], []
    last_error = [winerror]
    buffer, wide = object(), object()
    def free(value):
        assert value is wide
        events.append("free")
        last_error[0] = 87
    def get_error():
        events.append("GetLastError")
        return last_error[0]
    namespace = {
        "GetCurrentDirectoryW": lambda size, pointer: queries.pop(0),
        "GetLastError": get_error,
        "WideCharToMultiByte": lambda *args: encoded,
        "malloc": lambda size: None if scenario == "wide-allocation" else wide,
        "free": free, "pcc_errno_set": errors.append,
        "ptr_is_null": lambda value: value is None,
        "null": lambda: None,
    }
    _windows_functions({"getcwd", "getcwd_c"}, namespace)
    result = namespace["getcwd_c"](buffer, 8192)
    assert result is (buffer if expected is None else None)
    assert errors == ([] if expected is None else [expected])
    if "free" in events:
        assert "GetLastError" not in events[events.index("free") + 1:]


def _failing_windows_call(winerror):
    """A namespace whose last error a later ``free`` overwrites."""
    last_error = [winerror]
    wide = object()

    def free(value):
        assert value is wide
        last_error[0] = 87

    return wide, {
        "GetLastError": lambda: last_error[0], "utf16": lambda path: path and wide,
        "free": free, "ptr_is_null": lambda value: value is None,
    }


@pytest.mark.parametrize("accepted,winerror,expected", (
    (1, 5, 0), (0, 2, -errno.ENOENT), (0, 5, -errno.EACCES),
))
def test_windows_directory_change_reports_its_own_error(accepted, winerror, expected):
    wide, namespace = _failing_windows_call(winerror)
    changed = []
    namespace["SetCurrentDirectoryW"] = lambda path: changed.append(path) or accepted
    _windows_functions({"change_directory"}, namespace)
    assert namespace["change_directory"](b"where\0") == expected
    assert changed == [wide]
    assert namespace["change_directory"](None) == -errno.EINVAL


@pytest.mark.parametrize("sizes,winerror,writes,expected", (
    # The handle takes the size, or fails for a reason that says so.
    ((1,), 5, None, 0), ((0,), 6, None, -errno.EBADF),
    # Access denied: a handle that is only read stays an error, one opened to
    # append gets the size through a second handle.
    ((0,), 5, 0, -errno.EACCES), ((0, 1), 5, 1, 0), ((0, 0), 5, 1, -errno.EACCES),
))
def test_windows_truncation_sets_the_end_of_the_open_file(sizes, winerror, writes, expected):
    calls, stored, answers, closed = [], {}, list(sizes), []

    def set_size(*arguments):
        calls.append(arguments)
        return answers.pop(0)

    def write(file, data, count, written, overlapped):
        assert writes is not None and file == ("handle", 7) and count == 0 and overlapped is None
        return writes

    namespace = {
        "GetLastError": lambda: winerror, "stack_alloc": lambda size: ("cell", size),
        "store_i64": lambda cell, offset, value: stored.update({(cell, offset): value}),
        "handle": lambda descriptor: ("handle", descriptor), "null": lambda: None,
        "SetFileInformationByHandle": set_size, "WriteFile": write,
        "ReOpenFile": lambda file, access, share, flags: ("writable", file, access, share, flags),
        "ptr_to_int": lambda file: 1, "CloseHandle": closed.append,
    }
    _windows_functions({"truncate_file"}, namespace)
    assert namespace["truncate_file"](7, 1 << 40) == expected
    # FileEndOfFileInfo with one 64-bit length.
    second = ("writable", ("handle", 7), 2, 7, 0)
    files = [("handle", 7), second][:len(sizes)]
    assert calls == [(file, 6, ("cell", 8), 8) for file in files] and stored == {(("cell", 8), 0): 1 << 40}
    assert closed == files[1:]
    assert namespace["truncate_file"](7, -1) == -errno.EINVAL and len(calls) == len(sizes)


def test_platform_call_uses_named_standard_abi_and_matching_exports():
    path = RUNTIME / "freestanding_platform_fs.py"
    tree = ast.parse(path.read_text())
    unsafe_names = {alias.name for node in tree.body
                    if isinstance(node, ast.ImportFrom) and node.module == "pcc.unsafe"
                    for alias in node.names}
    assert "getcwd" not in unsafe_names
    declaration = next(node.value for node in tree.body
                       if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == "_getcwd_c"
                               for target in node.targets))
    assert ast.literal_eval(declaration.args[0]) == "getcwd"
    assert tuple(value.id for value in declaration.args[1].elts) == ("c_ptr", "c_size_t")
    assert declaration.args[2].id == "c_ptr"
    calls = []
    result = object()
    namespace = {"_getcwd_c": lambda *args: calls.append(args) or result}
    _functions(path, {"pcc_platform_getcwd"}, namespace)
    buffer = object()
    assert namespace["pcc_platform_getcwd"](buffer, 8192) is result
    assert calls == [(buffer, 8192)]
    for filename in ("freestanding_linux_libc.py", "freestanding_windows.py"):
        tree = ast.parse((RUNTIME / filename).read_text())
        leaf = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "getcwd_c")
        exported = leaf.decorator_list[0]
        assert exported.func.id == "c_abi_typed_export"
        assert tuple(ast.literal_eval(value) for value in exported.args) == (
            "getcwd", "ptr", ("ptr", "u64"),
        )
