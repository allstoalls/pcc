"""Structured control flow for the owned wasm64 emitter.

WebAssembly has no arbitrary jump: a branch leaves an enclosing ``block`` or
restarts an enclosing ``loop``. The construction is the dominator-tree one of
Norman Ramsey, "Beyond Relooper: Recursive Translation of Unstructured Control
Flow to Structured Control Flow" (ICFP 2022). A loop with several entries has
no such translation, so each one first gets a dispatch node: every edge into
an entry stores the entry's number in a local and goes to the dispatcher.
"""

from __future__ import annotations

from . import BackendUnavailable

EXIT = 0
GOTO = 1
BRANCH = 2
SWITCH = 3
DISPATCH = 4


class FlowEdge:
    """One control transfer: phi copies, route labels, then the jump.

    ``source`` and ``destination`` name original blocks whose phi copies run on
    this edge (-1: none). ``routes`` holds ``(dispatcher, number)`` pairs.
    """

    def __init__(self, target: int, source: int = -1, destination: int = -1) -> None:
        self.target = target
        self.source = source
        self.destination = destination
        self.routes: list[tuple[int, int]] = []


class FlowGraph:
    """The control-flow graph of one function; node 0 is the entry."""

    def __init__(self) -> None:
        self.kinds: list[int] = []
        self.edges: list[list[FlowEdge]] = []
        # Original block of a node, or -1 for a node added here.
        self.blocks: list[int] = []

    def add_node(self, kind: int, edges: list[FlowEdge], block: int = -1) -> int:
        self.kinds.append(kind)
        self.edges.append(edges)
        self.blocks.append(block)
        return len(self.kinds) - 1

    def split_multiway_edges(self, has_copies) -> None:
        """Give every switch edge that carries phi copies a node of its own.

        ``br_table`` jumps straight to its labels, so copies need a stop.
        """
        for node in range(len(self.kinds)):
            if self.kinds[node] != SWITCH:
                continue
            shared: dict[int, int] = {}
            for edge in self.edges[node]:
                if edge.source < 0 or not has_copies(edge.source, edge.destination):
                    continue
                target = edge.target
                if target not in shared:
                    shared[target] = self.add_node(GOTO, [FlowEdge(target, edge.source, edge.destination)])
                edge.target = shared[target]
                edge.source = -1
                edge.destination = -1


def _postorder(graph: FlowGraph) -> list[int]:
    order: list[int] = []
    seen = [False] * len(graph.kinds)
    seen[0] = True
    stack = [0]
    positions = [0]
    while stack:
        node = stack[-1]
        position = positions[-1]
        edges = graph.edges[node]
        if position < len(edges):
            positions[-1] = position + 1
            target = edges[position].target
            if not seen[target]:
                seen[target] = True
                stack.append(target)
                positions.append(0)
            continue
        order.append(node)
        stack.pop()
        positions.pop()
    return order


def _components(graph: FlowGraph, nodes: list[int]) -> list[list[int]]:
    """Tarjan's strongly connected components of the subgraph ``nodes``."""
    member = [False] * len(graph.kinds)
    for node in nodes:
        member[node] = True
    index = [-1] * len(graph.kinds)
    low = [0] * len(graph.kinds)
    active = [False] * len(graph.kinds)
    pending: list[int] = []
    result: list[list[int]] = []
    counter = 0
    for root in nodes:
        if index[root] >= 0:
            continue
        index[root] = low[root] = counter
        counter += 1
        pending.append(root)
        active[root] = True
        stack = [root]
        positions = [0]
        while stack:
            node = stack[-1]
            position = positions[-1]
            edges = graph.edges[node]
            if position < len(edges):
                positions[-1] = position + 1
                target = edges[position].target
                if not member[target]:
                    continue
                if index[target] < 0:
                    index[target] = low[target] = counter
                    counter += 1
                    pending.append(target)
                    active[target] = True
                    stack.append(target)
                    positions.append(0)
                elif active[target] and index[target] < low[node]:
                    low[node] = index[target]
                continue
            stack.pop()
            positions.pop()
            if stack and low[node] < low[stack[-1]]:
                low[stack[-1]] = low[node]
            if low[node] != index[node]:
                continue
            component: list[int] = []
            while True:
                item = pending.pop()
                active[item] = False
                component.append(item)
                if item == node:
                    break
            component.sort()
            result.append(component)
    return result


