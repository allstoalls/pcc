"""NumPy's build-time code generators run natively and write CPython's output.

NumPy's build runs Python scripts before it compiles any C:
process_src_template.py expands the .c.src and .h.src templates, tempita.py the
.pyx.in Cython templates, generate_umath.py and generate_umath_doc.py write the
ufunc tables, generate_numpy_api.py and generate_ufunc_api.py the C API tables,
and verify_c_api_version.py checks the recorded API hash. Each script compiled
with pcc's self backend, by host pcc0 and by a native pcc1 (PCC_CURRENT_PCC1),
writes, byte for byte, the files and messages that CPython writes from the same
NumPy 2.4.4 sources.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
_NUMPY = _ROOT / "projects" / "numpy-2.4.4" / "numpy"
_GENERATORS = _NUMPY / "_core" / "code_generators"
_TEMPLATES = sorted(path.relative_to(_NUMPY) for path in _NUMPY.rglob("*.src"))


def _runs(name, out):
    """The script and the argument lists of its runs, writing into ``out``."""
    if name == "generate_umath":
        return _GENERATORS / "generate_umath.py", [["-o", str(out / "__umath_generated.c")]]
    if name == "generate_umath_doc":
        return _GENERATORS / "generate_umath_doc.py", [["-o", str(out / "_umath_doc_generated.h")]]
    if name == "generate_numpy_api":
        return _GENERATORS / "generate_numpy_api.py", [["-o", str(out), "--ignore", "unused"]]
    if name == "generate_ufunc_api":
        return _GENERATORS / "generate_ufunc_api.py", [["-o", str(out)]]
    if name == "verify_c_api_version":
        # The recorded version, an older one whose hash differs, and no number.
        return _GENERATORS / "verify_c_api_version.py", [
            ["--api-version", "0x00000015"], ["--api-version", "0x00000014"],
            ["--api-version", "zz"],
        ]
    if name == "process_src_template":
        return _NUMPY / "_build_utils" / "process_src_template.py", [
            [str(_NUMPY / template), "-o", str(out / template.name[:-len(".src")])]
            for template in _TEMPLATES
        ]
    assert name == "tempita"
    return _NUMPY / "_build_utils" / "tempita.py", [
        [str(_NUMPY / "random" / (stem + ".in")), "-o", str(out / stem)]
        for stem in ("_bounded_integers.pyx", "_bounded_integers.pxd")
    ]


def _outcome(command, runs, out):
    """Each run's exit status, output and last error line, then the files."""
    out.mkdir()
    results = []
    for arguments in runs:
        ran = subprocess.run(
            command + arguments, capture_output=True, text=True, timeout=300,
            cwd=out, env={**os.environ, "PATH": "/nonexistent"},
        )
        # A failing run's traceback names the compiled program's frames;
        # the exception line is the message both report.
        error = ran.stderr.splitlines()[-1:] if ran.returncode else ran.stderr
        results.append((ran.returncode, ran.stdout, error))
    files = {path.name: path.read_bytes() for path in sorted(out.iterdir())}
    return results, files


@pytest.mark.integration
@pytest.mark.parametrize("name", (
    "generate_umath", "generate_umath_doc", "generate_numpy_api", "generate_ufunc_api",
    "verify_c_api_version", "process_src_template", "tempita",
))
def test_numpy_code_generator_matches_cpython(tmp_path, name, python_program_compiler,
                                              pcc_runtime_archive):
    script, runs = _runs(name, tmp_path / "cpython")
    expected = _outcome([sys.executable, "-E", "-s", str(script)], runs, tmp_path / "cpython")
    assert expected[1] or name == "verify_c_api_version", "CPython wrote no files"
    binary = tmp_path / (name + ".out")
    python_program_compiler(str(script), str(binary), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    _script, runs = _runs(name, tmp_path / "native")
    native = _outcome([str(binary)], runs, tmp_path / "native")
    assert native[0] == expected[0]
    assert sorted(native[1]) == sorted(expected[1])
    for file_name, data in expected[1].items():
        assert native[1][file_name] == data, file_name
