"""Same-original native-emitted/reference local-pointer obligations, UNRUN.

Host pcc0 builds native executables. These are not native pcc1 frontend,
allocation runtime, complete TinyXML2 or bootstrap fixed-point claims.
"""

import pytest

from tests.cpp.sizeof_execution import execute_row_pair
from tests.cpp.test_cpp_constructor_direct_list_execution import syntax_reference
from tests.cpp.test_cpp_template_local_pointers import GAPS, INVALID, PROGRAMS


@pytest.mark.integration
@pytest.mark.parametrize('name,units', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_template_local_pointer_originals_match_cpp17(name, units, tmp_path, monkeypatch):
    execute_row_pair(tmp_path, monkeypatch, units)
    if name == "volatile-local":
        # Merely returning the expected value could hide elimination of a
        # volatile access to the original member-local scalar.
        ir = (tmp_path / "owned-0.ll").read_text()
        assert (ir.count("store volatile i32"), ir.count("load volatile i32")) == (1, 1)
    elif name in ("function-template-pointer-local", "function-template-cv-local"):
        ir = (tmp_path / "owned-0.ll").read_text()
        assert "store volatile" not in ir and "load volatile" not in ir


@pytest.mark.integration
@pytest.mark.parametrize('name,source,code', INVALID, ids=[row[0] for row in INVALID])
def test_invalid_template_local_pointer_originals_fail_reference(name, source, code, tmp_path):
    # Every negative includes a concrete instantiation, rather than treating
    # acceptance of an uninstantiated dependent primary as reference failure.
    assert syntax_reference(tmp_path, name, source).returncode != 0


# An empty ledger has no reference obligation: pytest's empty parametrize
# would create a skipped [NOTSET] item with no observed call. Keep every
# actual nonempty gap as an independently named, strict reference check.
if GAPS:
    @pytest.mark.integration
    @pytest.mark.parametrize('name,source,code', GAPS, ids=[row[0] for row in GAPS])
    def test_remaining_template_local_pointer_gaps_are_cpp17_valid(name, source, code, tmp_path):
        result = syntax_reference(tmp_path, name, source)
        assert result.returncode == 0, result.stderr
