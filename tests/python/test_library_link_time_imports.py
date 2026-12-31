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
import sys
import textwrap

import pytest

from pcc.frontends.python.pipeline import compile_python

STUB_MESSAGE = "no-libpython function unavailable"
WINDOWS = sys.platform == "win32"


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
    reads = re.findall(r"@py_module_attr_get_site_indexed\(ptr @\.pcc\.module\.attr\.site\.uses_star\.(\w+)", ir_text)
    assert reads == ["version", "version", "build", "version"]


_PARENT = """
from __future__ import annotations
import sys


def exit():
    raise SystemExit


def whole():
    import lib_rare
    return lib_rare.VALUE


def member():
    from lib_rare import VALUE as value
    return value


def guarded():
    try:
        import lib_rare as rare
    except ImportError:
        return None
    return rare.VALUE
"""


def test_an_import_that_links_nothing_compiles_alike_in_every_program(tmp_path, monkeypatch):
    """A kept object of the library fits programs with and without the module
    that a function of it imports."""
    from pcc.frontends.python import pipeline_closed_world, pipeline_context, pipeline_dependency_closure as closure
    from pcc.frontends.python.py_lift import parse_and_lift

    sources = {
        "prog": "import lib_parent\nprint(lib_parent.guarded())\n",
        "lib_parent": _PARENT,
        "lib_rare": "VALUE: int = 7\n",
        "builtins": "open = 1\n",
        "_imp": "x = 1\n",
        "__future__": "annotations = 1\n",
        "_pcc_site": "exit = 1\n",
    }
    paths = {}
    for name, text in sources.items():
        paths[name] = str(tmp_path / (name + ".py"))
        (tmp_path / (name + ".py")).write_text(text)
    monkeypatch.setattr(
        closure, "_native_stdlib_root_for_path", lambda path: None if path.endswith("prog.py") else str(tmp_path))
    monkeypatch.setattr(
        closure, "_unlinked_imports", lambda name: ("lib_rare",) if name == "lib_parent" else ())
    texts = []
    for number, names in enumerate((["prog", "lib_parent"], list(sources))):
        folder = tmp_path / str(number)
        folder.mkdir()
        files = [paths[name] for name in names]
        parsed = [parse_and_lift(sources[name], paths[name], name) for name in names]
        rows = pipeline_closed_world._closed_world_module_dependencies(parsed, names, files, names)
        assert dict(rows)["prog"] == ("lib_parent",)
        assert dict(rows)["lib_parent"] == ()
        pipeline_context.compile_contextual_per_module_fallback_counts(
            files, names, ["lib_parent"], ir_scaffold_mode="on", emit_ir_dir=str(folder))
        texts.append((folder / "lib_parent.ll").read_text())
    assert texts[0] == texts[1]
    assert len(re.findall(r"call [^\n]*@py_import_unlinked\(", texts[0])) == 3


def test_a_library_module_looks_for_no_extension_named_like_a_library_module():
    from pcc.frontends.python import module_inputs
    from pcc.frontends.python.library_imports import modules_without_extension
    from pcc.frontends.python.pipeline_libpython import module_imports_native_extension
    from pcc.frontends.python.py_lift import parse_and_lift

    module = parse_and_lift("import inspect\nfrom enum import Enum\n", "m.py", "m")
    asked = []
    for imports in ({}, None):
        module_inputs._program_questions.clear()
        names = module_inputs.ProgramNames("program", ("prog",))
        assert not module_imports_native_extension(module, native_modules=modules_without_extension(imports, names))
        asked.append([name for _kind, name, _found in module_inputs.program_questions()])
    module_inputs._program_questions.clear()
    assert asked == [[], ["inspect", "enum", "enum.Enum"]]


@pytest.mark.parametrize("source,module_name,is_package,expected", [
    ("from .loop import Loop\n", "pack", True, "pack.loop"),
    ("from . import loop\n", "pack", True, "pack.loop"),
    ("from .loop import Loop\n", "pack.user", False, "pack.loop"),
    ("from .loop import Loop\n", "pack.inner", True, "pack.inner.loop"),
    ("from ..loop import Loop\n", "pack.inner", True, "pack.loop"),
    ("from ..loop import Loop\n", "pack.inner.user", False, "pack.loop"),
    ("from ...loop import Loop\n", "pack.inner", True, None),
])
def test_relative_imports_find_the_extension_of_their_package(
        source, module_name, is_package, expected, tmp_path, monkeypatch):
    """The ``__init__.py`` of a package counts dots from the package itself."""
    from pcc.frontends.python import pipeline_libpython
    from pcc.frontends.python.py_lift import parse_and_lift

    monkeypatch.setattr(pipeline_libpython, "resolve_pcc_native_extension_path",
                        lambda name: "loop.so" if name == expected else None)
    module = parse_and_lift(source, "m.py", module_name)
    assert pipeline_libpython.module_imports_native_extension(
        module, native_modules=["pack"], is_package=is_package) is (expected is not None)


