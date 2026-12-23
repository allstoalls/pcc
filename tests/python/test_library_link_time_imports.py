"""A one-module library's imports resolve in the image that links it.

``pcc --python-library`` compiles one module and no other. Its imports of
modules it does not provide were planned as CPython modules, so under strict
no-libpython compilation the module initializer raised ModuleNotFoundError at
the import and every function that used the module became a fail-closed stub
(``Engine.__init__``, ``Engine.decode`` and ``_argmax`` in the original model
engine, #22). They now go through the linking image's
registry, ``py_compiled_module_import_by_name``, which raises
ModuleNotFoundError only for a module that image lacks, as CPython does.
"""

from __future__ import annotations

import re
import textwrap

from pcc.frontends.python.pipeline import compile_python

STUB_MESSAGE = "no-libpython function unavailable"


def _library_ir(tmp_path, name, source, files=None):
    for relative, text in (files or {}).items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    program = tmp_path / (name + ".py")
    program.write_text(textwrap.dedent(source), encoding="utf-8")
    output = tmp_path / (name + ".ll")
    compile_python(
        str(program), str(output), emit_llvm_only=True, python_library=True,
    )
    return output.read_text(encoding="utf-8")


def _assert_native(ir_text, module):
    assert STUB_MESSAGE not in ir_text
    assert re.search(r"call [^\n]*@py_cpy_", ir_text) is None
    assert "No module named '" + module + "'" not in ir_text


def test_an_imported_module_is_the_linking_images(tmp_path):
    ir_text = _library_ir(tmp_path, "uses_helper", """
        import helper


        def first() -> int:
            return helper.value() + 1
    """, {"helper.py": "def value() -> int:\n    return 1\n"})
    assert "@.pcc.compiled.mod.helper" in ir_text
    _assert_native(ir_text, "helper")


def test_a_stdlib_module_is_the_linking_images(tmp_path):
    ir_text = _library_ir(tmp_path, "uses_struct", """
        import struct


        def first(data: bytes) -> float:
            return struct.unpack_from("<f", data, 0)[0]
    """)
    assert "@.pcc.compiled.mod.struct" in ir_text
    _assert_native(ir_text, "struct")


def test_from_imports_name_members_and_submodules(tmp_path):
    ir_text = _library_ir(tmp_path, "uses_members", """
        from helper import value
        from pkg import sub


        def total() -> int:
            return value() + sub.extra()
    """, {
        "helper.py": "def value() -> int:\n    return 1\n",
        "pkg/__init__.py": "",
        "pkg/sub.py": "def extra() -> int:\n    return 2\n",
    })
    # ``value`` is a member of helper; ``sub`` has its own source, which
    # CPython imports when the package does not already carry the name.
    assert "@.pcc.compiled.from.mod.helper" in ir_text
    assert "@.pcc.compiled.mod.pkg.sub" in ir_text
    _assert_native(ir_text, "helper")


def test_an_optional_import_is_not_assumed_missing(tmp_path):
    ir_text = _library_ir(tmp_path, "optional_helper", """
        try:
            import helper
        except ImportError:
            helper = None


        def available() -> bool:
            return helper is not None
    """)
    assert "@.pcc.compiled.mod.helper" in ir_text
    assert STUB_MESSAGE not in ir_text


def test_a_star_imported_name_reads_the_live_module_namespace(tmp_path):
    """Only the running import knows what ``*`` bound.

    Reading such a name used the raw lookup result, which carries no owner
    where an operand needs one and is NULL when the import did not bind it.
    """
    ir_text = _library_ir(tmp_path, "uses_star", """
        from helper import *


        def show(out, x):
            out.write(version)
            out.write(f"{x} {version}")
            return build(x, key=version)
    """, {"helper.py": "version = '1'\ndef build(x, key):\n    return x\n"})
    _assert_native(ir_text, "helper")
    reads = re.findall(r"@py_module_attr_get_site\(ptr @\.pcc\.module\.attr\.site\.uses_star\.(\w+)", ir_text)
    assert reads == ["version", "version", "build", "version"]
