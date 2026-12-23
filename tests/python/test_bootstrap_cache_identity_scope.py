"""The frontend IR cache namespace must not be the whole source tree.

Per-module cache keys already bind the module's own sources, its transitive
imports, the compiler binary's own sha256, the target, and the options. The
identity on top of that is a *namespace*, and hashing all 999 bootstrap-relevant
files into it meant an edit anywhere -- a GUI file, a runtime C source, a
documentation-only tool -- invalidated every cached frontend IR module.

`pcc/backend/self_backend_cache_identity.py` already solved this for the object
cache and says so in its docstring: "Hashing the whole compiler source tree here
would invalidate every object after an unrelated frontend, package, runtime, or
documentation change." These tests hold the frontend identity to the same rule.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

import pcc.driver.bootstrap_cache_identity as identity


def _identity_with(tmp_path, rel_writes):
    root = tmp_path
    (root / "pcc").mkdir(parents=True, exist_ok=True)
    (root / "scripts").mkdir(parents=True, exist_ok=True)
    (root / "scripts" / "bootstrap.py").write_text(
        "# bootstrap driver\n", encoding="utf-8"
    )
    for rel, text in rel_writes.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return identity.bootstrap_source_sha256(root)


def test_frontend_sources_change_the_identity(tmp_path):
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/gui/window.py": "gui = 1\n",
    }
    before = _identity_with(tmp_path, base)
    after = _identity_with(
        tmp_path, {**base, "pcc/frontends/python/type_infer.py": "x = 2\n"}
    )
    assert before != after, "a frontend edit must change the namespace"


def test_unrelated_subtrees_do_not_change_the_identity(tmp_path):
    """A GUI or runtime-C edit cannot change frontend IR, so it must not
    invalidate every cached frontend module."""
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/gui/window.py": "gui = 1\n",
        "pcc/runtime/src/py_obj.c": "int a;\n",
    }
    before = _identity_with(tmp_path, base)
    for rel, changed in (
        ("pcc/gui/window.py", "gui = 2\n"),
        ("pcc/runtime/src/py_obj.c", "int a; int b;\n"),
    ):
        after = _identity_with(tmp_path, {**base, rel: changed})
        assert before == after, f"{rel} must not invalidate frontend IR cache"


def test_macho_object_and_link_surface_does_not_change_the_identity(tmp_path):
    """The assembler, object writer and linker consume IR; they cannot change
    the IR a module compiles to.

    `macho_linker_source_identity` already binds exactly these files for the
    link action -- the key that does depend on them -- so counting them here
    too only forced a cold frontend after every object-writer edit.  Measured
    cost of one such edit before this rule: 170 runtime objects rebuilt plus
    every cached frontend IR module, about 9.5 minutes.
    """
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/backend/native_object.py": "native = 1\n",
        "pcc/backend/macho_exec.py": "link = 1\n",
        "pcc/backend/arm64_asm_driver.py": "asm = 1\n",
    }
    before = _identity_with(tmp_path, base)
    for rel, changed in (
        ("pcc/backend/native_object.py", "native = 2\n"),
        ("pcc/backend/macho_exec.py", "link = 2\n"),
        ("pcc/backend/arm64_asm_driver.py", "asm = 2\n"),
    ):
        after = _identity_with(tmp_path, {**base, rel: changed})
        assert before == after, f"{rel} must not invalidate frontend IR cache"


def test_self_backend_emitter_sources_still_change_the_identity(tmp_path):
    """The IR->asm emitters are not excluded: `pcc/frontends/python/codegen`
    imports from them, so they can reach IR shape."""
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/backend/self_backend_aarch64_darwin.py": "emit = 1\n",
    }
    before = _identity_with(tmp_path, base)
    after = _identity_with(
        tmp_path,
        {**base, "pcc/backend/self_backend_aarch64_darwin.py": "emit = 2\n"},
    )
    assert before != after


def test_excluded_files_are_exactly_the_macho_link_surface():
    """One list, not two: a file added to the link identity must stop
    invalidating the frontend identity at the same moment."""
    from pcc.backend.self_backend_cache_identity import MACHO_LINK_SOURCE_PATHS

    assert identity._FRONTEND_IRRELEVANT_FILES == frozenset(
        MACHO_LINK_SOURCE_PATHS
    )


def test_c_toolchain_does_not_change_the_identity(tmp_path):
    """`pcc/frontends/c/codegen` (C code generator) and `pcc/frontends/c/evaluator` (C driver) are not
    imported by `pcc/frontends/python`, so they cannot change the IR a *Python*
    module compiles to.

    Editing the C driver used to invalidate every cached frontend IR module
    and force a fully cold stage; measured cost of one such edit was about
    9.5 minutes of runtime-module recompilation.
    """
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/frontends/c/codegen/c_codegen.py": "cgen = 1\n",
        "pcc/frontends/c/evaluator/c_evaluator.py": "drive = 1\n",
    }
    before = _identity_with(tmp_path, base)
    for rel, changed in (
        ("pcc/frontends/c/codegen/c_codegen.py", "cgen = 2\n"),
        ("pcc/frontends/c/evaluator/c_evaluator.py", "drive = 2\n"),
    ):
        after = _identity_with(tmp_path, {**base, rel: changed})
        assert before == after, f"{rel} must not invalidate frontend IR cache"


def test_python_parser_still_changes_the_identity(tmp_path):
    """`pcc/frontends/c/parse` holds the *Python* front door (`py_lift`, `py_parse`), not
    only the C parser, so it must stay bound."""
    base = {
        "pcc/frontends/python/type_infer.py": "x = 1\n",
        "pcc/frontends/python/py_lift.py": "lift = 1\n",
    }
    before = _identity_with(tmp_path, base)
    after = _identity_with(
        tmp_path, {**base, "pcc/frontends/python/py_lift.py": "lift = 2\n"}
    )
    assert before != after


@pytest.mark.parametrize("name", ["collector_source", "memory", "extract", "extract_world", "world_source", "orders", "rules_typing"])
def test_collector_theorems_do_not_change_the_identity(tmp_path, name):
    """The compiler's own certificates rest on other modules of the proof library."""
    base = {f"pcc/proof/{name}.py": "a = 1\n", "pcc/proof/kernel.py": "b = 1\n"}
    before = _identity_with(tmp_path, base)
    assert before == _identity_with(tmp_path, {**base, f"pcc/proof/{name}.py": "a = 2\n"})
    assert before != _identity_with(tmp_path, {**base, "pcc/proof/kernel.py": "b = 2\n"})


