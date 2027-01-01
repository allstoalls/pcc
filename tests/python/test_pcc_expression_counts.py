from copy import deepcopy

import pytest

from scripts import pcc_expression_counts as counts


def test_count_verdict_ignores_warmup_and_rejects_missing_evidence():
    samples = []
    for index in range(-1, 5):
        order = counts.trials.order("expression", index)
        values = {arm: dict.fromkeys(("1", "4", "16"), 100) for arm in order}
        values["trial"]["16"] = 1000 if index == -1 else 80
        values["control"]["4"] = 130
        samples.append(dict(order=order, counts=values))
    result = counts.summarize(samples, 5)
    assert result["16"]["wins"] == 5 and result["16"]["verdict"] == "gain"
    assert result["4"]["verdict"] == result["1"]["verdict"] == "inconclusive"
    with pytest.raises(ValueError, match="five pairs"):
        counts.summarize(samples[:-1], 5)
    broken = deepcopy(samples)
    broken[3]["order"].reverse()
    with pytest.raises(ValueError, match="reordered"):
        counts.summarize(broken, 5)
    samples[1]["counts"]["control"]["1"] = True
    with pytest.raises(ValueError, match="invalid instruction counts"):
        counts.summarize(samples, 5)
