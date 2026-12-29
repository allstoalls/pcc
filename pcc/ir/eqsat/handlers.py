"""Scalar replacement of the compiler's private except* context.

Only the compiler-created context is eligible. A clause occurrence is an
opaque ordered operation, including a potentially effectful type lookup.
The graph can expose the state fields across any prefix of the clauses.
Only a fully checked path from initial fields to final merge is emitted.
"""

from functools import lru_cache

from .graph import EGraph, Node

MAX_CLAUSES = 16


def _alternatives(graph, owner, node):
    if node.opcode not in ("invoke", "finish"):
        return
    for state in graph.classes[node.operands[0]]:
        if state.opcode != "box":
            continue
        if node.opcode == "invoke":
            # Invoking a clause on a private box and then observing the box
            # has the same trace as boxing the state after this clause.
            step = graph.add(Node("clause", "fields", state.operands, node.value))
            graph.merge(owner, graph.add(Node("box", "context", (step,))))
        else:
            graph.merge(owner, graph.add(Node("merge", "result", state.operands)))


def _cost(node):
    return 1 + int(node.opcode in ("invoke", "finish", "box"))


@lru_cache(maxsize=MAX_CLAUSES)
def _search(count):
    graph = EGraph(max_nodes=64, max_matches=1024)
    fields = graph.add(Node("caught", "fields"))
    state = graph.add(Node("box", "context", (fields,)))
    for i in range(count):
        state = graph.add(Node("invoke", "context", (state,), i))
    result = graph.add(Node("finish", "result", (state,)))
    graph.saturate(_alternatives, rounds=count + 1)
    return graph.extract(result, _cost)


def checked_clauses(count):
    """Replay the complete chain before indexing the real source handlers."""
    if type(count) is not int or not 1 <= count <= MAX_CLAUSES:
        return None
    from pcc.proof.eqsat_star import accepts

    plan = _search(count)
    if (len(plan) != count + 2 or plan[0] != Node("caught", "fields")
            or plan[-1] != Node("merge", "result", (count,))):
        return None
    order = []
    for i, node in enumerate(plan[1:-1]):
        if type(node.value) is not int or node != Node("clause", "fields", (i,), node.value):
            return None
        order.append(node.value)
    if not accepts(list(range(count)), order):
        return None
    return tuple(order)
