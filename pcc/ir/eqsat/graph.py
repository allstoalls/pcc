"""Small typed e-graphs with batch congruence closure and DAG extraction.

Node numbers are stable. Operands name classes through any member. A round
uses the preceding clean index, and rebuild restores congruence after unions.
The size bound keeps whole-index rebuilds cheap and makes the search budget
independent of wall time. An alternative is a proposal, never a proof.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Node:
    opcode: str
    dtype: str
    operands: tuple[int, ...] = ()
    value: int | None = None


class BudgetExceeded(Exception):
    """The search has used its node or match budget."""


class EGraph:
    def __init__(self, max_nodes=128, max_matches=512):
        self.max_nodes = max_nodes
        self.remaining = max_matches
        self.nodes = []
        self.parents = []
        self.index = {}
        self.classes = {}
        self.merges = 0

    def find(self, ref):
        if not 0 <= ref < len(self.parents):
            raise ValueError("unknown e-class")
        while ref != self.parents[ref]:
            self.parents[ref] = self.parents[self.parents[ref]]
            ref = self.parents[ref]
        return ref

    def canonical(self, node):
        if not node.operands:
            return node
        return Node(node.opcode, node.dtype, tuple(self.find(i) for i in node.operands), node.value)

    def add(self, node):
        node = self.canonical(node)
        old = self.index.get(node)
        if old is not None:
            return self.find(old)
        ref = len(self.nodes)
        if ref >= self.max_nodes:
            raise BudgetExceeded("nodes")
        self.parents.append(ref)
        self.nodes.append(node)
        self.index[node] = ref
        return ref

    def merge(self, left, right):
        a, b = self.find(left), self.find(right)
        if a == b:
            return False
        if self.nodes[a].dtype != self.nodes[b].dtype:
            raise ValueError("cannot equate different types")
        # Stable representatives also make equal-cost choices reproducible.
        self.parents[max(a, b)] = min(a, b)
        self.merges += 1
        return True

    def rebuild(self):
        """When children merge, merge their equal parents up to the root."""
        while True:
            before = self.merges
            index = {}
            for ref, node in enumerate(self.nodes):
                key = self.canonical(node)
                if key in index:
                    self.merge(index[key], ref)
                else:
                    index[key] = self.find(ref)
            if self.merges == before:
                break
        self.index = index
        self.classes = {}
        for node, owner in index.items():
            self.classes.setdefault(owner, []).append(node)

    def charge(self):
        if self.remaining <= 0:
            raise BudgetExceeded("matches")
        self.remaining -= 1

    def saturate(self, apply, rounds=5):
        """Apply a rule set to a snapshot. Even a partial round leaves a clean graph."""
        self.rebuild()
        for _ in range(rounds):
            before = (len(self.nodes), self.merges)
            # add() and merge() do not mutate the snapshot's class lists.
            try:
                for owner, nodes in self.classes.items():
                    for node in nodes:
                        self.charge()
                        apply(self, owner, node)
            except BudgetExceeded as stop:
                self.rebuild()
                return str(stop)
            self.rebuild()
            if before == (len(self.nodes), self.merges):
                return "saturated"
        return "rounds"

    def extract(self, root, weight):
        """Choose a finite DAG. A shared computation is charged only once.

        One best known plan per class is a heuristic for DAGs, not a global
        optimality theorem. Each plan contains its complete acyclic dependency
        order. If two children prefer different expressions for the same
        class, the first decision stands throughout the combined plan.
        """
        root = self.find(root)
        plans = {}
        scores = {}
        for _ in range(len(self.classes)):
            changed = False
            for node, owner in self.index.items():
                plan = {}
                for child in node.operands:
                    if child in plan:
                        continue
                    if child not in plans or owner in plans[child]:
                        break
                    sub = plans[child]
                    if not plan or not any(ref in plan and plan[ref] != item for ref, item in sub.items()):
                        plan.update(sub)
                        continue
                    # A previously chosen child can still use an older,
                    # locally cheaper form of a shared class. Stop tracing
                    # at its binding so the other form's private dependencies
                    # do not enter the DAG or inflate its score.
                    needed = {child}
                    for ref in reversed(list(sub)):
                        if ref in needed and ref not in plan:
                            needed.update(sub[ref].operands)
                    for ref, item in sub.items():
                        if ref in needed and ref not in plan:
                            plan[ref] = item
                else:
                    plan[owner] = node
                    score = (sum(weight(item) for item in plan.values()), len(plan))
                    if owner not in scores or score < scores[owner]:
                        plans[owner] = plan
                        scores[owner] = score
                        changed = True
            if not changed:
                break
        if root not in plans:
            raise ValueError("no finite plan for the requested class")
        result = []
        numbers = {}
        for ref, node in plans[root].items():
            refs = tuple(numbers[i] for i in node.operands)
            numbers[ref] = len(result)
            result.append(Node(node.opcode, node.dtype, refs, node.value))
        return tuple(result)
