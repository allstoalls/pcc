"""A script's modules may import one another inside a function.

The closure followed function-local imports of the entry script only. A local
module the entry imported could name another one in a function body, and the
compiled program raised ``ModuleNotFoundError`` when that function ran.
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
        "import helper\n"
        "print('main body')\n"
        "print(helper.add(3))\n"
        "print(helper.add(4))\n"
        "print(helper.twice(5))\n"
        "print(helper.optional())\n"
        "print(helper.Box().label())\n"
    ),
    "helper.py": (
        "print('helper init')\n"
        "def add(x: int) -> int:\n"
        "    from first import work\n"
        "    return work(x)\n"
        "def twice(x):\n"
        "    import second\n"
        "    return second.twice(x)\n"
        "def optional():\n"
        "    try:\n"
        "        import not_there\n"
        "    except ImportError as error:\n"
        "        return 'missing: ' + str(error)\n"
        "    return 'found'\n"
        "class Box:\n"
        "    def label(self):\n"
        "        from box.lazy import label\n"
        "        return label()\n"
    ),
    "first.py": "print('first init')\ndef work(x: int) -> int:\n    return x + 1\n",
    "second.py": (
        "print('second init')\n"
        "def twice(x):\n"
        "    import json\n"
        "    return json.dumps([x, x])\n"
    ),
    "box/__init__.py": "print('box init')\n",
    "box/lazy.py": "def label():\n    from .deep import NAME\n    return NAME\n",
    "box/deep.py": "print('deep init')\nNAME = 'deep'\n",
}


def _write(root: Path, sources: dict[str, str]) -> None:
    for name, source in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")


def _single(entry: Path) -> list[str]:
    return closure._collect_relative_module_closure(
        str(entry), recurse_same_package_absolute=True,
    )[1]


def _multi(entry: Path) -> list[str]:
    return closure._collect_multi_source_relative_closure([str(entry)], [entry.stem])[1]


@pytest.fixture(params=["library call", "command line"])
def site(request, tmp_path, monkeypatch):
    """The command line adds the script's directory to the package sites."""
    installed = tmp_path / "site"
    roots = [str(installed)]
    if request.param == "command line":
        roots.append(str(tmp_path))
    monkeypatch.setenv("PCC_PACKAGE_SITE", os.pathsep.join(roots))
    installed.mkdir()
    return installed


@pytest.mark.parametrize("collect", [_single, _multi])
def test_the_closure_follows_function_imports_between_local_modules(tmp_path, site, collect):
    _write(tmp_path, PROGRAM)
    modules = collect(tmp_path / "main.py")
    assert sorted(modules) == [
        "box", "box.deep", "box.lazy", "first", "helper", "main", "second",
    ]


@pytest.mark.parametrize("collect", [_single, _multi])
def test_an_installed_package_keeps_its_function_imports_out(tmp_path, site, collect):
    _write(site, {
        "vendor/__init__.py": "def late():\n    import vendor.optional\n    import local\n",
        "vendor/optional.py": "VALUE = 1\n",
    })
    _write(tmp_path, {
        "main.py": "import vendor\n",
        "local.py": "VALUE = 2\n",
    })
    modules = collect(tmp_path / "main.py")
    assert "vendor" in modules
    assert "vendor.optional" not in modules
    assert "local" not in modules


@pytest.mark.parametrize("collect", [_single, _multi])
def test_a_package_installed_beside_the_script_keeps_its_boundary(tmp_path, monkeypatch, collect):
    monkeypatch.setenv("PCC_PACKAGE_SITE", str(tmp_path))
    _write(tmp_path, {
        "main.py": "import helper\nimport vendor\n",
        "helper.py": "def late():\n    import local\n",
        "local.py": "VALUE = 1\n",
        "vendor/pcc-package.json": "{}\n",
        "vendor/__init__.py": "def late():\n    import vendor.optional\n",
        "vendor/optional.py": "VALUE = 2\n",
    })
    assert sorted(collect(tmp_path / "main.py")) == ["helper", "local", "main", "vendor"]


@pytest.mark.parametrize("collect", [_single, _multi])
def test_a_local_module_does_not_pull_in_an_installed_package(tmp_path, site, collect):
    _write(site, {"vendor/__init__.py": "VALUE = 1\n"})
    _write(tmp_path, {
        "main.py": "import helper\n",
        "helper.py": "def late():\n    import vendor\n    import pcc.driver\n    import json\n",
    })
    assert sorted(collect(tmp_path / "main.py")) == ["helper", "main"]


def test_function_imports_run_when_the_function_does(tmp_path):
    _write(tmp_path, PROGRAM)
    expected = subprocess.run(
        [sys.executable, "main.py"], cwd=tmp_path, capture_output=True, text=True, timeout=30,
    )
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.splitlines()[:3] == ["helper init", "main body", "first init"]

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
