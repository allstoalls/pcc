"""Replay all three-vertex edge patterns through the checked model."""

from pcc.proof import reachability as model
from pcc.proof.vectors import FSucc, FZero, VCons, VNil, lookup


def _bits(mask):
    return VCons(bool(mask & 1), VCons(bool(mask & 2), VCons(bool(mask & 4), VNil())))


POSITIONS = (FZero(), FSucc(FZero()), FSucc(FSucc(FZero())))
PAIRS = tuple((i, j) for i in range(3) for j in range(3) if i != j)


def replay_graph(edges, roots):
    # Two complete scans cover every simple path on three vertices, even
    # if the edges were enumerated in the opposite order. Visit duplicates,
    # self loops and weak slots too. Only the strong edges can add marks.
    trace = model.Begin()
    for _ in range(2):
        for i, slot in enumerate(POSITIONS):
            trace = model.Visit(trace, slot, slot, True)
        for bit, (source, target) in enumerate(PAIRS):
            strong = bool(edges & (1 << bit))
            trace = model.Visit(trace, POSITIONS[source], POSITIONS[target], strong)
            trace = model.Visit(trace, POSITIONS[source], POSITIONS[target], strong)
    marks = model.replay(_bits(roots), trace)
    return {i for i, slot in enumerate(POSITIONS) if lookup(marks, slot)}
