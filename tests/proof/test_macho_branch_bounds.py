"""Check the linker's actual section bounds and the asymmetric BRANCH26 limits."""
import ast
import inspect
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.backend import macho_exec as link
from pcc.proof.session import CheckError, Session

PROOF = Path(__file__).resolve().parents[2] / "pcc/proof/macho_branch_bounds.py"


def _bound_source():
    tree = ast.parse(PROOF.read_text())
    declarations = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    loop, = [node for node in ast.parse(inspect.getsource(link._branch_bounds)).body[0].body
             if isinstance(node, ast.For)]
    assert ast.unparse(loop.target) == "(origin, target, count)"
    start, first, lower, upper = loop.body
    assert ast.unparse(start) == "start, end = bounds[origin]"
    assert ast.unparse(first) == "first, last = bounds[target]"
    for branch, key, name in ((lower, "lower", "guaranteed"), (upper, "upper", "possible")):
        assert not branch.orelse and ast.unparse(branch.body) == f"{key} += count"
        definition, = declarations[name].body
        assert ast.unparse(branch.test) == ast.unparse(definition.value)
        definition.value = branch.test
    placement = ast.parse(inspect.getsource(link._place_reachable_text)).body[0]
    accept = placement.body[-2]
    assert ast.unparse(accept.test) == (
        "stop == end and maximum < minimum and _islands_cover(placed, _BRANCH_REACH)")
    assert ast.unparse(accept.body) == "return (placed, stop)"
    assert ast.unparse(placement.body[-1]) == "return _place_text(code, stubs, islands, start)"
    return ast.unparse(tree)


def test_actual_bounds_check_and_export_an_independent_certificate(tmp_path):
    source = _bound_source()
    Session()._check_source(str(PROOF), "pcc.proof.macho_branch_bounds", source)
    certificate = tmp_path / "reach.cert"
    for command in (["-m", "pcc.proof", "export", str(certificate), str(PROOF)],
                    ["-m", "pcc.proof.recheck", str(certificate)]):
        child = subprocess.run([sys.executable, *command], cwd=PROOF.parents[2],
                               capture_output=True, timeout=50)
        assert child.returncode == 0, child.stdout + child.stderr
    assert certificate.stat().st_size


@pytest.mark.parametrize("old,new", [
    ("end + reach <= first or", "start + reach <= first or"),
    ("or last + reach < start", "or last + reach <= start"),
    ("start + reach <= last or", "start + reach < last or"),
    ("or first + reach < end", "or last + reach < end"),
    ("maximum < minimum, True", "maximum <= minimum, True"),
    ("last_slot < through + reach, True", "last_slot <= through + reach, True"),
])
def test_losing_an_endpoint_or_accepting_a_tie_breaks_the_proof(old, new):
    source = _bound_source()
    assert source.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source(str(PROOF), "pcc.proof.macho_branch_bounds", source.replace(old, new))


def test_proved_distance_relation_matches_the_instruction_encoding():
    from pcc.proof.macho_branch_bounds import distant

    reach = link._BRANCH_REACH
    assert reach == 1 << 27
    site = 2 * reach
    for delta in (-reach - 4, -reach, -reach + 4, 0, reach - 4, reach, reach + 4):
        if distant(site, site + delta, reach):
            with pytest.raises(link.LinkError, match="out of range"):
                link._branch26(0x94000000, delta)
        else:
            word = link._branch26(0x94000000, delta)
            signed = ((word & 0x03FFFFFF) ^ (1 << 25)) - (1 << 25)
            assert signed * 4 == delta
