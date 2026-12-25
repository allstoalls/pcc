"""Exercise the actual private helper, not an invented Windows API."""
import ast
import ntpath
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
PATHS = (
    "", "module.py", "pkg/module.py", "pkg\\module.py",
    "C:", "C:module.py", "C:/", "C:\\", "C:/work/item.py",
    "D:\\work\\item.py", "C:/work/文件😀.py", "/work/item.py",
    "\\work\\item.py", "//server/share", "//server/share/item.py",
    "\\\\server\\share\\item.py", "//server/share😀/item.py", "//?/C:/work/item.py",
    "\\\\?\\C:\\work\\item.py", "//?/UNC/server/share/item.py",
    "\\\\?\\UNC\\server\\share\\item.py",
)


def _wide(text):
    return text.encode("utf-16-le", "surrogatepass")


class RawBuffer:
    def __init__(self, api, fail_alloc=False):
        self.api = api
        self.fail_alloc = fail_alloc
        self.buffer = None
        self.calls = self.frees = 0

    def malloc(self, size):
        assert self.buffer is None
        if not self.fail_alloc:
            self.buffer = bytearray(size)
        return self.buffer

    def store(self, buffer, offset, value):
        assert buffer is self.buffer
        buffer[offset] = value

    def free(self, buffer):
        assert buffer is self.buffer
        self.buffer = None
        self.frees += 1

    def skip(self, buffer, slot):
        assert buffer is self.buffer and slot == [None]
        self.calls += 1
        return self.api(buffer, slot)

    @staticmethod
    def difference(end, buffer):
        assert end[0] is buffer
        return end[1]


def _load(api, fail_alloc=False):
    source = ast.parse((ROOT / "pcc/stdlib/nt.py").read_text())
    names = {"fspath", "_path_splitroot"}
    functions = [node for node in source.body if isinstance(node, ast.FunctionDef)
                 and node.name in names]
    assert {node.name for node in functions} == names
    declaration = next(node.value for node in source.body if isinstance(node, ast.Assign)
                       and any(isinstance(t, ast.Name) and t.id == "_path_skip_root"
                               for t in node.targets))
    assert ast.dump(declaration) == ast.dump(ast.parse(
        'extern("PathCchSkipRoot", (c_rawptr, c_rawptr), c_int)', mode="eval").body)
    raw = RawBuffer(api, fail_alloc)
    namespace = {
        "malloc": raw.malloc, "free": raw.free, "store_i8": raw.store,
        "stack_alloc": lambda size: [None],
        "store_ptr": lambda slot, offset, value: slot.__setitem__(0, value),
        "load_ptr": lambda slot, offset: slot[0], "ptr_diff": raw.difference,
        "null": lambda: None, "ptr_is_null": lambda value: value is None,
        "_path_skip_root": raw.skip,
    }
    exec(compile(ast.Module(functions, type_ignores=[]), "<owned-nt>", "exec"),
         namespace)
    return namespace["_path_splitroot"], raw


def _decision(text, consumed, status):
    def skip(buffer, slot):
        assert bytes(buffer) == _wide(text.replace("/", "\\")) + b"\0\0"
        if status >= 0:
            slot[0] = (buffer, len(_wide(consumed)))
        return status
    return skip


def _real_api(buffer, slot):
    # Windows-only host reference via the OS API-set contract. A physical
    # DLL named after Pathcch.lib is not required (Windows 10.0.16299+).
    import ctypes
    function = ctypes.WinDLL("api-ms-win-core-path-l1-1-0.dll").PathCchSkipRoot
    function.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))
    function.restype = ctypes.c_int32
    temporary = ctypes.create_string_buffer(bytes(buffer), len(buffer))
    end = ctypes.c_void_p()
    status = function(temporary, ctypes.byref(end))
    if status >= 0:
        assert end.value is not None
        slot[0] = (buffer, end.value - ctypes.addressof(temporary))
    return status


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("encoded", (False, True))
def test_private_splitroot_preserves_caller_and_api_decision(path, encoded):
    value = path.encode("utf-8") if encoded else path
    # Public splitroot supplies a portable MODEL decision, not an
    # assertion of equality with the private Windows API.
    drive, root, tail = ntpath.splitroot(path)
    prefix = drive + root
    split, raw = _load(_decision(path, prefix, 0 if prefix else -1))
    expected = (prefix, tail) if prefix else ("", value)
    result = split(value)
    assert result == expected
    assert tuple(map(type, result)) == tuple(map(type, expected))
    assert raw.buffer is None and raw.calls == raw.frees == 1
    if sys.platform == "win32":
        import nt
        actual, raw = _load(_real_api)
        result = actual(value)
        reference = nt._path_splitroot(value)
        assert result == reference
        assert tuple(map(type, result)) == tuple(map(type, reference))
        assert raw.buffer is None and raw.calls == raw.frees == 1


@pytest.mark.parametrize("value", ("module.py", b"module.py"))
def test_success_at_start_differs_from_absent_root(value):
    split, raw = _load(_decision("module.py", "", 0))
    assert split(value) == (value, "")
    assert raw.buffer is None and raw.calls == raw.frees == 1