def _definitions(body):
    from pcc.frontends.python.py_parse import _Assign, _ClassDef, _FuncDef, _Name
    from pcc.frontends.python.star_import_names import _blocks

    found = set()
    for statement in body or ():
        if isinstance(statement, (_ClassDef, _FuncDef)):
            found.add(statement.name)
        elif isinstance(statement, _Assign) and isinstance(statement.target, _Name):
            found.add(statement.target.ident)
        for block in _blocks(statement):
            found |= _definitions(block)
    return found


def test_parts_of_a_library_module_define_different_names():
    """The lift leaves a star import that links nothing out when it looks for
    definitions that compete (star_import_names)."""
    from pcc.frontends.python import pipeline_dependency_closure as closure
    from pcc.frontends.python.library_imports import is_settled, library_imports
    from pcc.frontends.python.py_parse import parse
    from pcc.frontends.python.star_import_names import _star_sources

    def parsed(name):
        path = closure._locate_native_stdlib_module_source(name)
        with open(path, encoding="utf-8") as stream:
            return path, parse(stream.read(), filename=path).body

    def bound(name):
        if closure._locate_native_stdlib_module_source(name) is None:
            return set()  # a part for another platform
        path, body = parsed(name)
        found = {word for word in _definitions(body) if not word.startswith("_")}
        for part in _star_sources(body, name, path.endswith("__init__.py")):
            found |= bound(part)
        return found

    checked = []
    for name in sorted(closure._UNLINKED_PROVIDER_EDGES):
        if closure._locate_native_stdlib_module_source(name) is None:
            continue  # a module of another platform
        path, body = parsed(name)
        for part in _star_sources(body, name, path.endswith("__init__.py")):
            if is_settled(library_imports(name, path), part):
                checked.append((name, part))
                assert not _definitions(body) & bound(part), (name, part)
    assert ("os", "_os_programs") in checked
    assert WINDOWS or ("posix", "_posix_programs") in checked


def _linked(tmp_path, text):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "prog.py"
    entry.write_text(text)
    paths, names, recursive = pipeline._prepare_single_source_compile_closure(
        str(entry), "prog", emit_llvm_only=False, ir_scaffold_mode="on",
        recursive_stdlib=False, python_library=False,
    )
    return set(pipeline._prepare_multi_source_compile_closure(
        paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on", entry_module="prog",
    )[1])


@pytest.mark.parametrize("text,rare,linked", [
    ("import logging\nlogging.warning('a')\n", "pickle", False),
    ("import logging, copy\ncopy.copy(logging.getLogger())\n", "pickle", True),
    ("import asyncio\nasyncio.run(asyncio.sleep(0))\n", "concurrent.futures.thread", False),
    ("import asyncio\nasyncio.run(asyncio.to_thread(print))\n", "concurrent.futures.thread", True),
    ("import json\nprint(json.loads('1'))\n", "unicodedata", False),
    ("import re\nprint(re.match(input(), 'a'))\n", "unicodedata", True),
    ("import subprocess\nsubprocess.run(['true'])\n", "grp", False),
    ("import subprocess\nsubprocess.run(['true'], user='me')\n", "grp", not WINDOWS),
    ("import subprocess\noptions = eval_options()\nsubprocess.run(['true'], **options)\n", "grp", not WINDOWS),
    ("import socket\nsocket.socket()\n", "array", False),
    ("import socket\nsocket.send_fds(1, [], [])\n", "array", True),
    ("import reprlib\nprint(reprlib.repr(1))\n", "_pcc_eval", False),
    # Every module's globals lead to builtins, and a computed name to its eval.
    ("import reprlib\nprint(getattr(getattr(reprlib, input()), input()))\n", "_pcc_eval", True),
    ("import json\nprint(json.dumps(1))\n", "_typing_forms", False),
    ("import json\nprint(sentinel('S') | int)\n", "_typing_forms", True),
    ("import logging\nexec(input())\n", "pickle", True),
])
def test_a_rare_import_links_for_a_program_that_reaches_it(tmp_path, text, rare, linked):
    assert (rare in _linked(tmp_path, text)) is linked


def test_the_rare_imports_are_in_the_library_modules():
    """A row for an import that the module no longer has would only hide it."""
    from pcc.frontends.python import pipeline_dependency_closure as closure, pipeline_rare_links

    for row in pipeline_rare_links._ROWS:
        if row[0] == "builtins":
            continue  # the compiler's own functions for eval, exec and compile
        if WINDOWS and row[0] == "subprocess":
            continue  # its users and groups are in the source for POSIX
        with open(closure._locate_native_stdlib_module_source(row[0]), encoding="utf-8") as stream:
            source = stream.read()
        for name in row[1]:
            assert re.search(r"^\s*(import|from) " + re.escape(name.rpartition(".")[0] or name) + r"\b", source, re.M), (
                row[0], name)
