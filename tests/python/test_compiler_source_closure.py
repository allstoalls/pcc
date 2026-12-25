"""The import closure behind the compiler identities misses no import.

``pcc.driver.source_closure`` scans text, because pcc1 has no ``ast`` module
for Python source and has to compute the same identity as pcc0. A missed
import would be a stale cache hit, so the scan is compared with CPython's
parser over every module of the tree.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from pcc.driver import bootstrap_cache_identity as identity
from pcc.driver import source_closure
from pcc.driver.source_closure import SourceTree, computed_imports, import_closure, runtime_module_imports


ROOT = Path(__file__).resolve().parents[2]


def _statements(tree: ast.AST) -> set[tuple[str, str]]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(("", alias.name) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            found.update((base, alias.name) for alias in node.names)
    return found


@pytest.mark.parametrize("area", ["frontends/python", "frontends/c", "backend", "stdlib", "other"])
def test_the_text_scan_finds_every_import_statement(area):
    areas = ("frontends/python", "frontends/c", "backend", "stdlib")
    missed = {}
    for path in sorted((ROOT / "pcc").rglob("*.py")):
        relative = path.relative_to(ROOT / "pcc").as_posix()
        owner = next((name for name in areas if relative.startswith(name + "/")), "other")
        if owner != area or "__pycache__" in relative or relative.startswith(("gui/", "runtime/build")):
            continue
        text = path.read_text(encoding="utf-8")
        scanned = {(base, name) for base, names, _indented in source_closure.scan_imports(text) for name in names}
        missing = _statements(ast.parse(text)) - scanned
        if missing:
            missed[relative] = sorted(missing)
    assert not missed


def _loads_by_name(tree: ast.AST) -> list[ast.AST]:
    """Uses of the functions that import a module given as a value."""
    names = {"import_module", "__import__", "run_module", "run_path", "exec_module",
             "spec_from_file_location", "SourceFileLoader"}
    # A plain name counts when the module imported it, or it is the builtin.
    imported = {alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
                for alias in node.names if alias.name in names} | {"__import__"}
    return [node for node in ast.walk(tree)
            if (isinstance(node, ast.Attribute) and node.attr in names)
            or (isinstance(node, ast.Name) and node.id in imported)]


def test_dynamic_imports_of_the_compiler_name_their_module():
    """Every load by value in the closure is a call with a literal name, the
    form ``scan_dynamic_imports`` follows. A computed name would make every
    module relevant; an alias of the function would hide from the scan."""
    tree = SourceTree(str(ROOT))
    files = identity.frontend_ir_source_files(tree)
    literal = 0
    for relative in files:
        if not relative.startswith("pcc/") or relative.startswith("pcc/stdlib/"):
            continue
        parsed = ast.parse(tree.read(relative))
        calls = {id(node.func): node for node in ast.walk(parsed) if isinstance(node, ast.Call)}
        for use in _loads_by_name(parsed):
            call = calls.get(id(use))
            assert call is not None, f"{relative}:{use.lineno} passes an import function around"
            name = call.args[0]
            assert isinstance(name, ast.Constant) and isinstance(name.value, str), f"{relative}:{use.lineno}"
            literal += 1
    assert literal >= 4
    assert computed_imports(tree, ["pcc.frontends.python.pipeline"], ("pcc.driver.cli_bootstrap",)) == []


def _tree(root: Path, sources: dict[str, str]) -> SourceTree:
    for relative, text in sources.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
    return SourceTree(str(root))


def test_every_import_form_is_followed(tmp_path):
    tree = _tree(tmp_path, {
        "pcc/__init__.py": "",
        "pcc/a.py": '''"""``from pcc.prose import x`` is an example.

