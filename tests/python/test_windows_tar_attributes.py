"""The metadata that extracting a tar archive writes on Windows.

The model tests run definitions of the Windows runtime source over fake
system calls; they are no evidence of Windows itself. The last test extracts
an archive with a native program and the host's tarfile, and compares them.
"""

import ast
import os
from pathlib import Path
import re
import subprocess
import sys
from types import SimpleNamespace

import pytest

from tests.python.owned_regression_support import explicit_owned_runtime


ROOT = Path(__file__).resolve().parents[2]
WINDOWS = ROOT / "pcc/runtime/py/freestanding_windows.py"
TARGET = "x86_64-pc-windows-msvc"


def _definitions(path, names, bindings):
    tree = ast.parse(path.read_text())
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in functions} == set(names)
    namespace = {
        "i64": int, "c_ptr": object,
        "c_abi_export": lambda *args: lambda function: function,
        "c_abi_typed_export": lambda *args: lambda function: function,
        **bindings,
    }
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class _WindowsBoundaries:
    def __init__(self, access=0, write=0, wide=201, handle=301, set_ok=1, close_ok=1):
        self.cells = {101: access, 109: write}
        self.events = []
        self.wide, self.handle = wide, handle
        self.set_ok, self.close_ok = set_ok, close_ok
        self.last_error = 0
        self.errno = 987

    def utf16(self, path):
        self.events.append(("utf16", path))
        return self.wide

    def create(self, *args):
        self.events.append(("create", *args))
        self.last_error = 5
        return self.handle

    def free(self, pointer):
        self.events.append(("free", pointer))
        self.last_error = 112  # Cleanup deliberately clobbers GetLastError.

    def set_time(self, handle, creation, access, write):
        self.events.append(("set", handle, creation, access, write))
        self.last_error = 5
        return self.set_ok

    def close(self, handle):
        self.events.append(("close", handle))
        self.last_error = 6
        return self.close_ok

    def error(self):
        self.events.append(("error", self.last_error))
        return self.last_error

    def set_errno(self, value):
        self.events.append(("errno", value))
        self.errno = value

    def store(self, pointer, offset, value):
        self.cells[pointer + offset] = value & 0xffffffff

    def module(self):
        return _definitions(WINDOWS, ("error", "error_code", "filetime_from_seconds", "utime_file"), dict(
            ptr_is_null=lambda pointer: pointer == 0, null=lambda: 0,
            ptr_to_int=lambda pointer: pointer, ptr_add=lambda pointer, offset: pointer + offset,
            load_i64=lambda pointer, offset: self.cells[pointer + offset],
            stack_alloc=lambda size: 401, store_i32=self.store,
            utf16=self.utf16, free=self.free, CreateFileW=self.create,
            SetFileTime=self.set_time, CloseHandle=self.close,
            GetLastError=self.error, pcc_errno_set=self.set_errno,
        ))

    def ticks(self, offset):
        return self.cells[401 + offset] | (self.cells[405 + offset] << 32)


@pytest.mark.parametrize("seconds,expected", (
    (-11644473601, -75), (-11644473600, -75), (-11644473599, 10000000),
    (-1, 116444735990000000), (0, 116444736000000000),
    (1, 116444736010000000), (910692730085, 9223372036850000000),
    (910692730086, -75), (-(1 << 63), -75), ((1 << 63) - 1, -75),
))
def test_windows_tar_time_model_exact_seconds_boundaries(seconds, expected):
    model = _WindowsBoundaries()
    assert model.module()["filetime_from_seconds"](seconds) == expected
    assert model.events == []


def test_windows_tar_time_model_ownership_flags_and_distinct_times():
    model = _WindowsBoundaries(access=-1, write=123456789)
    assert model.module()["utime_file"]("na\u00efve/\U0001f600.txt", 101) == 0
    assert model.events == [
        ("utf16", "na\u00efve/\U0001f600.txt"),
        ("create", 201, 256, 7, 0, 3, 33554432, 0),
        ("free", 201), ("set", 301, 0, 401, 409), ("close", 301),
    ]
    assert model.ticks(0) == 116444735990000000
    assert model.ticks(8) == 117679303890000000
    assert model.errno == 987


@pytest.mark.parametrize("field,seconds", (("access", -11644473600), ("write", -11644473601),
                                            ("access", 910692730086), ("write", (1 << 63) - 1)))
