"""Which imports the compiled-module closure check sees, on every route.

``py_compiled_module_import_by_name`` resolves through the image's own
registry, so a compiled-module import of a module the closure lacks links
cleanly and raises ``ModuleNotFoundError`` only when it runs. The check
refuses that at compile time. It finds the imports by the global names that
``codegen/import_lowering.py`` gives each form, and it used to miss
``from m import x`` and ``from m import *``. It ran only on the serial
multi-module route; the single-module route and the frontend workers, which
render no IR text on their direct routes, now run it too.

An import of a module the closure leaves out never becomes a compiled-module
import. Under strict no-libpython compilation the codegen raises CPython's
``ModuleNotFoundError`` at that statement, as for a module CPython cannot
find, so a guarded import still takes its fallback. A program outside the
pcc tree that imports a pcc module the closure leaves out is different: the
module is the compiler itself, which ``pipeline_import_policy`` keeps out of
every program, and CPython would import it from an installed pcc. That is a
compile-time error. The original engine example (#22) linked and failed
only at run time.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import compiled_module_imports, pipeline
from pcc.frontends.python.codegen import layer1

IMPORT_LOWERING = (
    Path(pipeline.__file__).resolve().parent / "codegen" / "import_lowering.py"
)


def test_every_compiled_module_import_global_is_scanned():
    source = IMPORT_LOWERING.read_text(encoding="utf-8")
    emitted = set(re.findall(r'f"(\.pcc\.compiled\.[a-z.]+\.)\{module_name\}"', source))
    assert emitted == {
        ".pcc.compiled.mod.", ".pcc.compiled.ensure.",
        ".pcc.compiled.from.mod.", ".pcc.compiled.star.mod.",
    }
    assert emitted == set(compiled_module_imports.COMPILED_MODULE_IMPORT_GLOBAL_PREFIXES)
    assert {"@" + prefix for prefix in emitted} == set(pipeline._COMPILED_MODULE_IMPORT_PREFIXES)


IR = """\
@.pcc.compiled.mod.pkg.plain = internal constant [10 x i8] c"pkg.plain\\00"
@.pcc.compiled.ensure.pkg.guarded = internal constant [12 x i8] c"pkg.guarded\\00"
@.pcc.compiled.from.mod.pkg.named = internal constant [10 x i8] c"pkg.named\\00"
@.pcc.compiled.star.mod.pkg.starred = internal constant [12 x i8] c"pkg.starred\\00"
"""
TARGETS = ["pkg.plain", "pkg.guarded", "pkg.named", "pkg.starred"]


def test_each_import_form_names_its_module():
    assert sorted(pipeline._compiled_module_import_targets(IR)) == sorted(TARGETS)
    pipeline._check_compiled_module_imports_are_in_closure("main", IR, ["main", *TARGETS])
    for missing in TARGETS:
        present = ["main", *(name for name in TARGETS if name != missing)]
        with pytest.raises(pipeline.PyPipelineError) as raised:
            pipeline._check_compiled_module_imports_are_in_closure("main", IR, present)
        assert str(raised.value).startswith(
            "module main imports compiled module(s) missing from the closure: "
            + missing + ";"
        )


def test_global_names_give_the_same_modules_as_the_ir_text():
    # The workers read a generated module's globals instead of its text.
    names = [line.split(" = ", 1)[0][1:] for line in IR.splitlines()]
    names += [".cstr.symbol.1", ".pcc.compiled.mod.", "py_main"]
    assert compiled_module_imports.compiled_module_import_targets_in_globals(names) == TARGETS


GHOST = '@.pcc.compiled.mod.ghost = internal constant [6 x i8] c"ghost\\00"\n'


@pytest.mark.usefixtures("host_compiler")
def test_a_program_of_one_module_checks_its_compiled_imports(tmp_path, monkeypatch):
    generate = layer1.L1CodeGen.generate

    def generate_with_a_ghost_import(self, module=None):
        return str(generate(self, module)) + GHOST

    monkeypatch.setattr(layer1.L1CodeGen, "generate", generate_with_a_ghost_import)
    program = tmp_path / "solo.py"
    program.write_text("print('solo')\n")
    with pytest.raises(pipeline.PyPipelineError) as raised:
        pipeline.compile_python(str(program), str(tmp_path / "solo.ll"), emit_llvm_only=True)
    assert str(raised.value).startswith(
        "module solo imports compiled module(s) missing from the closure: ghost;"
    )
    # A library's imports resolve in the image that links it.
    pipeline.compile_python(
        str(program), str(tmp_path / "solo_library.ll"),
        emit_llvm_only=True, python_library=True,
    )
    assert "@.pcc.compiled.mod.ghost" in (tmp_path / "solo_library.ll").read_text()


CONTEXT_ONLY_SOURCE = """\
def run():
    from context_only import helper
    return helper()