def make_reducible(graph: FlowGraph) -> int:
    """Route every multiple-entry loop through a dispatcher; return their number."""
    reachable = _postorder(graph)
    reachable.sort()
    added = 0
    work = [reachable]
    while work:
        nodes = work.pop()
        for component in _components(graph, nodes):
            if len(component) == 1:
                continue
            inside = [False] * len(graph.kinds)
            for node in component:
                inside[node] = True
            entry_marks = [False] * len(graph.kinds)
            entry_marks[0] = inside[0]
            for node in reachable:
                if inside[node]:
                    continue
                for edge in graph.edges[node]:
                    if inside[edge.target]:
                        entry_marks[edge.target] = True
            entries = [node for node in component if entry_marks[node]]
            if len(entries) == 1:
                work.append([node for node in component if node != entries[0]])
                continue
            if entry_marks[0]:
                raise BackendUnavailable("wasm control flow re-enters the function entry")
            dispatcher = graph.add_node(DISPATCH, [FlowEdge(entry) for entry in entries])
            added += 1
            numbers = {entry: number for number, entry in enumerate(entries)}
            for node in reachable:
                for edge in graph.edges[node]:
                    if edge.target not in numbers:
                        continue
                    entry = edge.target
                    if graph.kinds[node] in (SWITCH, DISPATCH):
                        # A table jump cannot store the route number itself.
                        stop = FlowEdge(dispatcher)
                        stop.routes.append((dispatcher, numbers[entry]))
                        edge.target = graph.add_node(GOTO, [stop])
                    else:
                        edge.routes.append((dispatcher, numbers[entry]))
                        edge.target = dispatcher
            reachable = _postorder(graph)
            reachable.sort()
            inner = [node for node in component]
            for node in range(len(inside), len(graph.kinds)):
                if node != dispatcher:
                    inner.append(node)
            work.append(inner)
    return added


class FlowLayout:
    """Dominator tree, merge nodes and loop headers of a reducible graph."""

    def __init__(self, graph: FlowGraph) -> None:
        self.graph = graph
        order = _postorder(graph)
        order.reverse()
        count = len(graph.kinds)
        self.order = order
        self.rank = [-1] * count
        for rank, node in enumerate(order):
            self.rank[node] = rank
        predecessors: list[list[int]] = [[] for _node in range(count)]
        for node in order:
            for edge in graph.edges[node]:
                predecessors[edge.target].append(node)
        self.dominator = [-1] * count
        self.dominator[0] = 0
        # Cooper, Harvey and Kennedy: iterate to the fixed point in reverse postorder.
        changed = True
        while changed:
            changed = False
            for node in order:
                if node == 0:
                    continue
                best = -1
                for predecessor in predecessors[node]:
                    if self.dominator[predecessor] < 0:
                        continue
                    best = predecessor if best < 0 else self._common(best, predecessor)
                if best != self.dominator[node]:
                    self.dominator[node] = best
                    changed = True
        self.is_header = [False] * count
        self.is_merge = [False] * count
        for node in order:
            forward = 0
            for predecessor in predecessors[node]:
                if self.rank[predecessor] >= self.rank[node]:
                    self.is_header[node] = True
                    if not self.dominates(node, predecessor):
                        raise BackendUnavailable("wasm control flow is still irreducible")
                else:
                    forward += 1
                    if graph.kinds[predecessor] in (SWITCH, DISPATCH):
                        self.is_merge[node] = True
            if forward > 1:
                self.is_merge[node] = True
        # Children that need a label, latest in reverse postorder first: a
        # later merge node must be in scope while an earlier one is written.
        self.merges: list[list[int]] = [[] for _node in range(count)]
        index = len(order) - 1
        while index > 0:
            node = order[index]
            if self.is_merge[node]:
                self.merges[self.dominator[node]].append(node)
            index -= 1

    def _common(self, left: int, right: int) -> int:
        while left != right:
            while self.rank[left] > self.rank[right]:
                left = self.dominator[left]
            while self.rank[right] > self.rank[left]:
                right = self.dominator[right]
        return left

    def dominates(self, node: int, other: int) -> bool:
        while self.rank[other] > self.rank[node]:
            other = self.dominator[other]
        return other == node