def test_filesystem_protocol_is_called_once():
    calls = []
    class PathValue:
        def __fspath__(self):
            calls.append("fspath")
            return "C:/work/module.py"
        def __str__(self):
            raise AssertionError("must use filesystem protocol")
    split, raw = _load(_decision("C:/work/module.py", "C:/", 0))
    assert split(PathValue()) == ("C:/", "work/module.py")
    assert calls == ["fspath"]
    assert raw.buffer is None and raw.calls == raw.frees == 1
    if sys.platform == "win32":
        import nt
        actual, raw = _load(_real_api)
        assert actual(PathValue()) == nt._path_splitroot(PathValue())


def test_protocol_exception_is_not_replaced():
    failure = LookupError("path protocol failed")
    class PathValue:
        def __fspath__(self):
            raise failure
    split, raw = _load(lambda buffer, slot: pytest.fail("invalid path called Windows"))
    with pytest.raises(LookupError) as caught:
        split(PathValue())
    assert caught.value is failure
    assert raw.buffer is None and not raw.calls and not raw.frees


@pytest.mark.parametrize("value", [None, 1, object(), ["path"]])
def test_incompatible_type_rejects_before_windows(value):
    split, raw = _load(lambda buffer, slot: pytest.fail("invalid path called Windows"))
    with pytest.raises(TypeError):
        split(value)
    assert raw.buffer is None and not raw.calls and not raw.frees


def test_invalid_protocol_return_rejected():
    class PathValue:
        def __fspath__(self):
            return 123
    split, raw = _load(lambda buffer, slot: pytest.fail("invalid path called Windows"))
    with pytest.raises(TypeError):
        split(PathValue())
    assert raw.buffer is None and not raw.calls and not raw.frees


def test_allocation_failure_does_not_call_api():
    split, raw = _load(lambda buffer, slot: pytest.fail("allocation failed"), True)
    with pytest.raises(MemoryError):
        split("C:/work/module.py")
    assert raw.buffer is None and not raw.calls and not raw.frees


def test_api_exception_releases_independent_buffer():
    def fail(buffer, slot):
        raise RuntimeError("native call failed")
    split, raw = _load(fail)
    with pytest.raises(RuntimeError, match="native call failed"):
        split("C:/work/module.py")
    assert raw.buffer is None and raw.calls == raw.frees == 1


def _portable_decision(buffer, slot):
    text = bytes(buffer[:-2]).decode("utf-16-le", "surrogatepass")
    drive, root, _ = ntpath.splitroot(text)
    if not drive and not root:
        return -1
    slot[0] = (buffer, len(_wide(drive + root)))
    return 0


@pytest.fixture(scope="module")
def windows_importlib_paths():
    split, _ = _load(_real_api if sys.platform == "win32" else _portable_decision)
    source = ast.parse((ROOT / "pcc/stdlib/importlib/_bootstrap_external.py").read_text())
    names = {"_path_join", "_path_isabs", "_path_abspath"}
    functions = []
    for node in source.body:
        if isinstance(node, ast.If) and isinstance(node.test, ast.Name) and node.test.id == "_MS_WINDOWS":
            functions.extend(fn for fn in node.body if isinstance(fn, ast.FunctionDef) and fn.name in names)
        elif isinstance(node, ast.FunctionDef) and node.name in names:
            functions.append(node)
    assert {fn.name for fn in functions} == names
    namespace = {
        "_os": SimpleNamespace(_path_splitroot=split, getcwd=lambda: "C:\\work"),
        "path_sep": "\\", "path_separators": "\\/", "path_sep_tuple": ("\\", "/"),
    }
    exec(compile(ast.Module(functions, type_ignores=[]), "<windows-importlib>", "exec"),
         namespace)
    return namespace


@pytest.mark.parametrize("path,expected", (
    ("", False), ("module.py", False), ("C:module.py", False),
    ("\\work", False), ("C:\\", True), ("C:/work/module.py", True),
    ("//server/share/module.py", True), ("//?/C:/work/module.py", True),
))
def test_real_importlib_isabs_uses_private_provider(windows_importlib_paths, path, expected):
    if sys.platform == "win32":
        from importlib import _bootstrap_external
        expected = _bootstrap_external._path_isabs(path)
    assert windows_importlib_paths["_path_isabs"](path) is expected


@pytest.mark.parametrize("parts,expected", (
    (("C:\\work", "pkg", "module.py"), "C:\\work\\pkg\\module.py"),
    (("C:\\work", "D:\\other", "module.py"), "D:\\other\\module.py"),
    (("C:\\work", "\\pkg", "module.py"), "C:\\pkg\\module.py"),
    (("C:\\work", "D:module.py"), "D:module.py"),
    (("\\\\server\\share", "module.py"), "\\\\server\\share\\module.py"),
    (("C:\\", ""), "C:\\"),
))
def test_real_importlib_join_uses_private_provider(windows_importlib_paths, parts, expected):
    if sys.platform == "win32":
        from importlib import _bootstrap_external
        expected = _bootstrap_external._path_join(*parts)
    assert windows_importlib_paths["_path_join"](*parts) == expected


def test_real_importlib_abspath_uses_private_provider(windows_importlib_paths):
    assert windows_importlib_paths["_path_abspath"]("pkg\\module.py") == "C:\\work\\pkg\\module.py"
    assert windows_importlib_paths["_path_abspath"]("D:\\pkg\\module.py") == "D:\\pkg\\module.py"
