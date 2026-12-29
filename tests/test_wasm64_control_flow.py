"""Structured control flow of the wasm64 backend against the graph it came from.

WebAssembly Core 3.0, 3.4.12 (control instructions): ``br l`` leaves the l-th
enclosing block or restarts it when that is a loop. The interpreter below knows
only those rules. A graph and its structured form take the same decisions, so
they must visit the same nodes in the same order.
"""

import random

import pytest

from pcc.backend.wasm64_cfg import (
    BRANCH, DISPATCH, EXIT, GOTO, SWITCH, FlowEdge, FlowGraph, emit_structured, make_reducible,
)


class Recorder:
    """Keep the structured program as nested lists."""

    def __init__(self, graph):
        self.graph = graph
        self.program = []
        self.open = [self.program]

    def _open(self, kind):
        body = []
        self.open[-1].append((kind, body))
        self.open.append(body)

    def open_block(self):
        self._open("block")

    def open_loop(self):
        self._open("loop")

    def open_if(self):
        self._open("if")

    def close(self):
        self.open.pop()

    def branch(self, depth):
        self.open[-1].append(("br", depth))

    def branch_if(self, depth, negated):
        self.open[-1].append(("br_if", depth, negated))

    def body(self, node):
        self.open[-1].append(("body", node))

    def condition(self, node):
        self.open[-1].append(("condition", node))

    def copies(self, edge):
        self.open[-1].append(("copies", edge))

    def has_copies(self, edge):
        return edge.source >= 0 or bool(edge.routes)

    def table(self, node, depths):
        self.open[-1].append(("table", node, depths))


def run_structured(graph, program, choices, limit):
    """Visited original blocks and phi edges, by WebAssembly's branch rules."""
    visited, routes, state = [], {}, {"flag": 0}

    def run(body):
        """None when the end is reached, a label depth for a branch, -1 to stop."""
        for step in body:
            kind = step[0]
            if kind == "body":
                block = graph.blocks[step[1]]
                if block >= 0:
                    visited.append(block)
                    if len(visited) >= limit or graph.kinds[step[1]] == EXIT:
                        return -1
            elif kind == "condition":
                state["flag"] = next(choices) % 2 == 0
            elif kind == "copies":
                if step[1].source >= 0:
                    visited.append((step[1].source, step[1].destination))
                for dispatcher, number in step[1].routes:
                    routes[dispatcher] = number
            elif kind == "br":
                return step[1]
            elif kind == "br_if":
                if state["flag"] != step[2]:
                    return step[1]
            elif kind == "table":
                node, depths = step[1], step[2]
                return depths[routes[node] if graph.kinds[node] == DISPATCH else next(choices) % len(depths)]
            elif kind == "if":
                if state["flag"]:
                    left = run(step[1])
                    if left is not None and left != 0:
                        return left - 1 if left > 0 else left
            else:
                while True:
                    left = run(step[1])
                    if left == 0 and kind == "loop":
                        continue
                    break
                if left is not None and left != 0:
                    return left - 1 if left > 0 else left
        return None

    assert run(program) == -1, "control fell out of the function"
    return visited


def walk(kinds, targets, copies, choices, limit):
    """The same decisions taken on the graph itself."""
    visited, node = [], 0
    while True:
        visited.append(node)
        if len(visited) >= limit or kinds[node] == EXIT:
            return visited
        number = 0
        if kinds[node] == BRANCH:
            number = next(choices) % 2
        elif kinds[node] == SWITCH:
            number = next(choices) % len(targets[node])
        target = targets[node][number]
        if (node, target) in copies:
            visited.append((node, target))
        node = target


def check(kinds, targets, copies, seed):
    graph = FlowGraph()
    for node, kind in enumerate(kinds):
        edges = [FlowEdge(target, *((node, target) if (node, target) in copies else ()))
                 for target in targets[node]]
        graph.add_node(kind, edges, node)
    graph.split_multiway_edges(lambda source, destination: True)
    added = make_reducible(graph)
    recorder = Recorder(graph)
    emit_structured(graph, recorder)
    assert len(recorder.open) == 1
    for attempt in range(6):
        def choices():
            source = random.Random(seed * 31 + attempt)
            while True:
                yield source.randrange(1 << 20)
        expected = walk(kinds, targets, copies, choices(), 80)
        actual = run_structured(graph, recorder.program, choices(), 80)
        # The two stop at slightly different points of a run that never ends.
        size = min(len(expected), len(actual))
        assert actual[:size] == expected[:size]
        assert size >= 40 or len(expected) == len(actual)
    return added


def test_a_loop_with_two_entries_gets_one_dispatcher():
    # 0 jumps into either half of the loop 1 <-> 2; no dominator-tree form has it.
    kinds = [BRANCH, BRANCH, BRANCH, EXIT]
    targets = [[1, 2], [2, 3], [1, 3], []]
    assert check(kinds, targets, set(), 1) == 1
    assert check(kinds, targets, {(0, 2), (1, 2), (2, 1)}, 2) == 1


def test_natural_loops_need_no_dispatcher():
    # A loop within a loop, with an early exit from the inner one.
    kinds = [GOTO, BRANCH, BRANCH, BRANCH, EXIT]
    targets = [[1], [2, 4], [3, 1], [2, 4], []]
    assert check(kinds, targets, {(0, 1), (2, 1), (3, 2)}, 3) == 0


@pytest.mark.parametrize("size", [3, 6, 12, 30])
def test_random_graphs_keep_their_paths(size):
    source = random.Random(size)
    irreducible = 0
    for seed in range(150):
        kinds, targets, copies = [], [], set()
        for node in range(size):
            kind = EXIT if node == size - 1 else source.choice([GOTO, BRANCH, BRANCH, BRANCH, SWITCH, EXIT])
            if node == 0 and kind == EXIT:
                kind = BRANCH
            count = {EXIT: 0, GOTO: 1, BRANCH: 2}.get(kind, source.randrange(1, 6))
            # Block 0 is a function's entry, which no edge may target.
            row = [source.randrange(1, size) for _ in range(count)]
            if kind == BRANCH and row[0] == row[1]:
                kind, row = GOTO, row[:1]
            kinds.append(kind)
            targets.append(row)
            copies.update((node, target) for target in row if source.random() < 0.4)
        irreducible += check(kinds, targets, copies, seed) > 0
    assert irreducible > (0 if size > 3 else -1)
