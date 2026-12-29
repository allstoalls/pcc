"""Eliminate a tagged intermediate only when its sole consumer tests truth."""

from functools import lru_cache

from .graph import EGraph, Node


def _alternatives(graph, owner, node):
    if node.opcode == "truth":
        for producer in graph.classes[node.operands[0]]:
            if producer.opcode == "tag":
                graph.merge(owner, graph.add(Node("nonzero", "i1", producer.operands)))
    if node.opcode == "nonzero":
        for op in graph.classes[node.operands[0]]:
            if op.opcode == "and":
                for source in graph.classes[op.operands[0]]:
                    if source.opcode == "untag":
                        graph.merge(owner, graph.add(Node("test", "i1", source.operands, op.value << 1)))


@lru_cache(maxsize=64)
def _search(mask):
    graph = EGraph(max_nodes=8, max_matches=32)
    word = graph.add(Node("input", "object"))
    payload = graph.add(Node("untag", "payload", (word,)))
    value = graph.add(Node("and", "payload", (payload,), mask))
    result = graph.add(Node("tag", "object", (value,)))
    answer = graph.add(Node("truth", "i1", (result,)))
    graph.saturate(_alternatives)
    plan = graph.extract(answer, lambda n: 1)
    if (len(plan) != 2 or plan[0] != Node("input", "object") or
            plan[1].opcode != "test" or plan[1].operands != (0,)):
        return None
    return plan[1].value


def checked_mask(mask):
    """Only a tag-guarded object can use this word mask."""
    if type(mask) is not int or not 0 <= mask < 1 << 62:
        return None
    from pcc.proof.eqsat_tagged import accepts

    shifted = _search(mask)
    return shifted if type(shifted) is int and accepts(mask, shifted) else None
