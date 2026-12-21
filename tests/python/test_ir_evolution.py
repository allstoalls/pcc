"""A future pass is visible to developers without entering the compiler."""

import pytest

from tests import ir_evolution as evolution


@pytest.mark.parametrize(
    "case", [case for case in evolution.CASES if case.adapter is not None],
    ids=lambda case: case.name,
)
def test_bound_cases_execute(case):
    case.check(case.adapter)


def test_missing_and_incorrect_implementations_cannot_report_success(monkeypatch, capsys):
    # Use an isolated inventory so implementing a pending case never requires
    # weakening this negative control.
    missing = evolution.Case("missing", evolution._text_dce)
    identity = evolution.Case("identity", evolution._text_dce, lambda text: text)
    monkeypatch.setattr(evolution, "CASES", (missing, identity))
    assert evolution.main(["missing"]) == 2
    assert capsys.readouterr().out.split()[:2] == ["PENDING", "missing"]
    assert evolution.main([]) == 1
    output = capsys.readouterr().out
    assert "FAIL identity" in output and "PASS" not in output


def test_unoptimized_indexed_records_fail_the_elimination_check():
    with pytest.raises(AssertionError, match="binop"):
        evolution._indexed_dce(evolution.ir.Module.direct_indexed_module)


def test_contract_inventory_is_unambiguous():
    names = [case.name for case in evolution.CASES]
    assert len(names) == len(set(names))
    for index, case in enumerate(evolution.CASES):
        assert set(case.requires).issubset(names[:index]), case.name
        assert case.adapter is not None or case.owner, case.name
    with pytest.raises(SystemExit) as error:
        evolution.main(["typo"])
    assert error.value.code == 2


def test_ready_work_requires_passing_dependencies(monkeypatch, capsys):
    baseline = evolution.Case("baseline", evolution._scalar_effects, evolution.permits)
    first = evolution.Case("first", evolution._effects, owner="a", requires=("baseline",))
    later = evolution.Case("later", evolution._indexed_dce, owner="b", requires=("first",))
    monkeypatch.setattr(evolution, "CASES", (baseline, first, later))
    assert evolution.main(["--next"]) == 0
    assert capsys.readouterr().out.splitlines() == ["PASS baseline", "READY first a"]
    broken = evolution.Case("baseline", evolution._text_dce, lambda text: text)
    monkeypatch.setattr(evolution, "CASES", (broken, first, later))
    assert evolution.main(["--next"]) == 1
    assert "READY" not in capsys.readouterr().out
