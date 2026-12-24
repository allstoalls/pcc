"""Class bodies, bases and module scope behave as CPython's do."""
import subprocess
import sys
from pathlib import Path

import pytest

PROGRAMS = (
    "class_namespace_program.py", "class_bases_program.py", "module_scope_program.py",
    "class_slots_program.py", "class_annotations_program.py", "class_annotation_texts_program.py",
)


@pytest.mark.integration
@pytest.mark.parametrize("name", PROGRAMS)
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "program.py"
    source.write_text(Path(__file__).with_name(name).read_text(encoding="utf-8"), encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "program.bin"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)


@pytest.mark.integration
def test_a_module_without_a_reader_says_so(tmp_path, pcc_runtime_archive, python_program_compiler):
    # The lifter keeps a class's annotations only where the module's source
    # names something that reads them. Another read must not answer {}.
    source = tmp_path / "program.py"
    source.write_text(
        "class C:\n    x: int\n"
        "class D: pass\n"
        "name = '__anno' + 'tations__'\n"
        "print(getattr(D, name))\n"
        "try:\n    getattr(C, name)\n"
        "except NotImplementedError as error:\n    print(error)\n",
        encoding="utf-8",
    )
    binary = tmp_path / "program.bin"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout.splitlines()[0] == "{}"
    assert "annotations of this class were not compiled" in ran.stdout
