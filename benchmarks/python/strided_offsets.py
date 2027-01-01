"""Distances between positions in a strided array, in bytes."""

import pcc


def delta(base: pcc.i64, i: pcc.i64, j: pcc.i64, stride: pcc.i64) -> pcc.i64:
    return (base + i * stride) - (base + j * stride)


def span(first: pcc.i64, last: pcc.i64, stride: pcc.i64) -> pcc.i64:
    return (last - first) * stride


def sweep() -> pcc.i64:
    total: pcc.i64 = 0
    row: pcc.i64 = 0
    while row < 256:
        column: pcc.i64 = 0
        while column < 256:
            total = total + delta(4096 + row * 2048, column, 37, 8)
            column = column + 1
        total = total + span(0, 256, 8)
        row = row + 1
    return total
