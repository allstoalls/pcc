"""A module name bound by an import and by a ``class`` or ``def`` statement.

``try: from m import X`` with ``class X`` in the ``except ImportError`` block
stopped the compile when m has a class X; with ``def`` in its place, code in a
function called whichever of the two was declared last. ``queue`` takes
``Empty`` from ``_queue`` this way.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.py_ast import Assign, ClassDef, Delete, ImportFrom
from pcc.frontends.python.py_lift import parse_and_lift

PROGRAMS = Path(__file__).resolve().parents[1] / "fixtures" / "native"


@pytest.mark.integration
@pytest.mark.parametrize("program, provider", [
    ("rebound_definitions", "rebound_provider"),
    ("rebound_star_imports", "star_imported_names"),
    ("replaced_definitions", "replaced_provider"),
    ("assigned_variables", "assigned_settings"),
    ("assigned_bases", "assigned_bases_provider"),
    ("rebound_modules", "rebound_module_provider"),
    ("replaced_methods", "replaced_method_provider"),
    ("deleted_class_names", "deleted_class_provider"),
    ("replaced_star_names", "replaced_star_provider replaced_star_source"),
    ("converted_star_names", "converted_star_provider converted_star_source"),
    ("reimported_modules", "reimported_provider"),
    ("platform_star_imports", "platform_star_provider platform_star_parts platform_star_windows"),
])
def test_program_matches_cpython(program, provider, tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    for module in (program, *provider.split()):
        shutil.copy(PROGRAMS / (module + ".py"), tmp_path)
    source = tmp_path / (program + ".py")
    expected = subprocess.run([sys.executable, "-B", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / (program + ".bin")
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


def test_each_statement_gets_a_name_of_its_own():
    module = parse_and_lift(
        "try:\n"
        "    from m import before, X, after\n"
        "except ImportError:\n"
        "    class X(Exception):\n"
        "        pass\n", "p.py", "p")
    body = module.body[0].body
    assert [type(stmt) for stmt in body] == [ImportFrom, Assign, Delete, ImportFrom]
    # A later name that is missing leaves the earlier ones bound.
    hidden = body[1].value.ident
    assert body[0].names == (("before", None), ("X", hidden))
    assert (body[1].targets[0].ident, body[2].targets[0].ident) == ("X", hidden)
    assert body[3].names == (("after", None),)
    made, bound = module.body[0].handlers[0].body
    assert isinstance(made, ClassDef) and made.source_name == "X" and made.name not in ("X", hidden)
    assert (bound.targets[0].ident, bound.value.ident) == ("X", made.name)


@pytest.mark.parametrize("source", [
    "from m import X\nclass Y(X):\n    pass\n",
    "try:\n    from m import X\nexcept ImportError:\n    X = None\n",
    "if flag:\n    def f():\n        pass\nelse:\n    def f():\n        pass\n",
    "try:\n    from typing import final\nexcept ImportError:\n    def final(f):\n        return f\n",
    "from m import f\nclass C:\n    def f(self):\n        pass\n",
])
def test_other_names_keep_their_statements(source):
    from pcc.frontends.python.rebound_definitions import lower_rebound_definitions

    module = parse_and_lift(source, "p.py", "p")
    assert lower_rebound_definitions(module, (), ()) is module
    assert "__pcc_def" not in repr(module)


def test_names_of_star_imports_count_as_imports():
    from pcc.frontends.python.py_parse import parse
    from pcc.frontends.python.rebound_definitions import lower_rebound_definitions
    from pcc.frontends.python.star_import_names import StarImportNames

    sources = {
        "pkg": "from .inner import *\nfrom ..outside import *\nfrom pkg import *\nLIMIT = 3\n",
        "pkg.inner": "try:\n    import os.path as paths\nexcept ImportError:\n    def late(): pass\nclass X: pass\n",
    }
    names = StarImportNames(
        lambda name: (parse(sources[name], filename=name), name == "pkg") if name in sources else None)
    text = "if 1:\n    from pkg import *\nclass X: pass\ndef other(): pass\n"
    found = names.names(parse(text, filename="t.py"), "t", False)
    assert found == {"LIMIT", "paths", "late", "X"}
    module = lower_rebound_definitions(parse_and_lift(text, "t.py", "t"), found, ())
    assert [stmt.name for stmt in module.body if hasattr(stmt, "name")] == ["__pcc_def1__X", "other"]


def _write_program(tmp_path, sources):
    paths = []
    for name in sources:
        file_path = tmp_path / (name + ".py")
        file_path.write_text(sources[name])
        paths.append(str(file_path))
    return paths, list(sources)


REPLACING = {
    "provider": "import time\ndef hook(): return 1\ndef other(): return hook()\nclass Box: pass\nlimit = 3\n",
    "entry": "import provider as p\ndef mine(): return 2\np.hook = mine\np.limit = 4\np.added = 5\n",
}


def test_a_definition_that_another_module_assigns_is_a_variable(tmp_path):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    paths, names = _write_program(tmp_path, REPLACING)
    modules, exports, _derived = build_closed_world_context(paths, names)
    kinds = {name: info["kind"] for name, info in exports["provider"].items()}
    assert (kinds["hook"], kinds["other"], kinds["Box"]) == ("module_global", "function", "class")
    assert [stmt.name for stmt in modules[0].body if hasattr(stmt, "name")] == ["__pcc_def1__hook", "other", "Box"]


def test_a_star_import_name_that_another_module_assigns_is_declared(tmp_path):
    from pcc.frontends.python.pipeline_context import build_closed_world_context

    paths, names = _write_program(tmp_path, {
        "source": "class X: pass\nclass Y: pass\n",
        "provider": "from source import *\ndef use(): return X(), Y()\n",
        "entry": "import provider\nprovider.X = None\n",
    })
    modules, exports, _derived = build_closed_world_context(paths, names)
    declaration = modules[1].body[-1]
    assert declaration.cond.value is False
    assert [stmt.targets[0].ident for stmt in declaration.body] == ["X"]
    kinds = {name: info["kind"] for name, info in exports["provider"].items()}
    assert (kinds["X"], kinds["Y"], kinds["use"]) == ("module_global", "class", "function")


def test_export_workers_lift_replaced_definitions_and_star_imports_again(tmp_path):
    """A worker sees its own modules only; the rest reaches it as files."""
    from pcc.frontends.python import pipeline_frontend_metadata_worker as worker
    from pcc.frontends.python.pipeline_closed_world import _read_global_writes_wire
    from pcc.frontends.python.pipeline_frontend_parallel import _replaced_by_other_modules

    sources = dict(REPLACING, third="from provider import *\nclass Box: pass\n")
    paths, names = _write_program(tmp_path, sources)
    results = []
    trees = {}

    def run(indices):
        from pcc.frontends.python import pipeline

        for index in indices:
            result = tmp_path / ("export_" + str(index) + ".tsv")
            manifest = {
                "result_path": str(result), "ir_dir": str(tmp_path), "ast_dir": str(tmp_path),
                "src_paths": paths, "module_names": names, "assigned_indices": [index],
            }
            assert worker.run_export_worker(
                manifest,
                worker_timing_enabled=lambda: False,
                build_closed_world_context=pipeline.build_closed_world_context,
                write_ast_wire=lambda path, module, at=index: trees.__setitem__(names[at], module),
                closed_world_reexport_edges=lambda *args: [],
                closed_world_module_dependencies=lambda *args: (),
                mark_function_object_exports=lambda *args, **kwargs: (),
                write_native_exports_wire=lambda *args, **kwargs: None,
                write_reexport_edges_wire=pipeline._write_reexport_edges_wire,
            ) == 0
            if str(result) not in results:
                results.append(str(result))

    def defined(name):
        return [stmt.name for stmt in trees[name].body if hasattr(stmt, "name")]

    run(range(3))
    assert defined("third") == ["__pcc_def1__Box"]
    replaced = _replaced_by_other_modules(results, [])
    assert replaced == {"provider": ["hook"]}
    worker.write_replaced_definitions(str(tmp_path), replaced)
    run([0])
    assert defined("provider") == ["__pcc_def1__hook", "other", "Box"]
    assert _replaced_by_other_modules(results, []) == {}
    edges = (tmp_path / "export_0.tsv").read_text().split("\t")[2].strip()
    assert _read_global_writes_wire(edges)[2] == {"provider": ["time", "other", "Box", "__bases__"]}
