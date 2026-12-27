"""Windows executable search uses the owned process environment.

The host tests use the actual provider and explicitly modeled ABI results to
exercise initialization and error decisions. The source-bound table tests run
the exact environment owner methods with bounded byte storage. The IR test
checks owned Windows-target lowering, not execution of a Windows executable.
"""

import ast
import builtins
import os
from pathlib import Path
from types import ModuleType

import pytest


ROOT = Path(__file__).resolve().parents[2]
STDLIB = ROOT / "pcc/stdlib"
KEY = "NoDefaultCurrentDirectoryInExePath"


def _load_during_os_init():
    # os imports ntpath before publishing environ; ntpath probes _winapi.
    partial_os = ModuleType("os")
    imports = []

    def observed_import(name, globals=None, locals=None, fromlist=(), level=0):
        imports.append(name)
        if name == "os":
            return partial_os
        assert name == "pcc.extern"
        return builtins.__import__(name, globals, locals, fromlist, level)

    source = STDLIB / "_winapi.py"
    namespace = {
        "__name__": "_winapi",
        "__builtins__": dict(vars(builtins), __import__=observed_import),
    }
    exec(compile(source.read_text(encoding="utf-8"), str(source), "exec"),
         namespace)
    return partial_os, imports, namespace


def _check_abi_and_install_model(namespace, contains, pending=lambda: False):
    # Match the actual production declarations before injecting test results.
    from pcc.extern import c_int, c_int64, c_obj
    declaration = namespace["_environ_contains"]
    assert (declaration.symbol, declaration.argtypes, declaration.restype) == (
        "py_os_environ_contains", (c_obj,), c_int)
    declaration = namespace["_error_pending"]
    assert (declaration.symbol, declaration.argtypes, declaration.restype) == (
        "py_err_occurred", (), c_int64)
    namespace["_environ_contains"] = contains
    namespace["_error_pending"] = pending
    return namespace["NeedCurrentDirectoryForExePath"]


def test_owned_winapi_initializes_during_os_ntpath_cycle():
    partial_os, imports, namespace = _load_during_os_init()
    assert not hasattr(partial_os, "environ")
    assert imports == ["pcc.extern"]

    def unexpected(*args):
        pytest.fail("unconditional path decision consulted the environment ABI")

    need_curdir = _check_abi_and_install_model(namespace, unexpected, unexpected)
    assert need_curdir(r".\program.exe") is True
    with pytest.raises(TypeError, match="argument must be str"):
        need_curdir(b"program.exe")
    assert imports == ["pcc.extern"]


def test_owned_winapi_uses_process_owner_not_rebound_python_mapping(monkeypatch):
    _, imports, namespace = _load_during_os_init()
    canonical = os.environ
    monkeypatch.delenv(KEY, raising=False)
    consulted = []

    def contains(key):
        consulted.append(key)
        assert key == KEY
        return int(key in canonical)

    need_curdir = _check_abi_and_install_model(namespace, contains)
    assert need_curdir("program.exe") is True
    with monkeypatch.context() as scope:
        scope.setattr(os, "environ", {KEY: "forged"})
        assert need_curdir("program.exe") is True

    # Existence, not truthiness or the particular value, determines the rule.
    for value in ("", "0", "1"):
        monkeypatch.setenv(KEY, value)
        with monkeypatch.context() as scope:
            scope.setattr(os, "environ", {})
            assert need_curdir("program.exe") is False
            assert need_curdir(r"folder\program.exe") is True
    monkeypatch.delenv(KEY)
    assert need_curdir("program.exe") is True
    assert consulted == [KEY] * 6
    assert imports == ["pcc.extern"]


def test_owned_winapi_propagates_environment_error_without_admitting_cwd():
    _, _, namespace = _load_during_os_init()
    need_curdir = _check_abi_and_install_model(namespace, lambda _: -1, lambda: True)
    failure = OSError("environment lookup failed")
    try:
        raise failure
    except OSError:
        with pytest.raises(OSError) as caught:
            need_curdir("program.exe")
        assert caught.value is failure
    namespace["_error_pending"] = lambda: False
    for invalid in (-1, 2):
        namespace["_environ_contains"] = lambda _, result=invalid: result
        with pytest.raises(RuntimeError, match="presence check failed"):
            need_curdir("program.exe")


def test_owned_winapi_breaks_the_actual_eager_provider_cycle():
    from pcc.frontends.python import pipeline_dependency_closure as closure
    from pcc.frontends.python import pipeline_import_scan as scan

    names = ["shutil", "os", "ntpath", "_winapi"]
    paths = [str(STDLIB / (name + ".py")) for name in names]
    by_name = dict(zip(names, paths))
    deps = {}
    for name in names:
        closure._order_module_init_deps_for(name, by_name, set(names), deps)

    assert "os" in deps["shutil"] and "_winapi" in deps["shutil"]
    assert "ntpath" in deps["os"]
    assert "_winapi" in deps["ntpath"]
    assert "os" not in deps["_winapi"]

    source = Path(by_name["_winapi"]).read_text(encoding="utf-8")
    assert not scan._iter_source_import_specs(source, top_level_only=False)
    assert [module for module, _ in scan._iter_source_import_from_specs(
        source, top_level_only=False)] == ["pcc.extern"]
    order = closure._order_module_inits(paths, names, "shutil")
    assert order.index("_winapi") < order.index("ntpath") < order.index("os")


