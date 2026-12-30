"""Run unchanged Python programs with the installed pcc1 in the python3 role.

These are differential checks inside Level 3. The full product still requires
the entire published surface, both targets and separate release evidence.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import sysconfig

import pytest

from pcc.frontends.python.pipeline_targets import host_target_triple
from scripts.ci_native_wheel_gate import _isolated_environment
from scripts.qualification.cpython_replacement.workloads import ORACLE_BASELINE, TARGETS
from tests.integration.test_pcc1_hostless_distribution import (
    _assert_replacement_linkage,
    _guarded_hostless_env,
    installed_distribution,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.pcc_gate(
        unavailable="outside the replacement matrix" if host_target_triple() not in TARGETS else None,
        probe="pcc1",
    ),
]

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "native"
PROGRAMS = (
    "frozendict_objects",
    "library_pathlib",
    "library_pydecimal",
    "library_importlib",  # Namespace packages and a custom meta path finder.
    "library_importlib_metadata",  # Resource files and entry points.
)


@pytest.fixture(scope="module")
def installed_role(installed_distribution):
    root, venv, compiler = installed_distribution
    # Keep the acquisition venv's bin directory (including CPython) out of
    # the execution prefix. Use the installed executable and package as-is.
    role = root / "role"
    launcher = role / "bin" / "python3"
    launcher.parent.mkdir(parents=True)
    launcher.hardlink_to(compiler)
    (role / "lib").symlink_to(venv / "lib", target_is_directory=True)
    _assert_replacement_linkage(launcher, host_target_triple())
    return launcher


def _run_python3(launcher, work, args):
    env, log = _guarded_hostless_env(work, launcher.parent.parent)
    env["PATH"] = os.pathsep.join((str(launcher.parent), str(work / "host-command-guard")))
    cache = work / "run-cache"
    env["PCC_PY_RUN_CACHE_DIR"] = str(cache)
    assert shutil.which("python3", path=env["PATH"]) == str(launcher)
    result = subprocess.run(
        ["python3", *args], cwd=work, env=env, capture_output=True, timeout=900,
    )
    assert not log.exists(), log.read_text(encoding="utf-8")
    assert result.returncode == 0, result.stdout + result.stderr
    images = [path for path in cache.rglob("*") if path.is_file()]
    assert len(images) == 1 and not images[0].is_symlink(), images
    _assert_replacement_linkage(images[0], host_target_triple())
    return result


def _reference(script):
    assert sys.implementation.name == "cpython"
    assert "CPython " + ".".join(map(str, sys.version_info[:3])) == ORACLE_BASELINE
    assert not sysconfig.get_config_var("Py_GIL_DISABLED")
    result = subprocess.run(
        [sys.executable, "-B", "-S", str(script)],
        cwd=script.parent,
        env=_isolated_environment(dict(os.environ)),
        capture_output=True,
        timeout=60,
    )
    assert result.returncode == 0 and result.stdout, result.stdout + result.stderr
    return result


def test_installed_python3_reports_the_language_and_implementation(
    installed_role, installed_distribution, tmp_path,
):
    from pcc.driver.python_target import PYTHON_RUNTIME_VERSION, PYTHON_TARGET_FULL_VERSION

    import tomllib

    assert "CPython " + PYTHON_TARGET_FULL_VERSION == ORACLE_BASELINE

    env, log = _guarded_hostless_env(tmp_path, installed_role.parent.parent)
    env["PATH"] = os.pathsep.join((str(installed_role.parent), str(tmp_path / "host-command-guard")))
    _, _, compiler = installed_distribution
    project = Path(__file__).resolve().parents[2] / "pyproject.toml"
    version = tomllib.loads(project.read_text())["project"]["version"]
    result = subprocess.run([str(compiler), "-V"], cwd=tmp_path, env=env,
                            capture_output=True, text=True, timeout=20)
    assert (result.returncode, result.stdout, result.stderr) == (0, "pcc " + version + "\n", "")
    for args in (["-V"], ["--version"], ["-VV"]):
        result = subprocess.run(["python3", *args], cwd=tmp_path, env=env,
                                capture_output=True, text=True, timeout=20)
        expected = "Python " + (PYTHON_RUNTIME_VERSION if args == ["-VV"] else PYTHON_TARGET_FULL_VERSION)
        assert (result.returncode, result.stdout, result.stderr) == (0, expected + "\n", "")
    assert not log.exists(), log.read_text(encoding="utf-8")


def test_installed_python3_preserves_the_launcher_and_arguments(installed_role, tmp_path):
    script = tmp_path / "script directory" / "entry.py"
    script.parent.mkdir()
    script.write_text(
        "import sys\n"
        "print(sys.implementation.name)\n"
        "print(sys.executable)\n"
        "print(sys.argv[0])\n"
        "print(sys.argv[1:])\n"
        "print(sys.path[0])\n",
        encoding="utf-8",
    )
    result = _run_python3(installed_role, tmp_path, [str(script), "a b", "--", "tail"])
    assert result.stdout.decode().splitlines() == [
        "pcc", str(installed_role), str(script), "['a b', '--', 'tail']", str(script.parent.resolve())
    ]
    assert not result.stderr


@pytest.mark.parametrize("name", PROGRAMS)
def test_installed_python3_matches_cpython(installed_role, tmp_path, name):
    script = tmp_path / (name + "_program.py")
    program = (FIXTURES / (name + ".py")).read_text(encoding="utf-8")
    if name == "library_pydecimal" and importlib.util.find_spec("_decimal") is None:
        program = program.replace("for module in (p, d):", "for module in (p,):")  # d is p in this CPython
    script.write_text(program, encoding="utf-8")
    reference = _reference(script)
    result = _run_python3(installed_role, tmp_path, [str(script)])
    assert (result.stdout, result.stderr) == (reference.stdout, reference.stderr)
