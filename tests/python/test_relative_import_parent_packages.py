"""``from .sub.deep import x`` runs ``sub/__init__.py`` before ``sub/deep.py``.

The closure admitted the leaf and not the packages between the dots and the
leaf, so a compiled program skipped their initializers without a diagnostic
and later had no ``sub`` attribute on the enclosing package. The absolute
spelling already admitted every parent.
"""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.frontends.python import pipeline_dependency_closure as closure
from tests.runtime_build_cache import cached_pcc_python_runtime

REPO = Path(__file__).resolve().parents[2]

PROGRAM = {
    "main.py": (
        "import pk.user\n"
        "import pk.lazy\n"
        "print('main body')\n"
        "print(pk.lazy.go())\n"
        "print(pk.user.VALUE, pk.sub.NAME, pk.sub.deep.VALUE)\n"
    ),
    "pk/__init__.py": "print('pk init')\n",
    "pk/user.py": "print('user init')\nfrom .sub.deep import VALUE\n",
    "pk/lazy.py": (
        "def go():\n"
        "    from .other.mid.leaf import work\n"
        "    return work()\n"
    ),
    "pk/sub/__init__.py": "print('sub init')\nNAME = 'sub'\n",
    "pk/sub/deep.py": "print('deep init')\nfrom ..up.one import ONE\nVALUE = 4 + ONE\n",
    "pk/up/__init__.py": "print('up init')\n",
    "pk/up/one.py": "print('one init')\nONE = 1\n",
    # A parent that imports its own child, which imports the parent back.
    "pk/other/__init__.py": "print('other init')\nfrom . import mid\nSEEN = mid.TAG\n",
    "pk/other/mid/__init__.py": "print('mid init')\nTAG = 7\n",
    "pk/other/mid/leaf.py": (
        "print('leaf init')\n"
        "from .. import mid\n"
        "def work():\n"
        "    return mid.TAG\n"
    ),
}


def _write(root: Path, sources: dict[str, str]) -> None:
    for name, source in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")


def _targets(root: Path, name: str) -> list[str]:
    path = root / (name.replace(".", "/") + ".py")
    return [target for _src, target in closure._package_import_targets(
        str(path), name, root_dir=str(root),
    )]


def test_each_package_between_the_dots_and_the_leaf_precedes_it(tmp_path):
    _write(tmp_path, PROGRAM)
    assert _targets(tmp_path, "pk.user") == ["pk.sub", "pk.sub.deep"]
    assert _targets(tmp_path, "pk.lazy") == [
        "pk.other", "pk.other.mid", "pk.other.mid.leaf",
    ]


def test_an_upward_import_names_the_parents_below_its_base(tmp_path):
    _write(tmp_path, PROGRAM)
    # ``pk`` and ``pk.sub`` hold the importer, so they are not named again.
    assert _targets(tmp_path, "pk.sub.deep") == ["pk.up", "pk.up.one"]


def test_a_namespace_package_has_no_initializer_to_admit(tmp_path):
    _write(tmp_path, {
        "pk/__init__.py": "",
        "pk/user.py": "from .space.inner.leaf import VALUE\n",
        "pk/space/inner/__init__.py": "",
        "pk/space/inner/leaf.py": "VALUE = 1\n",
    })
    assert _targets(tmp_path, "pk.user") == ["pk.space.inner", "pk.space.inner.leaf"]


def test_the_relative_spelling_admits_what_the_absolute_one_does(tmp_path):
    modules = {}
    for name, line in (("dots", "from .sub.deep import V\n"), ("full", "from pk.sub.deep import V\n")):
        root = tmp_path / name
        _write(root, {
            "main.py": "import pk.user\n",
            "pk/__init__.py": "",
            "pk/user.py": line,
            "pk/sub/__init__.py": "",
            "pk/sub/deep.py": "V = 1\n",
        })
        modules[name] = closure._collect_relative_module_closure(
            str(root / "main.py"), recurse_same_package_absolute=True,
        )[1]
    assert modules["dots"] == modules["full"]
    assert "pk.sub" in modules["dots"]


@pytest.mark.parametrize("multi", [False, True])
def test_parents_initialize_before_the_leaf(tmp_path, multi):
    _write(tmp_path, PROGRAM)
    entry = str(tmp_path / "main.py")
    if multi:
        sources, modules = closure._collect_multi_source_relative_closure([entry], ["main"])
    else:
        sources, modules = closure._collect_relative_module_closure(
            entry, recurse_same_package_absolute=True,
        )
    order = closure._order_module_inits(sources, modules, "main")
    assert order.index("pk.sub") < order.index("pk.sub.deep") < order.index("pk.user")
    assert order.index("pk.up") < order.index("pk.up.one")


def test_a_compiled_program_runs_the_initializers_cpython_runs(tmp_path):
    _write(tmp_path, PROGRAM)
    expected = subprocess.run(
        [sys.executable, "main.py"], cwd=tmp_path, capture_output=True, text=True, timeout=30,
    )
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.splitlines()[:4] == ["pk init", "user init", "sub init", "deep init"]

    env = dict(os.environ)
    env["PCC_RUNTIME_ARCHIVE"] = str(cached_pcc_python_runtime() / "libpy_runtime_pcc_py.a")
    env["PYTHONPATH"] = str(REPO)
    program = tmp_path / "program"
    built = subprocess.run(
        [sys.executable, "-m", "pcc", "main.py", "-o", str(program)],
        cwd=tmp_path, capture_output=True, text=True, timeout=420, env=env,
    )
    assert built.returncode == 0, built.stdout + built.stderr
    result = subprocess.run(
        [str(program)], cwd=tmp_path, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == expected.stdout
