"""Bind the checked page estimate to the successful Mach sample path."""
import ast
import inspect
from pathlib import Path

import pytest

from pcc.proof import worker_headroom
from pcc.proof.session import CheckError, Session
from pcc.runtime.py import freestanding_darwin_posix as darwin


CLAIM = '''
from __future__ import annotations
from pcc.proof.worker_headroom import bounded, estimate
from pcc.proof.prelude import And, Eq
from pcc.proof.runtime import Nat


def both_limits(a: Nat, i: Nat, f: Nat, p: Nat) -> And[
    Eq[estimate(a, i, f, p) <= (a + i) * p, True],
    Eq[estimate(a, i, f, p) <= (a + f) * p, True]
]:
    return bounded(a, i, f, p)
'''


def check(body):
    proof = Path(worker_headroom.__file__)
    tree = ast.parse(proof.read_text())
    estimate, = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "estimate"]
    original = ast.unparse(estimate)
    estimate.body = body
    session = Session()
    session._check_source(str(proof), "pcc.proof.worker_headroom", ast.unparse(tree))
    session._check_source("<claim>", "headroom_claim", CLAIM)
    assert ast.unparse(estimate) == original


def test_estimate_respects_both_page_limits():
    fn = ast.parse(inspect.getsource(darwin._memory_headroom)).body[0]
    assert ast.unparse(fn.body[-4]) == (
        "if speculative > available or speculative > external:\n    return 0")
    assert ast.unparse(fn.body[-3]) == "file_pages: i64 = external - speculative"
    check(fn.body[-2:])
    # Counting all inactive pages, or all file pages, exceeds one of the
    # limits for some inputs. Both mutations must fail the actual proof.
    for ret in (fn.body[-2].body[0], fn.body[-1]):
        with pytest.raises(CheckError):
            check([ret])


def _charge_claim(regular, heavy, budget, minimum, first, second):
    return f'''
from __future__ import annotations
from pcc.proof.worker_headroom import large_worker_limit
from pcc.proof.prelude import And, Eq, Refl
from pcc.proof.runtime import Nat


def release_budget(other: Nat) -> And[
    Eq[{budget} < other + {heavy} + {heavy}, True],
    Eq[{budget} < other + {heavy} + {first} + {second}, True],
]:
    return large_worker_limit({regular}, {heavy}, {budget}, other, {minimum}, {first}, {second},
                              Refl(), Refl(), Refl(), Refl(), Refl())
'''


def test_large_worker_exclusion_uses_the_selected_charges(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from pcc.frontends.python import pipeline_frontend_parallel as parallel
    from pcc.frontends.python import pipeline_frontend_workers as workers

    monkeypatch.setattr(workers, "sys", SimpleNamespace(
        platform="darwin", implementation=SimpleNamespace(name="pcc"), executable="/pcc1"))
    for key in (workers.WORKER_TREE_BUDGET_ENV, "PCC_WORKER_TREE_STATE_PATH",
                "PCC_DEFER_FRONTEND_CODEGEN_PLAN"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(workers, "free_memory_bytes", lambda: 64 * 1024**3)
    source = tmp_path / "small.py"
    source.write_text("x = 1\n")
    (tmp_path / "module_0.json").write_text("{}")
    exports = tmp_path / "exports"
    exports.write_text("index")
    small, = parallel._packed_module_charges(
        ["/pcc1"], [str(source)], [[0]], str(tmp_path), str(exports),
    )
    for width in (3, 4):
        charges, capacity = workers.unguarded_codegen_reservations(2, 4, width)
        heavy, regular = charges[0], charges[2]
        assert charges == [heavy, heavy, regular, regular]
        assert small < regular
        for floor, left, right in ((regular, regular, regular), (small, small, small), (small, regular, small)):
            claim = _charge_claim(regular, heavy, capacity, floor, left, right)
            Session()._check_source("<reservation>", "reservation_claim", claim)
        # Either two equal halves, or one large job and two ordinary
        # slots, would fit. Neither policy has this certificate.
        half = regular // 2
        for bad, floor, left, right in (
            (capacity // 2, regular, regular, regular),
            (capacity - 2 * regular, regular, regular, regular),
            (heavy, half, half, half),
            (heavy, small, half, half),
        ):
            with pytest.raises(CheckError) as error:
                Session()._check_source("<too-light>", "reservation_claim",
                                        _charge_claim(regular, bad, capacity, floor, left, right))
            assert error.value.path == "<too-light>"
