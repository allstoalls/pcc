"""Differential oracle for concrete compiler intervals and ABI edge cases."""

from __future__ import annotations

from dataclasses import dataclass
import random

from pcc.backend.self_backend_kernel import IndexedFunctionKernel
from pcc.backend.self_backend_value_arena import CompilerIntArena
from scripts.pcc_optimization_opportunities import require
from .algorithms import ORIGINAL, owner


@dataclass
class Job:
    intervals: list
    fixed: dict
    pool: tuple

    def kernel(self):
        # Keep the real production register column and accessors. Other columns
        # are not consumed by this algorithm. Poison their unused storage.
        size = max((i[2] for i in self.intervals), default=-1) + 1
        kernel = object.__new__(IndexedFunctionKernel)
        kernel.value_scalars = CompilerIntArena()
        kernel.value_scalars.extend_list([-1] * (size * 8))
        return kernel

    def evaluate(self, candidate):
        ids = [i[2] for i in self.intervals]
        require(len(ids) == len(set(ids)), "group roots must be distinct")
        k = self.kernel()
        try:
            tasks = self.intervals.copy()
            hints = self.fixed.copy()
            used = candidate(k, tasks, hints, self.pool)
            require(hints == self.fixed, "modified fixed registers")
            result = [k.value_register(root) for root in ids]
            return tasks, result, used
        finally:
            k.value_scalars.close()


def edges():
    """Include zero lengths, simultaneous expiry, call barriers and tied spills."""
    yield Job([], {}, ())
    yield Job([(0, 3, 0, False), (3, 5, 1, False), (1, 2, 2, False)],
              {0: 0, 1: 0, 2: 0}, ())
    yield Job([(0, 8, 0, True), (1, 2, 1, False)], {0: 0, 1: 1}, ())
    pressure = [(0, 8, i, False) for i in range(20)]
    yield Job(pressure + [(2, 4, 21, True), (4, 5, 22, False)], {0: 0, 1: 8},
              owner._CALLEE_SAVED_POOL)
    rng = random.Random(410)
    for n in (1, 7, 8, 9, 18, 20, 64, 128, 513):
        tasks = []
        hints = {}
        for i in range(n):
            start = rng.randrange(-1, n // 3 + 2)
            tasks.append((start, start + rng.randrange(19), i, rng.randrange(3) == 0))
            if i % 3:
                hints[i] = rng.randrange(9)
        rng.shuffle(tasks)
        for pool in ((), (19, 24, 26), owner._CALLEE_SAVED_POOL):
            yield Job(tasks, hints, pool)


def references(jobs):
    return [(j, j.evaluate(ORIGINAL)) for j in jobs]


def validate(candidate, answers):
    for i, (case, expected) in enumerate(answers):
        require(case.evaluate(candidate) == expected, f"allocation differs on case {i}")
