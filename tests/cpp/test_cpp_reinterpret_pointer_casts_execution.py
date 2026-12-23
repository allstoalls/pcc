"""Same-source owned/reference object-pointer reinterpretation; locally UNRUN."""

import pytest

from tests.cpp.sizeof_execution import execute_public_row_pair, execute_row_pair
from tests.cpp.test_cpp_constructor_direct_list_execution import syntax_reference
from tests.cpp.test_cpp_reinterpret_pointer_casts import DEFERRED, INVALID, PROGRAMS


@pytest.mark.integration
@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_reinterpret_pointer_originals_match_cpp17(name, units, tmp_path, monkeypatch):
    execute_row_pair(tmp_path, monkeypatch, units)


@pytest.mark.integration
@pytest.mark.parametrize('opt', (0, 2))
@pytest.mark.pcc_gate(platforms=("linux",), machines=("x86_64", "amd64"))
def test_public_reinterpret_pointer_casts_at_both_optimization_levels(opt, tmp_path, monkeypatch):
    source = ('int main(){char a[1]={42};const char*p=a;'
              'const unsigned char*q=reinterpret_cast<const unsigned char*>(p);return *q;}')
    execute_public_row_pair(source, opt, tmp_path, monkeypatch)


@pytest.mark.integration
@pytest.mark.parametrize('name,source,code', INVALID, ids=[row[0] for row in INVALID])
def test_invalid_reinterpret_pointer_originals_fail_reference(name, source, code, tmp_path):
    assert syntax_reference(tmp_path, name, source).returncode != 0


@pytest.mark.integration
@pytest.mark.parametrize('name,source,code', DEFERRED, ids=[row[0] for row in DEFERRED])
def test_deferred_reinterpret_pointer_originals_remain_valid_cpp17(name, source, code, tmp_path):
    result = syntax_reference(tmp_path, name, source)
    assert result.returncode == 0, result.stderr