def test_windows_tar_time_model_range_failure_has_no_handle_or_allocation(field, seconds):
    model = _WindowsBoundaries(**{field: seconds})
    assert model.module()["utime_file"]("file", 101) == -1
    assert model.events == [("errno", 75)]


@pytest.mark.parametrize("path,times", ((0, 101), ("file", 0)))
def test_windows_tar_time_model_null_inputs_fail_closed(path, times):
    model = _WindowsBoundaries()
    assert model.module()["utime_file"](path, times) == -1
    assert model.events == [("errno", 22)]


@pytest.mark.parametrize("wide,handle,set_ok,close_ok,status,errno,closes", (
    (0, 301, 1, 1, -1, 22, 0),
    (201, -1, 1, 1, -1, 13, 0),
    (201, 301, 0, 1, -1, 13, 1),
    (201, 301, 0, 0, -1, 13, 1),
    (201, 301, 1, 0, 1, 9, 1),
))
def test_windows_tar_time_model_primary_error_and_cleanup_priority(
    wide, handle, set_ok, close_ok, status, errno, closes,
):
    model = _WindowsBoundaries(wide=wide, handle=handle, set_ok=set_ok, close_ok=close_ok)
    assert model.module()["utime_file"]("file", 101) == status
    assert model.errno == errno
    assert sum(event[0] == "close" for event in model.events) == closes
    assert [event for event in model.events if event[0] == "free"] == (
        [("free", 201)] if wide else []
    )
    if set_ok == 0:
        assert model.events.index(("error", 5)) < model.events.index(("close", 301))
    if handle == -1:
        assert model.events.index(("error", 5)) < model.events.index(("free", 201))


@pytest.mark.parametrize("fail", ("none", "size", "allocation", "conversion"))
def test_windows_tar_time_model_utf16_conversion_owns_one_buffer(fail):
    events = []
    path = "na\u00efve/\U0001f600.txt"
    expected = (path + "\0").encode("utf-16-le")

    def convert(codepage, flags, text, length, output, capacity):
        events.append(("convert", codepage, flags, text, length, output, capacity))
        assert (codepage, flags, text, length) == (65001, 8, path, -1)
        if (fail == "size" and output == 0) or (fail == "conversion" and output != 0):
            return 0
        if output:
            assert capacity == len(expected) // 2
        return len(expected) // 2

    def allocate(size):
        events.append(("malloc", size))
        return 0 if fail == "allocation" else 201

    namespace = _definitions(WINDOWS, ("utf16",), dict(
        ptr_is_null=lambda pointer: pointer == 0, null=lambda: 0,
        MultiByteToWideChar=convert, malloc=allocate,
        free=lambda pointer: events.append(("free", pointer)),
    ))
    assert namespace["utf16"](path) == (201 if fail == "none" else 0)
    assert sum(event[0] == "malloc" for event in events) == (0 if fail == "size" else 1)
    assert [event for event in events if event[0] == "free"] == (
        [("free", 201)] if fail == "conversion" else []
    )
    if fail != "size":
        assert ("malloc", len(expected)) in events