import pcc.prose_line as a parser would not
"""
import os, pcc.plain as plain
from pcc.many import (
    one,  # comment, with a comma
    two as second,
)
from pcc.many import three, \\
    four
if os.name: from pcc.inline import value
from .relative import thing
from . import sibling
from pcc.package import submodule, attribute
lazy import pcc.lazy_module
lazy from pcc.lazy_owner import value
# from pcc.commented import x


def late():
    import importlib
    from pcc.function import value
    importlib.import_module("pcc.dynamic")
    importlib.import_module(
        'pcc.wrapped', package=None)
    __import__("pcc.dunder", fromlist=["x"])
    command = ["python", "-m", "pcc.command"]
    child = "import sys\\nfrom pcc.child import run\\nrun()"
    second = "import sys\\nimport pcc.child_line"
    refused = "lazy from ... import * is not allowed"
    return "from pcc.quoted import run"
''',
        "pcc/package/__init__.py": "",
        "pcc/package/submodule.py": "",
        **{f"pcc/{name}.py": "" for name in (
            "plain", "many", "inline", "relative", "sibling", "function", "dynamic", "wrapped", "dunder",
            "command", "child", "child_line", "lazy_module", "lazy_owner", "quoted", "prose", "commented", "unused")},
    })
    closure = import_closure(tree, ["pcc.a"])
    assert set(closure) == {"pcc/__init__.py", "pcc/a.py", "pcc/package/__init__.py", "pcc/package/submodule.py"} | {
        f"pcc/{name}.py" for name in (
            "plain", "many", "inline", "relative", "sibling", "function", "dynamic", "wrapped", "dunder",
            "command", "child", "child_line", "lazy_module", "lazy_owner", "quoted")}


def test_a_computed_import_makes_every_module_relevant(tmp_path):
    sources = {"pcc/__init__.py": "", "pcc/a.py": "import importlib\nimportlib.import_module(name)\n",
               "pcc/far/away.py": ""}
    assert import_closure(_tree(tmp_path, sources), ["pcc.a"]) == ["pcc/__init__.py", "pcc/a.py", "pcc/far/away.py"]


def test_a_missing_root_is_an_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="pcc.absent"):
        import_closure(_tree(tmp_path, {"pcc/__init__.py": ""}), ["pcc.absent"])


def test_lazy_package_exports_count_only_for_the_names_that_are_read(tmp_path):
    package = '''"""A package."""
def __getattr__(name):
    if name == "cheap":
        return int
    if name == "first" or name == "second":
        from pcc.heavy import value
        return value
    from pcc.rest import table
    return table[name]


from pcc.always import x
'''
    for body, extra in (
        ("from pcc import cheap\n", set()),
        ("from pcc import second\n", {"heavy"}),
        ("import pcc\nvalue = pcc.first\n", {"heavy"}),
        ("from pcc import other\n", {"rest"}),
        ("from pcc import *\n", {"heavy", "rest", "always", "a"}),
    ):
        tree = _tree(tmp_path, {"pcc/__init__.py": package, "pcc/a.py": body, "pcc/heavy.py": "",
                                "pcc/rest.py": "", "pcc/always.py": ""})
        assert set(import_closure(tree, ["pcc.a"])) == {
            "pcc/__init__.py", "pcc/a.py", "pcc/always.py"} | {f"pcc/{name}.py" for name in extra}, body


def test_a_tree_reports_files_written_after_it_read_them(tmp_path):
    tree = _tree(tmp_path, {"pcc/__init__.py": "", "pcc/a.py": "x = 1\n", "pcc/b.py": ""})
    tree.framed_sha256(import_closure(tree, ["pcc.a"]))
    assert tree.changed_files() == []
    (tmp_path / "pcc/b.py").write_text("unread = 1\n")
    assert tree.changed_files() == []
    # The same text again: a build in between may have read another version.
    time.sleep(0.05)  # Windows stamps files in steps of up to 16 ms.
    (tmp_path / "pcc/a.py").write_text("x = 1\n")
    assert tree.changed_files() == ["pcc/a.py"]


def test_runtime_modules_depend_on_their_own_imports(tmp_path):
    tree = _tree(tmp_path / "compiler", {
        "pcc/__init__.py": "", "pcc/unsafe/__init__.py": "", "pcc/stdlib/math.py": "import errno\n",
        "pcc/stdlib/errno.py": "", "pcc/runtime/py/constants.py": "A = 1\n",
    })
    runtime = tmp_path / "runtime"
    _tree(runtime, {
        "py/constants.py": "A = 2\n", "py/neighbour.py": "",
        "py/module.py": "import math\nimport neighbour\nfrom pcc.unsafe import load_i64\n"
                        "from pcc.runtime.py.constants import A\n",
    })
    tree = SourceTree(str(tmp_path / "compiler"), str(runtime))
    covered = ["pcc/__init__.py", "pcc/unsafe/__init__.py", "pcc/runtime/py/constants.py"]
    imports = runtime_module_imports(tree, "module", covered)
    assert imports == ["pcc/runtime/py/constants.py", "pcc/runtime/py/neighbour.py",
                       "pcc/stdlib/errno.py", "pcc/stdlib/math.py"]
    # The runtime's own copy, not the compiler's.
    assert tree.read("pcc/runtime/py/constants.py") == b"A = 2\n"



def test_the_real_identities_have_the_intended_reach():
    tree = SourceTree(str(ROOT))
    runtime = set(identity.runtime_compiler_files(tree))
    steps = {step: set(identity.runtime_compiler_files(tree, step)) for step in ("ir", "object")}
    frontend = set(identity.frontend_ir_source_files(tree))

    # Reached by statements at module level, inside functions and by name.
    for path in ("pcc/frontends/python/codegen/unsafe_lowering.py",
                 "pcc/frontends/python/codegen/private_frame_scopes.py",
                 "pcc/frontends/python/runtime_gc_pressure.py", "pcc/runtime/py/py_abi_constants.py",
                 "pcc/backend/self_backend_aarch64_darwin_regalloc.py"):
        assert path in runtime and path in steps["ir"], path
    assert "pcc/proof/session.py" in frontend, "bounded-loop certificates change the IR of typed programs"
    assert {"pcc/__main__.py", "pcc/driver/cli_bootstrap.py", "scripts/bootstrap.py", "pcc/stdlib/re/__init__.py"} <= frontend

    # The object step reads IR: no Python frontend beyond its own helpers.
    assert steps["object"] < runtime
    assert "pcc/frontends/python/runtime_cross_module_inline.py" in steps["object"]
    assert "pcc/backend/self_backend_aarch64_darwin_regalloc.py" in steps["object"]
    for path in ("pcc/frontends/python/pipeline.py", "pcc/frontends/python/codegen/layer1.py",
                 "pcc/frontends/python/codegen/unsafe_lowering.py"):
        assert path not in steps["object"], path

    # Everything another language, command or program kind owns.
    for path in ("pcc/driver/cli_kernel_image.py", "pcc/backend/aarch64_kernel_image.py", "pcc/api.py",
                 "pcc/driver/cli_core.py", "pcc/package/install.py"):
        assert (ROOT / path).is_file() and path not in runtime | frontend, path
    for prefix in ("pcc/frontends/cpp/", "pcc/frontends/rust/", "pcc/frontends/java/", "pcc/frontends/go/", "pcc/gui/"):
        assert not [path for path in runtime | frontend if path.startswith(prefix)], prefix

    # pcc0 and pcc1 name one archive identity; only a native compiler's steps
    # depend on the standard library it runs, and on what that imports.
    native = set(identity.runtime_compiler_files(tree, "ir", native=True))
    assert steps["ir"] < native
    assert {path for path in native - steps["ir"] if not path.startswith("pcc/stdlib/")} == {"pcc/virtual_thread.py"}


def test_darwin_arm64_objects_outlive_edits_of_the_other_targets(tmp_path):
    """An edit makes the objects stale that it can change, and no others."""
    files = set(identity.darwin_arm64_emitter_files(SourceTree(str(ROOT))))
    copy = tmp_path / "tree"
    shutil.copytree(ROOT / "pcc" / "backend", copy / "pcc" / "backend", ignore=shutil.ignore_patterns("__pycache__"))
    for path in files:
        (copy / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, copy / path)

    def after_an_edit(path, host):
        before = identity.bootstrap_object_cache_identity(copy, host)
        source = copy / path
        text = source.read_bytes()
        source.write_bytes(text + b"\n# edited\n")
        try:
            return identity.bootstrap_object_cache_identity(copy, host) == before
        finally:
            source.write_bytes(text)

    others = ("self_backend_x86_64_linux.py", "self_backend_x86_mir_select.py", "self_backend_win64_abi.py",
              "x86_64_encode.py", "elf_x86_64.py", "coff_x86_64.py", "pe_x86_64.py", "arm64_elf_driver.py")
    for name in others:
        assert after_an_edit("pcc/backend/" + name, "arm64-apple-darwin"), name
        assert not after_an_edit("pcc/backend/" + name, "x86_64-unknown-linux-gnu"), name
    # What the emitter runs outside pcc/backend counts too.
    for path in ("pcc/backend/self_backend_aarch64_darwin_regalloc.py", "pcc/backend/self_backend_aarch64_frame.py",
                 "pcc/backend/native_object.py", "pcc/backend/self_backend_indexed_codec.py",
                 "pcc/ir/optimization/tailcall_ir.py", "pcc/ir/support/_float_bits.py"):
        assert not after_an_edit(path, "arm64-apple-darwin"), path


def test_the_darwin_arm64_emitter_loads_nothing_outside_its_identity(tmp_path):
    """Emit and encode one module in a fresh process, as a worker does, and
    compare the modules it loaded with the files the identity covers."""
    (tmp_path / "module.ll").write_text(textwrap.dedent("""
        target triple = "arm64-apple-darwin"
        declare double @outside(double)
        define double @work(i64 %n, double %x) {
        entry:
          %positive = icmp sgt i64 %n, 0
          br i1 %positive, label %more, label %done
        more:
          %y = call double @outside(double %x)
          %z = fmul double %y, 1.5
          ret double %z
        done:
          ret double %x
        }
    """))
    program = tmp_path / "emit.py"
    program.write_text(textwrap.dedent("""
        import json, os, sys
        from pcc.backend.self_backend_parse import parse_self_backend_module
        from pcc.backend.self_backend_aarch64_darwin import emit_aarch64_darwin_indexed_transport
        from pcc.backend.native_object import encode_native_object_from_sections
        from pcc.backend.self_backend_indexed_codec import encode_indexed_module_file

        module = parse_self_backend_module(open(sys.argv[2]).read())
        encode_indexed_module_file(sys.argv[1], module)
        transport = emit_aarch64_darwin_indexed_transport(module, optimize=True)
        sections, undefined = transport.assemble_sections()
        assert encode_native_object_from_sections(sections, undefined=undefined)
        root = os.getcwd() + os.sep
        files = [getattr(module, "__file__", None) or "" for module in list(sys.modules.values())]
        print(json.dumps(sorted(path[len(root):] for path in files if path.startswith(root + "pcc" + os.sep))))
    """))
    ran = subprocess.run([sys.executable, str(program), str(tmp_path / "key.pidx"), str(tmp_path / "module.ll")],
                         cwd=ROOT, text=True, capture_output=True, timeout=60, env=dict(os.environ, PYTHONPATH=str(ROOT)))
    assert ran.returncode == 0, ran.stderr
    loaded = set(json.loads(ran.stdout))
    assert "pcc/backend/self_backend_aarch64_darwin.py" in loaded
    assert loaded <= set(identity.darwin_arm64_emitter_files(SourceTree(str(ROOT))))


COMPILE_CACHES = tuple("pcc/frontends/python/" + name + ".py" for name in (
    "compile_cache", "direct_object_cache", "kernel_objects", "module_export_cache", "module_object_cache",
    "source_answers",
)) + ("pcc/tools/compiler_cache_retention.py",)


def test_an_edit_of_a_compile_cache_rebuilds_no_runtime_module():
    tree = SourceTree(str(ROOT))
    for step, native in (("", True), ("ir", False), ("ir", True), ("object", False), ("object", True)):
        assert not set(COMPILE_CACHES) & set(identity.runtime_compiler_files(tree, step, native)), (step, native)
    # What a cache keeps does depend on how it is kept.
    assert set(COMPILE_CACHES) <= set(identity.frontend_ir_source_files(tree))


def test_a_runtime_module_compiles_without_the_compile_caches(tmp_path, monkeypatch):
    """A real worker of a runtime build, which fails if it loads or opens a
    compiler file outside the identity of its step."""
    from pcc.frontends.python import owned_runtime_build as build
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from pcc.frontends.python.runtime_step_records import RuntimeSteps

    # A program compile with these settings would keep objects and answers.
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_MODULE_OBJECT_CACHE_DIR", str(tmp_path / "kept"))
    runtime_dir = str(ROOT / "pcc" / "runtime")
    names = ["py_counted_objects"]
    target = host_target_triple()
    passes = build.runtime_ir_passes(runtime_dir)
    config = build.runtime_build_config()
    output = tmp_path / "objects"
    output.mkdir()
    prefix = [sys.executable, "-m", "pcc"]
    steps = RuntimeSteps(runtime_dir, names, target, str(output), passes, config, str(ROOT),
                         prefix, build._RUNTIME_IR_OUTPUT_ENV)
    manifest = {"phase": "ir", "runtime_dir": runtime_dir, "target": target, "output_dir": str(output),
                "passes": passes, "config": config, **steps.worker_facts("ir")}
    assert manifest["covered"] and not set(COMPILE_CACHES) & set(manifest["covered"])

    build._build_runtime_modules_in_workers(prefix, names, 1, manifest)

    assert (output / "py_counted_objects.opt.ll").stat().st_size > 0
    assert not (tmp_path / "kept").exists()


def test_the_host_load_guard_stays_out_of_the_native_compiler():
    """The guard reads CPython's module table, so pcc1 must not compile it."""
    from pcc.frontends.python import pipeline_import_scan as scan
    from pcc.frontends.python.pipeline_dependency_closure import _package_import_targets

    guard = "pcc.frontends.python.runtime_build_guard"
    for module in ("runtime_object_step", "owned_runtime_build"):
        path = ROOT / "pcc" / "frontends" / "python" / (module + ".py")
        targets = _package_import_targets(str(path), "pcc.frontends.python." + module, root_dir=str(ROOT))
        assert guard not in [name for _, name in targets]
    source = (ROOT / "pcc/frontends/python/runtime_object_step.py").read_text()
    assert guard in scan._without_inactive_implementation_imports(source, implementation="cpython")
    assert guard not in scan._without_inactive_runtime_imports(source)


def test_characters_beyond_ascii_do_not_change_the_scan():
    source = (
        "# \u4e2d\u6587 import pcc.prose\r\n"
        "import pcc.first; name = '\U0001f600'; from pcc.second import a as b, c\n"
        "text = '\u00e9\\nimport pcc.third'\n"
        "def load():\n    \"\"\"\u2014 text\"\"\"\n    import_module('pcc.fourth')\n"
    )
    text = source_closure._scan_text(source.encode("utf-8"))
    assert text.isascii() and "\r" not in text
    expected = source.replace("\r\n", "\n")
    assert source_closure.scan_imports(text) == source_closure.scan_imports(expected) == [
        ("", ["pcc.first"], False), ("pcc.second", ["a", "c"], True), ("", ["pcc.third"], True)]
    assert source_closure.scan_dynamic_imports(text) == source_closure.scan_dynamic_imports(expected)
    with pytest.raises(UnicodeDecodeError):
        source_closure._scan_text(b"import pcc\xff")