"""


def _context_only_ir(program_module_names):
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.py_lift import parse_and_lift

    module = type_infer.infer_module(parse_and_lift(CONTEXT_ONLY_SOURCE, "user.py", "user"))
    codegen = layer1.L1CodeGen(module, ir_scaffold_mode="on")
    # The export table names context_only, as for a module that only gives
    # a codegen mixin's host class its type context.
    codegen._native_module_exports = {
        "context_only": {"other": {"kind": "constant", "value": 1}},
    }
    codegen._program_module_names = set(program_module_names)
    return str(codegen.generate(module))


def test_a_module_known_only_from_the_export_table_is_not_a_compiled_sibling():
    outside = _context_only_ir(["user", "elsewhere"])
    assert compiled_module_imports.compiled_module_import_targets(outside) == []
    # The import raises where it runs, as for any module the closure lacks.
    # The runtime makes the message from the name, a byte-escaped constant.
    name = "".join("\\%02X" % byte for byte in b"context_only\0")
    assert name in outside
    assert re.search(r"\bcall [^\n]*@py_raise_module_not_found\(", outside)
    inside = _context_only_ir(["user", "context_only"])
    assert compiled_module_imports.compiled_module_import_targets(inside) == ["context_only"]


WORKER_SITECUSTOMIZE = '''\
import os
import sys

# A worker is its own interpreter or a fork of the server.
if ("--pcc-python-multi-codegen-worker" in sys.argv
        or "pcc.frontends.python.worker_process_fork_server" in sys.orig_argv):
    from pcc.frontends.python.codegen import layer1
    from pcc.ir.compat import ir

    _generate_initial_module = layer1.L1CodeGen._generate_initial_module

    def _with_a_ghost_import(self):
        text = _generate_initial_module(self)
        data = [ord(ch) for ch in "ghost"] + [0]
        ty = ir.ArrayType(ir.IntType(8), len(data))
        gv = ir.GlobalVariable(self.module, ty, name=".pcc.compiled.mod.ghost")
        gv.linkage = "internal"
        gv.global_constant = True
        gv.initializer = ir.Constant(ty, data)
        with open(os.environ["GHOST_MARKER"], "a") as marker:
            marker.write("worker\\n")
        return text

    layer1.L1CodeGen._generate_initial_module = _with_a_ghost_import
'''


def test_frontend_workers_check_their_compiled_imports(tmp_path, pcc_runtime_archive):
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(WORKER_SITECUSTOMIZE)
    (tmp_path / "helper.py").write_text("def value():\n    return 1\n")
    program = tmp_path / "main.py"
    program.write_text("import helper\nprint(helper.value())\n")
    marker = tmp_path / "marker"
    env = dict(
        os.environ,
        PCC_NO_AUTO_PCC1="1",
        PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
        PCC_PY_FRONTEND_JOBS="2",
        GHOST_MARKER=str(marker),
        PYTHONPATH=os.pathsep.join(
            [str(site)] + [entry for entry in os.environ.get("PYTHONPATH", "").split(os.pathsep) if entry]
        ),
    )
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", str(program), "-o", str(tmp_path / "main")],
        capture_output=True, text=True, timeout=300, env=env, cwd=tmp_path,
    )
    output = compiled.stdout + compiled.stderr
    # The ghost import was added in a codegen worker, not in the parent.
    assert marker.exists() and "worker" in marker.read_text(), output
    assert compiled.returncode != 0, output
    assert "imports compiled module(s) missing from the closure: ghost;" in output, output


def _compile(tmp_path, program, pcc_runtime_archive):
    binary = tmp_path / program.stem
    env = dict(
        os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
    )
    compiled = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", str(program), "-o", str(binary)],
        capture_output=True, text=True, timeout=300, env=env,
    )
    return compiled, binary, env


def test_a_program_cannot_import_a_compiler_module(tmp_path, pcc_runtime_archive):
    # pcc.kernel_ir is the kernel compiler, which the closure keeps out of a
    # program. A guard does not turn the import into a run-time fallback.
    program = tmp_path / "left_out.py"
    program.write_text(
        "try:\n"
        "    from pcc.kernel_ir import binary32\n"
        "except ImportError as exc:\n"
        "    print('guarded', type(exc).__name__, exc)\n"
        "print('after')\n"
    )
    compiled, _binary, _env = _compile(tmp_path, program, pcc_runtime_archive)
    output = compiled.stdout + compiled.stderr
    assert compiled.returncode != 0, output
    assert "PCC-PY-IMPORT-COMPILER-MODULE: 'pcc.kernel_ir' is a module of the pcc compiler" in output, output
    assert (
        "a program imports only pcc.driver.python_target, pcc.proof, "
        "pcc.stdlib._structseq from pcc"
        in output
    ), output


def test_a_name_the_pcc_tree_lacks_still_raises_where_it_runs(tmp_path, pcc_runtime_archive):
    # CPython cannot import these from an installed pcc either, so the
    # guarded imports take their fallback.
    program = tmp_path / "lacking.py"
    program.write_text(
        "try:\n"
        "    import pcc.no_such_module\n"
        "except ImportError as exc:\n"
        "    print('guarded', type(exc).__name__, exc)\n"
        "try:\n"
        "    from pcc import no_such_export\n"
        "except ImportError as exc:\n"
        "    print('guarded', type(exc).__name__, exc)\n"
        "print('after')\n"
    )
    compiled, binary, env = _compile(tmp_path, program, pcc_runtime_archive)
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, env=env)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    # CPython's from-import message also names the package's file.
    assert ran.stdout == (
        "guarded ModuleNotFoundError No module named 'pcc.no_such_module'\n"
        "guarded ImportError cannot import name 'no_such_export' from 'pcc'\n"
        "after\n"
    ), ran.stdout + ran.stderr



def test_import_of_a_pcc_submodule_checks_that_the_module_exists():
    # pcc is a native builtin package: "import pcc.x" binds pcc only when
    # pcc.x is a file or directory of the pcc tree (a namespace package
    # included) or a module the compiler provides.
    from pcc.frontends.python.codegen.import_lowering import _pcc_tree_lacks_module
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module

    module = infer_module(parse_and_lift("x = 1\n", "probe.py", "probe"))
    host = layer1.L1CodeGen(module)
    for name in ("pcc.virtual_thread", "pcc.unsafe", "pcc.extern", "pcc.frontends",
                 "pcc.frontends.rust", "pcc.driver.cli_bootstrap"):
        assert not _pcc_tree_lacks_module(host, name), name
    for name in ("pcc.no_such_module", "pcc.frontends.no_such_module"):
        assert _pcc_tree_lacks_module(host, name), name


def test_a_missing_module_outside_pcc_still_raises_where_it_runs(tmp_path, pcc_runtime_archive):
    program = tmp_path / "missing.py"
    program.write_text(
        "try:\n"
        "    import pcc_no_such_module\n"
        "except ImportError as exc:\n"
        "    print('guarded', type(exc).__name__, exc)\n"
        "print('after')\n"
        "import pcc_no_such_module\n"
        "print('not reached')\n"
    )
    compiled, binary, env = _compile(tmp_path, program, pcc_runtime_archive)
    assert compiled.returncode == 0, compiled.stdout + compiled.stderr
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30, env=env)
    assert ran.stdout == (
        "guarded ModuleNotFoundError No module named 'pcc_no_such_module'\nafter\n"
    ), ran.stdout + ran.stderr
    assert ran.returncode != 0
    assert "ModuleNotFoundError: No module named 'pcc_no_such_module'" in ran.stderr