def _check_windows_tar_time_handle_binding():
    """Source/dispatcher-fragment model, not compiler or native execution.

    The current extern c_ptr fast path can prefer a module function over a
    same-named local. Keep the shim outside that unresolved generic defect,
    and retain an explicit old-name counterexample rather than modeling the
    Python interpreter's different binding behavior as native evidence.
    """
    tree = ast.parse(WINDOWS.read_text())
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    target = functions["utime_file"]
    original_function = functions["handle"]
    assert any(isinstance(decorator, ast.Call)
               and isinstance(decorator.func, ast.Name)
               and decorator.func.id == "c_abi_export"
               and ast.literal_eval(decorator.args[0]) == "pcc_win_fd_handle"
               for decorator in original_function.decorator_list)
    module_bindings = set(functions)
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            module_bindings.update(item.asname or item.name.split(".")[0] for item in node.names)
        elif isinstance(node, ast.Assign):
            module_bindings.update(item.id for item in node.targets if isinstance(item, ast.Name))
    assert "metadata_handle" not in module_bindings
    # This raw shim has no hidden class/closure or star-import registration.
    # Its explicit scaffold imports cannot introduce an unlisted short name.
    assert sum(isinstance(node, ast.FunctionDef) for node in ast.walk(tree)) == len(functions)
    assert not any(isinstance(node, (ast.ClassDef, ast.Lambda, ast.Import)) for node in ast.walk(tree))
    imports = [node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert [node.module for node in imports] == ["pcc", "pcc.extern", "pcc.unsafe"]
    assert all(node in tree.body for node in imports)
    assert not any(item.name == "*" for node in imports for item in node.names)
    handle_names = [node for node in ast.walk(target)
                    if isinstance(node, ast.Name) and node.id in ("handle", "metadata_handle")]
    assert len(handle_names) == 4 and all(node.id == "metadata_handle" for node in handle_names)
    assert sum(isinstance(node.ctx, ast.Store) for node in handle_names) == 1
    calls = {name: [node for node in ast.walk(target) if isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name) and node.func.id == name]
             for name in ("CreateFileW", "ptr_to_int", "SetFileTime", "CloseHandle")}
    assert all(len(items) == 1 for items in calls.values())
    created = next(node for node in target.body if isinstance(node, ast.Assign)
                   and node.value is calls["CreateFileW"][0])
    assert len(created.targets) == 1 and created.targets[0].id == "metadata_handle"
    for name in ("ptr_to_int", "SetFileTime", "CloseHandle"):
        assert isinstance(calls[name][0].args[0], ast.Name)
        assert calls[name][0].args[0].id == "metadata_handle"
    assert (calls["CreateFileW"][0].lineno < calls["ptr_to_int"][0].lineno
            < calls["SetFileTime"][0].lineno < calls["CloseHandle"][0].lineno)

    declarations = ast.parse((ROOT / "pcc/frontends/python/codegen/user_function_decl_lowering.py").read_text())
    registration = ast.parse("self.functions[fd.name] = fn").body[0]
    assert any(ast.dump(node) == ast.dump(registration) for node in ast.walk(declarations)
               if isinstance(node, ast.Assign))
    lowering = ast.parse((ROOT / "pcc/frontends/python/codegen/extern_lowering.py").read_text())
    method = next(node for node in ast.walk(lowering)
                  if isinstance(node, ast.FunctionDef) and node.name == "_emit_extern_call_impl")
    # Execute the unchanged parameter loop only, over fake IR values/boundaries.
    # No module imports, function declaration, compiler call or emitted IR runs.
    loop = next(node for node in method.body if isinstance(node, ast.For)
                and ast.dump(node.iter) == ast.dump(ast.parse("enumerate(args)", mode="eval").body))
    fragment = ast.Module(body=[loop], type_ignores=[])
    code = compile(ast.fix_missing_locations(fragment), "<extern-argument-binding-model>", "exec")

    class BindingName:
        def __init__(self, ident):
            self.ident = ident
            self.ty = None

    class BindingExpression:
        def __init__(self, value):
            self.value = value
            self.ty = None

    class Boundary:
        def __init__(self, locals_):
            self.functions = {name: object() for name in functions}
            self.locals = locals_
            self.events = []
            self.builder = SimpleNamespace(bitcast=self.bitcast)
            self._EXTERN_CTYPE_IR = {"c_ptr": "fake-pointer-type"}
            self._try_err_block = None

        def bitcast(self, value, want, name=None):
            self.events.append(("function-pointer", value))
            assert want == "fake-pointer-type"
            return value

        def _fresh(self, name):
            return name

        def _emit_expr_with_cpy_operand_cleanup(self, expr, unused, **keywords):
            assert unused == () and keywords == {"as_object": False, "rooted_pcc_lifetimes": ()}
            self.events.append(("evaluate", expr))
            return self.locals[expr.ident] if isinstance(expr, BindingName) else expr.value

        def _raw_addresses_are_ints(self):
            return False

        def _current_try_err_block(self):
            return None

        def _coerce_to_extern(self, value, source_type, want, ctype):
            assert source_type is None and want == "fake-pointer-type" and ctype == "c_ptr"
            return value

    scenarios = 0
    for api in ("SetFileTime", "CloseHandle"):
        declaration = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                           and any(isinstance(item, ast.Name) and item.id == api for item in node.targets))
        argtypes = tuple(item.id for item in declaration.args[1].elts)
        assert argtypes == ("c_ptr",) * len(calls[api][0].args)
        for local_name in ("metadata_handle", "handle"):
            created_handle = object()
            owner = Boundary({local_name: created_handle})
            first = BindingName(local_name)
            rest = tuple(BindingExpression(object()) for _ in argtypes[1:])
            namespace = {"self": owner, "args": (first,) + rest, "argtype_names": argtypes,
                         "ir_args": [], "object_roots": [], "object_arg_indices": [],
                         "Name": BindingName, "_CSTR": "fake-pointer-type", "ir": SimpleNamespace(Value=object)}
            exec(code, namespace)
            if local_name == "metadata_handle":
                assert namespace["ir_args"][0] is created_handle
                assert owner.events[0] == ("evaluate", first)
                assert not any(event[0] == "function-pointer" for event in owner.events)
            else:
                assert namespace["ir_args"][0] is owner.functions["handle"]
                assert namespace["ir_args"][0] is not created_handle
                assert owner.events[0] == ("function-pointer", owner.functions["handle"])
                assert ("evaluate", first) not in owner.events
            assert namespace["ir_args"][1:] == [item.value for item in rest]
            assert namespace["object_roots"] == [] and namespace["object_arg_indices"] == []
            scenarios += 1
    # A true unshadowed callback still takes this existing raw function lane.
    owner = Boundary({})
    namespace = {"self": owner, "args": (BindingName("handle"),), "argtype_names": ("c_ptr",),
                 "ir_args": [], "object_roots": [], "object_arg_indices": [],
                 "Name": BindingName, "_CSTR": "fake-pointer-type", "ir": SimpleNamespace(Value=object)}
    exec(code, namespace)
    assert namespace["ir_args"] == [owner.functions["handle"]]
    assert owner.events == [("function-pointer", owner.functions["handle"])]
    scenarios += 1
    assert scenarios == 5


