"""How the command line of pcc1 finds and starts the tools of a package build.

It starts them itself: Windows has no shell of POSIX, and names a tool
``meson.exe`` or ``meson.cmd``.
"""
import json
import os
import sys

import pytest

from pcc.driver import cli_bootstrap as driver

WINDOWS = sys.platform == "win32"


def tool(directory, name, lines, status=0):
    """A program NAME that prints LINES and its arguments."""
    directory.mkdir(exist_ok=True)
    if WINDOWS:
        path = directory / (name + ".cmd")
        text = "@echo off\n" + "".join("echo " + line + "\n" for line in lines) + "echo %*\nexit /b " + str(status) + "\n"
    else:
        path = directory / name
        text = "#!/bin/sh\n" + "".join("echo '" + line + "'\n" for line in lines) + 'echo "$@"\nexit ' + str(status) + "\n"
    path.write_text(text)
    path.chmod(0o755)
    return path


def test_a_tool_is_found_with_its_version_or_reported_as_broken(tmp_path):
    works = tool(tmp_path / "bin", "cython", ["Cython version 3.1.2"])
    tool(tmp_path / "bin", "f2py", ["no"], status=3)
    paths = [str(tmp_path / "none"), str(tmp_path / "bin")]
    found = json.loads(driver._native_find_tool_json(["cython", "cython3"], paths))
    assert found["found"] and os.path.samefile(found["path"], works)
    assert found["probe_output"].splitlines() == ["Cython version 3.1.2", "-V"]
    broken = json.loads(driver._native_find_tool_json(["f2py"], paths))
    assert (broken["found"], broken["probe_ok"]) == (False, False)
    assert driver._native_find_tool_path(["ninja"], paths) is None


@pytest.mark.parametrize("built", (True, False))
def test_meson_and_ninja_run_without_a_shell(tmp_path, monkeypatch, built):
    source = tmp_path / "a source"
    source.mkdir()
    (source / "meson.build").write_text("project('p', 'c')\n")
    bin_dir = tmp_path / "bin"
    tool(bin_dir, "meson", ["configured"])
    tool(bin_dir, "ninja", ["built"], status=0 if built else 1)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("PCC_PACKAGE_BUILD_JOBS", "3")
    report = json.loads(driver._native_ensure_meson_build_outputs_json(str(source), "host"))
    setup, build = report["actions"]
    assert (setup["kind"], setup["status"]) == ("meson_setup", "passed")
    assert setup["output_tail"].splitlines()[0] == "configured" and "a source" in setup["output_tail"]
    assert (build["kind"], build["status"]) == ("meson_build", "passed" if built else "failed")
    assert build["output_tail"].splitlines()[0] == "built" and build["output_tail"].rstrip().endswith("-j 3")
