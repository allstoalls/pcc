"""Search private call packings and check the selected source-slot layout.

Every input is an occurrence number. Identical objects in two argument
positions still have two occurrences. This graph has no rule for a public
tuple or mapping, for arbitrary keys, or for user-controlled iteration.
"""

from dataclasses import dataclass
from functools import lru_cache

from .graph import EGraph, Node


@dataclass(frozen=True)
class KeywordPlan:
    order: tuple[int, ...]
    counts: int


def _alternatives(graph, owner, node):
    if node.opcode == "copy-exact-dict":
        # Merging a fresh literal into a private empty dict. The frontend
        # has established distinct exact string keys before admission.
        graph.merge(owner, node.operands[0])
    elif node.opcode == "merge":
        base, *inputs = node.operands
        for mapping in graph.classes[base]:
            if mapping.opcode == "dict" and not mapping.operands:
                null = graph.add(Node("null", "word", (), len(inputs)))
                graph.merge(owner, graph.add(Node("merge-first", "kwargs", (null, *inputs))))
    elif node.opcode == "packed-call":
        args, kwargs = node.operands
        for positional in graph.classes[args]:
            for mapping in graph.classes[kwargs]:
                if positional.opcode != "tuple" or mapping.opcode != "dict":
                    continue
                names = mapping.operands[::2]
                values = mapping.operands[1::2]
                words = positional.operands + values + names
                counts = len(positional.operands) + 256 * len(values)
                graph.merge(owner, graph.add(Node("slots", "result", words, counts)))


def _allocations(node):
    return int(node.opcode in ("tuple", "dict", "copy-exact-dict"))


@lru_cache(maxsize=2)
def _merge_order(n):
    # The mapping is opaque. Only the compiler's private empty accumulator
    # can disappear. A custom mapping retains its complete merge protocol.
    graph = EGraph(max_nodes=8, max_matches=24)
    inputs = tuple(graph.add(Node("input", "word", (), i)) for i in range(n))
    empty = graph.add(Node("dict", "kwargs"))
    merge = graph.add(Node("merge", "kwargs", (empty, *inputs)))
    graph.saturate(_alternatives)
    plan = graph.extract(merge, _allocations)
    if plan[-1].opcode != "merge-first":
        return None
    return tuple(plan[i].value for i in plan[-1].operands)


def first_merge_order(has_callable):
    """Select operand indices for the mapping and optional diagnostic target."""
    from pcc.proof.eqsat_call import accepts_first

    n = 2 if has_callable else 1
    order = _merge_order(n)
    if (type(order) is not tuple or len(order) != n + 1
            or any(type(i) is not int for i in order)
            or not accepts_first([], list(range(n)), list(order))):
        return None
    return order


@lru_cache(maxsize=80)
def _search(n, k, merged):
    # Shapes are independent of the user's values. Cache no AST, object or
    # name. Validate the result at every use, including cache hits.
    graph = EGraph(max_nodes=24, max_matches=96)
    inputs = tuple(graph.add(Node("input", "word", (), i)) for i in range(n + 2 * k))
    pairs = []
    for i in range(k):
        pairs.extend((inputs[n + k + i], inputs[n + i]))
    positional = graph.add(Node("tuple", "args", inputs[:n]))
    mapping = graph.add(Node("dict", "kwargs", tuple(pairs)))
    if merged:
        mapping = graph.add(Node("copy-exact-dict", "kwargs", (mapping,)))
    call = graph.add(Node("packed-call", "result", (positional, mapping)))
    graph.saturate(_alternatives)
    plan = graph.extract(call, _allocations)
    root = plan[-1]
    if root.opcode != "slots" or any(plan[i].opcode != "input" for i in root.operands):
        return None
    return KeywordPlan(tuple(plan[i].value for i in root.operands), root.value)


def positional_order(n):
    """The positional roots for a loaded class or a resolved allocator."""
    if type(n) is not int or not 1 <= n <= 8:
        return None
    from pcc.proof.eqsat_allocator import accepts

    plan = _search(n, 0, False)
    if (plan is None or type(plan.counts) is not int or type(plan.order) is not tuple
            or any(type(i) is not int for i in plan.order)):
        return None
    if not accepts(list(range(n)), list(plan.order), plan.counts):
        return None
    return plan.order


def _container_alternatives(graph, owner, node):
    if node.opcode != "binary-dispatch":
        _alternatives(graph, owner, node)
        return
    # Only the private two-word binder may be replaced. The guarded
    # operator still dispatches normally if live selection misses.
    for child in graph.classes[node.operands[0]]:
        if child.opcode == "slots" and child.value == 2 and len(child.operands) == 2:
            graph.merge(owner, graph.add(Node("guarded-binary", "result", child.operands, node.value)))


@lru_cache(maxsize=2)
def _container_search(op):
    graph = EGraph(max_nodes=10, max_matches=32)
    inputs = tuple(graph.add(Node("input", "word", (), i)) for i in range(2))
    args = graph.add(Node("tuple", "args", inputs))
    empty = graph.add(Node("dict", "kwargs"))
    call = graph.add(Node("packed-call", "result", (args, empty)))
    root = graph.add(Node("binary-dispatch", "result", (call,), op))
    graph.saturate(_container_alternatives)
    plan = graph.extract(root, _allocations)
    result = plan[-1]
    if result.opcode != "guarded-binary" or any(plan[i].opcode != "input" for i in result.operands):
        return None
    return result.value, tuple(plan[i].value for i in result.operands)


def container_order(op):
    """Roots for a guarded list addition (0) or set union (1)."""
    from pcc.proof.selected_binary import accepts_container

    if type(op) is not int or op not in (0, 1):
        return None
    plan = _container_search(op)
    if plan is None:
        return None
    chosen, order = plan
    if (type(chosen) is not int or type(order) is not tuple
            or any(type(i) is not int for i in order)
            or not accepts_container(op, chosen, list(order))):
        return None
    return order


def keyword_plan(n, k, *, merged):
    if n < 0 or k < 1 or n + k > 8:
        return None
    from pcc.proof.eqsat_call import accepts

    plan = _search(n, k, merged)
    if plan is None or type(plan.counts) is not int or any(type(i) is not int for i in plan.order):
        return None
    if not accepts(list(range(n)), list(range(n, n + k)), list(range(n + k, n + k + k)),
                   list(plan.order), plan.counts):
        return None
    return plan