def test_windows_environment_owner_finds_case_insensitive_empty_entries():
    # Run the exact existing table matcher and lookup, not a second policy
    # implementation. Python bytes serve as bounded storage in this model.
    source = ROOT / "pcc/runtime/py/freestanding_platform_env.py"
    tree = ast.parse(source.read_text(encoding="utf-8"))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                 and node.name in ("_env_entry_matches", "_env_lookup_locked",
                                   "pcc_platform_getenv", "pcc_platform_getenv_copy")]
    assert [node.name for node in functions] == [
        "_env_entry_matches", "_env_lookup_locked", "pcc_platform_getenv",
        "pcc_platform_getenv_copy"]
    for node in functions:
        node.decorator_list = []
    entries = []
    events = []
    namespace = {
        "i64": int,
        "ptr_is_null": lambda p: p is None,
        "null": lambda: None,
        "load_i8": lambda p, offset: p[offset],
        "target_sys_platform": lambda: b"win32\0",
        "_env_valid_name_len": lambda name: len(name) - 1,
        "_env_lock_acquire": lambda: events.append("acquire"),
        "_env_lock_release": lambda: events.append("release"),
        "_env_ensure": lambda: 0,
        "atomic_load_i64": lambda *_: len(entries),
        "global_addr": lambda name: name,
        "global_load_ptr": lambda name: entries,
        "load_ptr": lambda table, offset: table[offset // 8],
        "store_ptr": lambda out, offset, value: out.__setitem__(offset, value),
        "ptr_add": lambda p, offset: p[offset:],
    }
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), "exec"),
         namespace)
    getenv = namespace["pcc_platform_getenv"]
    name = KEY.encode("ascii") + b"\0"
    entries[:] = [KEY[:-1].encode("ascii") + b"=x\0",
                  KEY.encode("ascii") + b"Extra=x\0"]
    assert getenv(name) is None
    entries.append(KEY.lower().encode("ascii") + b"=\0")
    assert getenv(name) == b"\0"  # Present with an empty value.
    entries[-1] = KEY.upper().encode("ascii") + b"=0\0"
    assert getenv(name) == b"0\0"
    assert events == ["acquire", "release"] * 3

    def copy(value):
        assert events[-1] == "acquire"
        return bytearray(value)

    get_copy = namespace["pcc_platform_getenv_copy"]
    namespace["_env_copy_entry"] = copy
    output = [None]
    assert get_copy(name, output) == 0
    entries.clear()
    assert output[0] == b"0\0"
    assert get_copy(name, output) == 0 and output[0] is None
    entries.append(KEY.lower().encode("ascii") + b"=\0")
    assert get_copy(name, output) == 0 and output[0] == b"\0"
    namespace["_env_copy_entry"] = lambda value: None
    assert get_copy(name, output) == -1 and output[0] is None
    assert events == ["acquire", "release"] * 7


def test_winapi_windows_ir_uses_owned_process_abi_only_when_called(tmp_path):
    import re
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.pipeline_context import build_closed_world_context
    from pcc.frontends.python.provider_platform import (
        select_provider_platform, restore_provider_platform,
    )
    from pcc.frontends.python.type_infer import infer_module
    from tests.owned_ir_validation import verify_ir_text
    from tests.python.test_owned_path_basename import function_body

    target = "x86_64-pc-windows-msvc"
    names = ["_winapi", "os", "ntpath", "sys"]
    paths = [str(STDLIB / (name + ".py")) for name in names]
    previous = select_provider_platform(target)
    try:
        modules, exports, derived = build_closed_world_context(paths, names)
        external = {key: value for key, value in exports.items() if key != "_winapi"}
        assert "os" in external
        module = infer_module(modules[0], external_exports=external,
                              derived_class_map=derived)
        generator = L1CodeGen(module, emit_cpy_main_exitcode=False,
                              ir_scaffold_mode="on")
        generator._module_source_path = paths[0]
        generator._target_triple = target
        generator._prefer_native_callable_values = True
        generator._skip_program_main = True
        generator._sibling_module_inits = names
        generator._native_module_exports = external
        text = str(generator.generate())
        (tmp_path / "winapi-windows.ll").write_text(text, encoding="utf-8")
        verified = verify_ir_text(text)
        assert verified.triple == target
    finally:
        restore_provider_platform(previous)

    names = [function.name for function in verified.functions]
    call_symbols = [name for name in names if name.endswith("_NeedCurrentDirectoryForExePath")]
    assert len(call_symbols) == 1
    body = function_body(text, call_symbols[0])
    top = function_body(text, "_pcc_py_module_top__winapi")
    assert not re.search(r"call[^\n]*@py_cpy_", body + top)
    assert "strict.nolib.stub" not in body + top
    # No eager lookup or dynamic module import of os from the initializer.
    assert "@py_os_environ_contains(" not in top
    assert "@py_compiled_module_import_by_name(" not in top
    assert "@.pyattr.environ" not in top + body
    calls = list(re.finditer(
        r"call i32[^\n]*@py_os_environ_contains\(ptr (@[\w.]+)\)", body))
    assert len(calls) == 1, body
    # Bind the exact argument to its literal, including the emitted NUL.
    # Strings in owned IR are hex escaped, not printable source text.
    literal = re.search(
        "^" + re.escape(calls[0].group(1)) + r' = [^\n]*c"((?:\\[0-9A-Fa-f]{2})+)"',
        text, re.M)
    assert literal is not None
    assert bytes.fromhex(literal.group(1).replace("\\", "")) == KEY.encode() + b"\0"
    assert "@py_err_occurred(" in body[calls[0].end():], body
