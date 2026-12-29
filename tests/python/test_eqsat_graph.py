"""Search mechanics. A successful search alone never authorizes emission."""

import pytest

from pcc.ir.eqsat.arithmetic import propose
from pcc.ir.eqsat.graph import EGraph, Node


def _cost(node):
    return {"mul": 3, "add": 1, "sub": 1}.get(node.opcode, 0)


def _arg(g, i):
    return g.add(Node("arg", "i64", (), i))


def test_congruence_reaches_grandparents_and_does_not_mix_types():
    g = EGraph()
    a, b = _arg(g, 0), _arg(g, 1)
    assert a != b
    assert a == _arg(g, 0)
    left = g.add(Node("add", "i64", (a, a)))
    right = g.add(Node("add", "i64", (a, b)))
    l = g.add(Node("mul", "i64", (left, a)))
    r = g.add(Node("mul", "i64", (right, a)))
    assert g.merge(a, b)
    g.rebuild()
    assert g.find(l) == g.find(r)
    assert g.add(Node("mul", "i64", (right, b))) == g.find(l)
    with pytest.raises(ValueError, match="types"):
        g.merge(a, g.add(Node("arg", "i8", (), 0)))
    with pytest.raises(ValueError, match="unknown"):
        g.add(Node("mul", "i64", (-1, b)))


def test_distribution_exposes_later_cancellation_and_interns_products():
    g = EGraph()
    x, y, z = [_arg(g, i) for i in range(3)]
    total = g.add(Node("add", "i64", (y, z)))
    full = g.add(Node("mul", "i64", (x, total)))
    part = g.add(Node("mul", "i64", (x, y)))
    root = g.add(Node("sub", "i64", (full, part)))
    assert g.saturate(propose, rounds=1) == "rounds"
    assert len(g.classes[g.find(full)]) > 1
    assert len(g.extract(root, _cost)) > 3
    assert g.saturate(propose) == "saturated"
    assert g.extract(root, _cost) == (
        Node("arg", "i64", (), 0), Node("arg", "i64", (), 2), Node("mul", "i64", (0, 1)),
    )


def test_shared_work_is_charged_once_and_cycles_cannot_win():
    g = EGraph()
    x = _arg(g, 0)
    y = _arg(g, 1)
    xy = g.add(Node("mul", "i64", (x, y)))
    twice = g.add(Node("add", "i64", (xy, xy)))
    two = g.add(Node("const", "i64", (), 2))
    other = g.add(Node("mul", "i64", (xy, two)))
    g.merge(twice, other)
    zero = g.add(Node("const", "i64", (), 0))
    cycle = g.add(Node("add", "i64", (twice, zero)))
    assert g.saturate(propose) == "saturated"
    assert g.find(cycle) == g.find(twice)
    plan = g.extract(twice, _cost)
    assert [item.opcode for item in plan] == ["arg", "arg", "mul", "add"]
    assert plan[-1].operands == (2, 2)


@pytest.mark.parametrize("nodes, matches, reason", [(3, 100, "nodes"), (16, 2, "matches"), (16, 100, "saturated")])
def test_exhaustion_leaves_a_consistent_graph(nodes, matches, reason):
    g = EGraph(nodes, matches)
    a = g.add(Node("const", "i8", (), 255))
    b = g.add(Node("const", "i8", (), 2))
    root = g.add(Node("add", "i8", (a, b)))
    assert g.saturate(propose) == reason
    result = g.extract(root, _cost)
    if reason == "saturated":
        assert result == (Node("const", "i8", (), 1),)
    else:
        assert result == tuple(g.nodes)
