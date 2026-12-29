"""Select how a private async-yield result carries its origin.

A user awaitable may pass through any object, including the same object
that the generator will yield. The alternate representation marks the
resume word and never relies on the payload's type or identity.
"""

from functools import lru_cache

from .graph import EGraph, Node


def _alternatives(graph, owner, node):
    if node.opcode != "suspend":
        return
    state, result = node.operands
    for producer in graph.classes[result]:
        if producer.opcode == "wrap":
            marked = graph.add(Node("mark", "word", (state,), producer.value))
            graph.merge(owner, graph.add(Node("suspend", "step", (marked, *producer.operands))))


@lru_cache(maxsize=1)
def _search(tag):
    graph = EGraph(max_nodes=8, max_matches=24)
    state = graph.add(Node("resume", "word"))
    value = graph.add(Node("value", "object"))
    wrapped = graph.add(Node("wrap", "object", (value,), tag))
    step = graph.add(Node("suspend", "step", (state, wrapped)))
    graph.saturate(_alternatives)
    return graph.extract(step, lambda node: int(node.opcode == "wrap"))


def checked_layout(cell_unit, line_unit, tag):
    """Check a complete suspension with its sole payload and state input."""
    from pcc.proof.eqsat_yield import accepts

    if not all(type(n) is int for n in (cell_unit, line_unit, tag)):
        return None
    plan = _search(tag)
    if plan != (Node("resume", "word"), Node("mark", "word", (0,), tag),
                Node("value", "object"), Node("suspend", "step", (1, 2))):
        return None
    layout = [cell_unit, line_unit, tag]
    return layout if accepts(layout) else None