def test_tar_attrs_model_source_dispatch_is_finite_and_owned():
    _check_windows_tar_time_handle_binding()

    def assignment(path, name):
        tree = ast.parse((ROOT / path).read_text())
        return next(node.value for node in tree.body if isinstance(node, ast.Assign)
                    and any(isinstance(target, ast.Name) and target.id == name
                            for target in node.targets))

    signatures = ast.literal_eval(assignment(
        "pcc/frontends/python/codegen/windows_platform.py", "_SIGNATURES",
    ))
    assert signatures["chmod_file"] == ("i", "pi")
    assert signatures["utime_file"] == ("i", "pp")
    machine_abis = ast.literal_eval(assignment(
        "pcc/frontends/python/codegen/platform_machine_abis.py", "PLATFORM_MACHINE_ABIS",
    ))
    assert machine_abis["SetFileTime"] == ("(c_ptr,c_ptr,c_ptr,c_ptr)", "c_int")
    windows_tree = ast.parse(WINDOWS.read_text())
    exports = {decorator.args[0].value for node in windows_tree.body
               if isinstance(node, ast.FunctionDef) for decorator in node.decorator_list
               if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Name)
               and decorator.func.id in ("c_abi_export", "c_abi_typed_export")}
    assert "pcc_win_utime_file" in exports
    assert not {"utime", "chmod"} & exports


@pytest.mark.parametrize("target", (
    "x86_64-pc-windows-msvc", "x86_64-unknown-linux-gnu",
    "aarch64-unknown-linux-gnu", "arm64-apple-darwin",
))
def test_tar_attrs_owned_platform_route_ir(tmp_path, target):
    """Cross-target compiler evidence, with no native or foreign execution."""
    from pcc.frontends.python import pipeline

    source = tmp_path / "tar_attribute_route.py"
    source.write_text('''
from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import chmod_file, utime_file
__pcc_freestanding__ = True
@c_abi_export("tar_attribute_route")
def apply(path: c_ptr, times: c_ptr) -> i64:
    if chmod_file(path, 420) != 0:
        return -1
    return utime_file(path, times)
''')
    output = tmp_path / "route.ll"
    pipeline.compile_python(str(source), str(output), emit_llvm_only=True,
                            python_library=True, target_triple=target)
    text = output.read_text()
    if "windows" in target:
        assert "@pcc_win_chmod_file(" in text and "@pcc_win_utime_file(" in text
        assert "@chmod(" not in text and "@utime(" not in text
    else:
        assert "@utime(" in text
        assert re.search(r"\bcall i32\b[^\n]*@utime\(", text)
        assert re.search(r"\bsext i32\b[^\n]*to i64", text)
        assert "@pcc_win_chmod_file(" not in text and "@pcc_win_utime_file(" not in text
        assert ("@chmod(" in text) == ("darwin" in target)


