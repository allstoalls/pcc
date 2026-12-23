"""Same-original virtual-function execution and C++17 reference obligations."""

import pytest

from tests.cpp.sizeof_execution import execute_row_pair
from tests.cpp.test_cpp_constructor_direct_list_execution import syntax_reference
from tests.cpp.test_cpp_virtual_functions import DEFERRED, INVALID, PROGRAMS


@pytest.mark.integration
@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_virtual_functions_match_cpp17(name, units, tmp_path, monkeypatch):
    execute_row_pair(tmp_path, monkeypatch, units)


@pytest.mark.integration
@pytest.mark.parametrize('name,source,code', INVALID, ids=[row[0] for row in INVALID])
def test_invalid_virtual_functions_fail_reference(name, source, code, tmp_path):
    # Clang diagnoses duplicate decl-specifiers as warnings even under
    # -pedantic-errors. Strengthen only these ill-formed originals, and
    # require the semantic diagnostic rather than any nonzero driver exit.
    duplicate = name.startswith("duplicate-")
    result = syntax_reference(tmp_path, name, source,
                              extra_options=("-Werror",) if duplicate else ())
    assert result.returncode != 0
    if duplicate:
        diagnostic = result.stderr.lower()
        assert b"duplicate" in diagnostic and b"virtual" in diagnostic, result.stderr


@pytest.mark.integration
@pytest.mark.parametrize('name,source', DEFERRED, ids=[row[0] for row in DEFERRED])
def test_deferred_virtual_functions_remain_valid_cpp17(name, source, tmp_path):
    result = syntax_reference(tmp_path, name, source)
    assert result.returncode == 0, result.stderr
