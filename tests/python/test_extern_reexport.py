"""A compile-time pcc.extern declaration has no Python module storage."""

import subprocess

from pcc.frontends.python.pipeline import compile_python
from pcc.frontends.python.pipeline_context import build_closed_world_context


def test_extern_exports_follow_imports_and_preserve_the_abi(tmp_path):
    provider = tmp_path / "provider.py"
    provider.write_text(
        "from pcc.extern import extern as declare, c_int32 as word\n"
        "Int = word\n"
        "magnitude = declare('abs', argtypes=(Int,), restype=word)\n"
        "def extern(name):\n    return len(name)\n"
        "regular = extern('data')\n"
    )
    facade = tmp_path / "facade.py"
    facade.write_text("from provider import *\n")
    _, exports, _ = build_closed_world_context(
        [str(provider), str(facade)], ["provider", "facade"],
    )
    assert exports["facade"]["regular"]["kind"] == "module_global"
    assert exports["facade"]["Int"]["marker"] == "c_int32"
    info = exports["facade"]["magnitude"]
    assert info["kind"] == "extern"
    assert info["owning_module"] == "provider"
    assert info["declaration"] == ("abs", ["c_int32"], "c_int32", False)


def test_native_star_reexport_preserves_extern_calls_and_runtime_globals(tmp_path):
    package = tmp_path / "ffi"
    package.mkdir()
    (package / "declarations.py").write_text(
        "from pcc.extern import c_int32, extern\n"
        "magnitude = extern('abs', (c_int32,), c_int32)\n"
        "unused = extern('no_such_symbol_needed_at_import', (), c_int32)\n"
        "BASE = 4\n"
        "OFFSET = BASE + 1\n"
    )
    (package / "__init__.py").write_text("from .declarations import *\n")
    source = tmp_path / "main.py"
    source.write_text(
        "import ffi as lib\n"
        "from ffi import magnitude as positive, OFFSET\n"
        "def local(n):\n"
        "    from pcc.extern import extern, c_int32\n"
        "    local_abs = extern('abs', (c_int32,), c_int32)\n"
        "    return local_abs(n)\n"
        "def negate(n):\n    return -n\n"
        "def shadow(positive):\n    return positive(11)\n"
        "def main():\n    print(positive(-37), OFFSET, shadow(negate), lib.magnitude(-31), local(-9))\n"
        "main()\n"
    )
    exe = tmp_path / "main"
    compile_python(str(source), str(exe), backend="self", ir_scaffold_mode="on")
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "37 5 -11 31 9"
