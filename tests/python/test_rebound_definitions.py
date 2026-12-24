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
])
def test_program_matches_cpython(program, provider, tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    for module in (program, provider):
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
    assert lower_rebound_definitions(module, ()) is module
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
    module = lower_rebound_definitions(parse_and_lift(text, "t.py", "t"), found)
    assert [stmt.name for stmt in module.body if hasattr(stmt, "name")] == ["__pcc_def1__X", "other"]