_TASK_TREE = 0
_TASK_NODE = 1
_TASK_EDGE = 2
_TASK_CLOSE = 3

_SCOPE_BLOCK = 0
_SCOPE_LOOP = 1
_SCOPE_IF = 2


def emit_structured(graph: FlowGraph, sink) -> None:
    """Write ``graph`` through ``sink`` as nested blocks, loops and ifs.

    The sink supplies ``open_block``, ``open_loop``, ``open_if``, ``close``,
    ``branch(depth)``, ``branch_if(depth, negated)``, ``body(node)``,
    ``condition(node)``, ``copies(edge)``, ``has_copies(edge)`` and
    ``table(node, depths)``. The work list keeps the nesting depth of the
    source program out of the Python stack.
    """
    layout = FlowLayout(graph)
    scopes: list[tuple[int, int]] = []
    tasks: list[tuple[int, int, object]] = [(_TASK_TREE, 0, None)]

    def depth_of(node: int, target: int) -> int:
        """Label depth of a jump, or -1 when ``target`` is written in place."""
        kind = _SCOPE_LOOP if layout.rank[node] >= layout.rank[target] else _SCOPE_BLOCK
        if kind == _SCOPE_BLOCK and not layout.is_merge[target]:
            return -1
        depth = 0
        index = len(scopes) - 1
        while index >= 0:
            if scopes[index][0] == kind and scopes[index][1] == target:
                return depth
            depth += 1
            index -= 1
        raise BackendUnavailable("wasm control flow lost the label of a branch")

    while tasks:
        task, node, data = tasks.pop()
        if task == _TASK_CLOSE:
            scopes.pop()
            sink.close()
            continue
        if task == _TASK_TREE:
            if layout.is_header[node]:
                sink.open_loop()
                scopes.append((_SCOPE_LOOP, node))
                tasks.append((_TASK_CLOSE, node, None))
            for merge in layout.merges[node]:
                sink.open_block()
                scopes.append((_SCOPE_BLOCK, merge))
                tasks.append((_TASK_TREE, merge, None))
                tasks.append((_TASK_CLOSE, merge, None))
            tasks.append((_TASK_NODE, node, None))
            continue
        if task == _TASK_EDGE:
            edge = data
            sink.copies(edge)
            depth = depth_of(node, edge.target)
            if depth < 0:
                tasks.append((_TASK_TREE, edge.target, None))
            elif depth > 0 or scopes[-1][0] != _SCOPE_BLOCK:
                sink.branch(depth)
            # Depth 0 of a block falls out of it: the label is right here.
            continue
        kind = graph.kinds[node]
        edges = graph.edges[node]
        sink.body(node)
        if kind == EXIT:
            continue
        if kind == GOTO:
            tasks.append((_TASK_EDGE, node, edges[0]))
            continue
        if kind in (SWITCH, DISPATCH):
            sink.table(node, [depth_of(node, edge.target) for edge in edges])
            continue
        taken = edges[0]
        other = edges[1]
        sink.condition(node)
        taken_depth = -1 if sink.has_copies(taken) else depth_of(node, taken.target)
        if taken_depth >= 0:
            sink.branch_if(taken_depth, False)
            tasks.append((_TASK_EDGE, node, other))
            continue
        other_depth = -1 if sink.has_copies(other) else depth_of(node, other.target)
        if other_depth >= 0:
            sink.branch_if(other_depth, True)
            tasks.append((_TASK_EDGE, node, taken))
            continue
        # Control never leaves an edge at its end, so the second one needs no
        # ``else`` and stays one level shallower.
        sink.open_if()
        scopes.append((_SCOPE_IF, node))
        tasks.append((_TASK_EDGE, node, other))
        tasks.append((_TASK_CLOSE, node, None))
        tasks.append((_TASK_EDGE, node, taken))