def test_windows_tar_attrs_owned_coff_abi_and_static_mode_route(tmp_path):
    """Compiler/object evidence only; does not execute Windows or a native binary."""
    from pcc.backend.coff_x86_64 import CoffError, parse_object
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.pe_x86_64 import system_dll
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.owned_runtime_build import _compile_runtime_module, runtime_ir_passes
    from pcc.ir.optimization.driver import optimize_ir

    runtime = ROOT / "pcc/runtime"
    output = tmp_path / "windows.ll"
    _compile_runtime_module("freestanding_windows", str(WINDOWS), str(output), TARGET)
    text = optimize_ir(output.read_text(), runtime_ir_passes(str(runtime)))
    assert "define external i64 @pcc_win_utime_file(ptr " in text
    obj = parse_object(emit_owned_object(text, TARGET))
    definitions = {symbol.name for symbol in obj.symbols if symbol.external and symbol.section}
    undefined = {symbol.name for symbol in obj.symbols if symbol.external and not symbol.section}
    assert {"pcc_win_utime_file", "pcc_win_filetime_from_seconds", "pcc_win_chmod_file"} <= definitions
    assert "SetFileTime" in undefined
    assert "utime" not in undefined and "chmod" not in undefined
    assert system_dll("SetFileTime") == "KERNEL32.dll"
    for symbol in ("chmod", "utime", "_utime", "_utime64"):
        with pytest.raises(CoffError, match="has no named system DLL ABI"):
            system_dll(symbol)


@pytest.mark.integration
@pytest.mark.parametrize("import_style", ("module", "static"))
def test_extracted_metadata_matches_the_host_tarfile(
    tmp_path, explicit_owned_runtime, import_style,
):
    import io
    import stat
    import tarfile
    from pcc.frontends.python.pipeline import compile_python
    from scripts.verify_nolibpython import linked_libraries
    from tests.python.process_timeout import run_process_group_timeout

    source_tar = tmp_path / "metadata.tar"
    entries = (
        ("na\u00efve-\U0001f600.txt", 0o640, -1),
        ("readonly.txt", 0o444, 0),
        ("directory", 0o755, 123456789),
    )
    with tarfile.open(source_tar, "w", format=tarfile.PAX_FORMAT) as archive:
        for name, mode, seconds in entries:
            member = tarfile.TarInfo(name)
            member.mode, member.mtime = mode, seconds
            member.type = tarfile.DIRTYPE if name == "directory" else tarfile.REGTYPE
            payload = b"metadata fixture"
            member.size = 0 if member.isdir() else len(payload)
            archive.addfile(member, None if member.isdir() else io.BytesIO(payload))
    imports = "import tarfile\n" if import_style == "module" else "from tarfile import open as tar_open\n"
    opener = "tarfile.open" if import_style == "module" else "tar_open"
    source = tmp_path / "metadata.py"
    source.write_text(
        imports + "import sys\n\n"
        "for choice in ('data', 'fully_trusted'):\n"
        f"    with {opener}(sys.argv[1]) as archive:\n"
        "        archive.extractall(sys.argv[2] + choice, filter=choice)\n"
        "print('done')\n", encoding="utf-8")
    executable = tmp_path / "metadata.exe"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(explicit_owned_runtime))
    if sys.platform == "win32":
        libraries = [name.lower() for name in linked_libraries(executable.read_bytes())]
        assert not any(bad in library for library in libraries
                       for bad in ("msvcrt", "ucrt", "python", "llvm")), libraries
    expected, native = tmp_path / "host-", tmp_path / "native-"
    subprocess.run([sys.executable, str(source), str(source_tar), str(expected)], check=True, timeout=60)
    result = run_process_group_timeout([str(executable), str(source_tar), str(native)],
                                       env=dict(os.environ), timeout=60)
    assert (result.returncode, result.stdout, result.stderr) == (0, "done\n", "")
    for choice in ("data", "fully_trusted"):
        for name, _mode, _seconds in entries:
            wanted = Path(str(expected) + choice, name).stat()
            actual = Path(str(native) + choice, name).stat()
            assert actual.st_mtime_ns == wanted.st_mtime_ns, (choice, name)
            assert stat.filemode(actual.st_mode) == stat.filemode(wanted.st_mode), (choice, name)
