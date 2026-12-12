"""Strata's RMSNorm kernels as a foreign Metal asset, with their CPU oracle.

Vendored unchanged from Strata (MIT, ``strata/LICENSE``) at the recorded
commit: ``hy4_flash_common.metal`` (the fixed reduction tree) and
``hy4_flash_norm.metal`` (the kernels), joined in that order after pcc's
prelude. Strata builds its libraries with safe math, and the common file turns
FMA contraction off, so every value below the reciprocal square root is a
sequence of binary32 operations in a fixed order:

  y[t][i] = x[t][i] * rsqrt(mean_i(x[t][i]^2) + eps) * w[i]

``rmsnorm_reference`` computes that sequence exactly: each of the 256 threads
sums its elements, each simdgroup adds its 32 lanes in Strata's butterfly, and
the eight partials are added in index order. The reciprocal square root is
taken correctly rounded. ``rmsnorm_outputs`` applies a given scale, so a device
result can be checked bit for bit once its row scale is known.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Sequence

from pcc.kernel_assets import (
    AssetFile,
    Binding,
    Entry,
    ForeignKernelAsset,
    FunctionConstant,
)


THREADS_PER_GROUP = 256
"""``HY4_FLASH_TG``: threads in one row's thread group."""
SIMDGROUP_LANES = 32
SIMDGROUPS = THREADS_PER_GROUP // SIMDGROUP_LANES
"""``HY4_FLASH_TG_SG``: partial sums per row."""
NORM_WEIGHT_CONSTANT = 40
"""``HY4_FLASH_NORM_W``: function constant 40, the weight on or off."""
ARGS_BYTES = 16
"""``Hy4FlashNormArgs``: uint n, uint x_stride, uint y_stride, float eps."""


STRATA_RMSNORM = ForeignKernelAsset(
    name="strata-hy4-flash-rmsnorm",
    repository="https://github.com/Niko1221/Strata",
    commit="781d7d55abe30e99eb9394a8601f68536cf99f6c",
    license=AssetFile(
        path="strata/LICENSE",
        upstream="LICENSE",
        sha256="949b9b0aada7476006469e58ee4ffb0e0f68c2d9137e90a356757b61a09d37f0",
    ),
    license_spdx="MIT",
    files=(
        AssetFile(
            path="strata/hy4_flash_common.metal",
            upstream="engine/metal/src/hy4flash_gguf/msl/hy4_flash_common.metal",
            sha256="3f6c90a0abde8391a67d7dd56277758b1e4bc1981cc199f4b7787269d8a402c4",
        ),
        AssetFile(
            path="strata/hy4_flash_norm.metal",
            upstream="engine/metal/src/hy4flash_gguf/msl/hy4_flash_norm.metal",
            sha256="a6b8aba79df7b555bf39d57d549a78dcf005f0dc3a05810f6f7740c7f646fb18",
        ),
    ),
    prelude="#include <metal_stdlib>\nusing namespace metal;\n",
    language_version=3 << 16,
    math_mode="safe",
    entries=(
        Entry(
            function="hy4_flash_rmsnorm",
            bindings=(
                Binding(0, "buffer", "f32", "read"),
                Binding(1, "buffer", "f32", "read"),
                Binding(2, "buffer", "f32", "write"),
                Binding(3, "bytes", "Hy4FlashNormArgs", "read"),
            ),
            constants=(
                FunctionConstant(
                    NORM_WEIGHT_CONSTANT, "HY4_FLASH_NORM_W", "bool", True
                ),
            ),
            threads=(THREADS_PER_GROUP, 1, 1),
            grid="(rows, 1, 1)",
        ),
        Entry(
            function="hy4_flash_rms_part",
            bindings=(
                Binding(0, "buffer", "f32", "read"),
                Binding(1, "buffer", "f32", "write"),
                Binding(2, "bytes", "Hy4FlashNormArgs", "read"),
            ),
            constants=(),
            threads=(SIMDGROUP_LANES, 1, 1),
            grid="(8, rows, 1)",
        ),
    ),
)


def f32(value: float) -> float:
    """``value`` rounded to binary32. Rounding an exact binary64 sum,
    product or quotient of binary32 values gives the binary32 operation."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def f32_bits(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def from_f32_bits(bits: int) -> float:
    return struct.unpack("<f", struct.pack("<I", bits))[0]


def pack_args(n: int, x_stride: int, y_stride: int, eps: float) -> bytes:
    return struct.pack("<IIIf", n, x_stride, y_stride, eps)


def rsqrt_f32(value: float) -> float:
    """The binary32 value nearest to ``1 / sqrt(value)`` for positive input."""
    with localcontext() as context:
        context.prec = 60
        exact = 1 / Decimal(value).sqrt()
        guess = f32_bits(f32(float(exact)))
        candidates = [from_f32_bits(bits) for bits in (guess - 1, guess, guess + 1)]
        return min(candidates, key=lambda item: abs(Decimal(item) - exact))


def row_partials(row: Sequence[float], n: int) -> tuple[float, ...]:
    """The eight simdgroup partials of one row's sum of squares."""
    sums = []
    for thread in range(THREADS_PER_GROUP):
        total = 0.0
        for index in range(thread, n, THREADS_PER_GROUP):
            value = row[index]
            total = f32(total + f32(value * value))
        sums.append(total)
    partials = []
    for group in range(SIMDGROUPS):
        lanes = sums[group * SIMDGROUP_LANES:(group + 1) * SIMDGROUP_LANES]
        offset = SIMDGROUP_LANES // 2
        while offset:
            lanes = [
                f32(lanes[lane] + lanes[lane ^ offset])
                for lane in range(SIMDGROUP_LANES)
            ]
            offset //= 2
        partials.append(lanes[0])
    return tuple(partials)


def row_scale(partials: Sequence[float], n: int, eps: float) -> float:
    total = 0.0
    for partial in partials:
        total = f32(total + partial)
    return rsqrt_f32(f32(f32(total / n) + f32(eps)))


def rmsnorm_outputs(
    row: Sequence[float],
    weight: Sequence[float],
    n: int,
    scale: float,
    weighted: bool,
) -> tuple[float, ...]:
    out = []
    for index in range(n):
        value = f32(row[index] * scale)
        out.append(f32(value * weight[index]) if weighted else value)
    return tuple(out)


@dataclass(frozen=True)
class RmsNormReference:
    partials: tuple[tuple[float, ...], ...]
    scales: tuple[float, ...]
    outputs: tuple[tuple[float, ...], ...]


def rmsnorm_reference(
    rows: Sequence[Sequence[float]],
    weight: Sequence[float],
    n: int,
    eps: float,
    weighted: bool = True,
) -> RmsNormReference:
    partials = tuple(row_partials(row, n) for row in rows)
    scales = tuple(row_scale(item, n, eps) for item in partials)
    outputs = tuple(
        rmsnorm_outputs(row, weight, n, scale, weighted)
        for row, scale in zip(rows, scales)
    )
    return RmsNormReference(partials, scales, outputs)
