"""Run a program with CPython and as the executable that pcc makes of it."""
import os
import subprocess
import sys


def run_with_cpython(tmp_path, files, environment=None):
    """The program ``main.py`` among ``files``, a dict of names and texts, run by CPython."""
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return subprocess.run([sys.executable, "-B", "main.py"], cwd=tmp_path, env={**os.environ, **(environment or {})},
                          capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)


def run(tmp_path, files, compiler, archive):
    """What the program ``main.py`` among ``files`` prints as an executable of pcc."""
    for name, text in files.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    binary = tmp_path / "main"
    compiler(str(tmp_path / "main.py"), str(binary), backend="self", runtime_archive=str(archive))
    ran = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                         stdin=subprocess.DEVNULL)
    assert (ran.returncode, ran.stderr) == (0, "")
    return ran.stdout


def assert_same_as_cpython(tmp_path, files, compiler, archive, environment=None):
    """Both print the same and end with the same status; returns what they printed."""
    expected = run_with_cpython(tmp_path, files, environment)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "main"
    compiler(str(tmp_path / "main.py"), str(binary), backend="self", runtime_archive=str(archive))
    ran = subprocess.run([str(binary)], cwd=tmp_path, env={**os.environ, **(environment or {})},
                         capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)
    return ran.stdout