def test_the_compiler_uses_no_collector_theorem():
    from pcc.proof.session import Session

    session = Session()
    session.load("pcc.proof.bounded_loop")
    assert "pcc.proof.bounded_loop" in session.modules
    theorems = ("pcc.proof.collector_", "pcc.proof.memory", "pcc.proof.extract", "pcc.proof.world_", "pcc.proof.order", "pcc.proof.rules_")
    assert not [name for name in session.modules if name.startswith(theorems)]


_LIBRARY = {
    "pcc/frontends/python/type_infer.py": "x = 1\n",
    "pcc/stdlib/struct.py": "s = 1\n",
}


def test_a_library_edit_keeps_the_runtime_archive(tmp_path):
    _identity_with(tmp_path, _LIBRARY)
    before = identity.runtime_compiler_source_sha256(tmp_path)
    _identity_with(tmp_path, {**_LIBRARY, "pcc/stdlib/struct.py": "s = 2\n"})
    assert before == identity.runtime_compiler_source_sha256(tmp_path)
    _identity_with(tmp_path, {**_LIBRARY, "pcc/frontends/python/type_infer.py": "x = 2\n"})
    assert before != identity.runtime_compiler_source_sha256(tmp_path)


def test_a_library_edit_still_changes_the_frontend_identity(tmp_path):
    """Programs import the library, so the shared namespace keeps it."""
    before = _identity_with(tmp_path, _LIBRARY)
    assert before != _identity_with(tmp_path, {**_LIBRARY, "pcc/stdlib/struct.py": "s = 2\n"})


def test_runtime_modules_import_no_library_module():
    """``math`` is the compiler's own module; every other import is pcc's."""
    runtime = identity.repo_root() / "pcc" / "runtime" / "py"
    allowed = {"__future__", "math", "pcc", "pcc.extern", "pcc.unsafe",
               "pcc.runtime.py.py_abi_constants"}
    imported = set()
    for path in runtime.glob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                imported.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module)
    assert imported <= allowed


_TRACE = """
import os, sys
library, output = os.path.abspath(sys.argv[1]), sys.argv[2]
opened = []
def hook(event, args):
    if event == "open" and isinstance(args[0], str):
        if os.path.abspath(args[0]).startswith(library + os.sep):
            opened.append(args[0])
sys.addaudithook(hook)
from pcc.frontends.python import owned_runtime_build as build
from pcc.frontends.python.pipeline_targets import host_target_triple
runtime = os.path.join(os.path.dirname(library), "runtime")
for name in sys.argv[3:]:
    build._build_runtime_module(runtime, name, host_target_triple(), output,
                                build.runtime_ir_passes(runtime), build.runtime_build_config())
print(opened)
"""


def test_compiling_a_runtime_module_opens_no_library_file(tmp_path):
    root = identity.repo_root()
    result = subprocess.run(
        [sys.executable, "-c", _TRACE, str(root / "pcc" / "stdlib"), str(tmp_path),
         "py_complex_pow", "freestanding_gc_control"],
        capture_output=True, text=True, timeout=120,
        env={**os.environ, "PYTHONPATH": str(root)}, cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines()[-1] == "[]"
    assert Path(tmp_path, "py_complex_pow.o").stat().st_size > 0
