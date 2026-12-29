"""The M7 winner alone feeds the next round. See docs/design/pcc-self-optimization.md."""
import copy

import pytest

from scripts import pcc_optimization_feedback as feedback


def test_only_strict_winners_generate_the_next_round_and_replay_rederives_them():
    visited = []

    def visit(state):
        visited.append(state)
        return feedback.Trial(abs(2 - state), {"next": state + 1}, f"artifact {state}")

    def propose(state, evidence):
        yield state
        yield state - 1
        yield evidence["next"]

    def run(**kw):
        return feedback.search({"objective": "distance"}, 0, visit, propose, rounds=4, **kw)

    report, output = run()
    assert visited == [0, -1, 1, 2, 3]
    assert output == "artifact 2"
    assert [r["parent"] for r in report["history"]] == [0, 2, 3]
    assert report["stop"] == "no_improvement"
    visited.clear()
    assert run(replay=report) == (report, output)
    assert visited == [0, -1, 1, 2, 3]
    for key in ("policy", "evidence", "cost"):
        damaged = copy.deepcopy(report)
        damaged["trials"][1][key] = 99
        with pytest.raises(ValueError, match="evidence"):
            run(replay=damaged)
        assert 99 not in visited
    visited.clear()
    with pytest.raises(ValueError, match="identity"):
        run(replay=dict(report, inputs={}))
    assert not visited


def test_finite_search_keeps_the_incumbent_on_a_tie():
    def run(cost, proposals, rounds=1):
        return feedback.search({}, 3, lambda p: feedback.Trial(cost(p), {}, p),
                               lambda p, _: proposals(p), rounds=rounds)

    report, result = run(lambda p: 10, lambda p: [0, 1])
    assert result == 3 and report["stop"] == "no_improvement"
    report, result = run(int, lambda p: [p])
    assert result == 3 and report["stop"] == "exhausted"
    report, result = run(int, lambda p: [p - 1])
    assert result == 2 and report["stop"] == "round_limit"
    for rounds in (False, 0, 1.0, feedback.MAX_ROUNDS + 1):
        with pytest.raises(ValueError, match="rounds"):
            run(int, lambda p: [], rounds)
    with pytest.raises(ValueError, match="too many proposals"):
        run(int, lambda p: range(feedback.MAX_TRIALS_PER_ROUND + 1))
    with pytest.raises(ValueError, match="cost"):
        run(lambda p: True, lambda p: [])
