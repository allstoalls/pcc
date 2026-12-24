"""``import __future__`` binds CPython's __future__ module in a native program.

``from __future__ import feature`` stays a compiler directive. Cython's
Compiler/Future.py reads the feature objects through ``import __future__``.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.pipeline_dependency_closure import (
    _source_absolute_imports_for_discovery,
)

ROOT = Path(__file__).resolve().parents[2]


def test_only_a_plain_import_discovers_the_future_module():
    directive = "from __future__ import annotations\nimport os\n"
    assert "__future__" not in _source_absolute_imports_for_discovery(directive)
    plain = "from __future__ import annotations\n\ndef f():\n    import __future__\n"
    assert "__future__" in _source_absolute_imports_for_discovery(plain)


def test_owned_future_module_is_cpython_text():
    owned = (ROOT / "pcc/stdlib/__future__.py").read_bytes()
    import __future__ as host_future

    # CPython for Windows installs its modules with \r\n.
    assert owned == Path(host_future.__file__).read_bytes().replace(b"\r\n", b"\n")


_PROGRAM = '''\
from __future__ import annotations
import __future__
import __future__ as future_module


def feature(name):
    import __future__
    return getattr(__future__, name, object())


print(future_module is __future__)
print(__future__.all_feature_names)
print(__future__.annotations)
print(feature("print_function") is __future__.print_function)
print(feature("no_such_feature") is feature("no_such_feature"))
print(__future__.division.getOptionalRelease(), __future__.division.getMandatoryRelease())
print(__future__.annotations.compiler_flag == __future__.CO_FUTURE_ANNOTATIONS)
print(type(__future__.generator_stop).__name__, sorted(__future__.__all__)[:3])
'''


@pytest.mark.integration
@pytest.mark.parametrize("jobs", ["1", "2"])
def test_native_future_module_matches_cpython(tmp_path, jobs):
    source = tmp_path / "future_probe.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    executable = tmp_path / "future_probe"
    env = os.environ.copy()
    env.pop("PCC_RUNTIME_CC", None)
    env["PCC_PY_FRONTEND_JOBS"] = jobs
    build = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", str(source), "-o", str(executable)],
        cwd=ROOT, text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    actual = subprocess.run(
        [str(executable)], text=True, capture_output=True, timeout=120,
        env={"PATH": str(tmp_path / "no-host-python")},
    )
    expected = subprocess.run(
        [sys.executable, str(source)], text=True, capture_output=True, timeout=120,
    )
    assert expected.returncode == 0, expected.stderr
    assert actual.returncode == 0, actual.stdout + actual.stderr
    assert actual.stdout == expected.stdout
