"""Source-policy capability table for PCC's one current collector.

The surviving ABI identifier is 0; the names/IDs of the former collectors
are retained separately for reading historical evidence, not advertised as
available runtime configurations. This table is not an execution receipt.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class GcBackendCapability:
    backend_id: int
    name: str
    production_default: bool
    concurrent: bool
    moving: bool
    uses_write_barrier: bool
    uses_read_barrier: bool
    uses_safepoints: bool
    notes: str


# Historical numeric labels only. They are deliberately not capability rows:
# old artifact/report vocabulary must not become a selectable backend again.
LEGACY_BACKEND_LABELS: tuple[tuple[int, str], ...] = (
    (0, "refcount-cycle"),
    (1, "incremental-tricolor"),
    (2, "concurrent-mark-sweep"),
    (3, "generational-minor-major"),
    (4, "colored-relocating"),
)

# These flags describe source policy, not a qualified performance result.
# concurrent means the one collector has a conditional concurrent full-cycle
# worker (mode 2 is the default, multiple registered mutators required).
# The barrier flags refer to the former tracing/relocating collector protocols,
# not to the absence of root/field access or ownership helpers.
BACKENDS: tuple[GcBackendCapability, ...] = (
    GcBackendCapability(
        0, "refcount-cycle", True, True, False, False, False, True,
        "One nonmoving reference-counting and tracing/cycle collector. "
        "The numeric ABI identifier and legacy label remain 0/refcount-cycle. "
        "Incremental full-cycle work and a conditional concurrent worker are "
        "parts of this collector, not other selectable backends. "
        "Source policy only; cross-platform execution is not evaluated here.",
    ),
)


def all_backends() -> tuple[GcBackendCapability, ...]:
    """Return the currently supported collector policy, not historical labels."""
    return BACKENDS


def by_id(backend_id: int) -> GcBackendCapability:
    """Find a current policy row; retired numeric IDs are not available."""
    for backend in BACKENDS:
        if backend.backend_id == backend_id:
            return backend
    raise KeyError(backend_id)


def production_backends() -> tuple[GcBackendCapability, ...]:
    """Compatibility name for the current source-default collector."""
    return tuple(b for b in BACKENDS if b.production_default)


def validate_capabilities() -> None:
    ids = [b.backend_id for b in BACKENDS]
    if ids != [0]:
        raise AssertionError(f"expected only surviving ABI backend 0, got {ids!r}")
    if production_backends() != BACKENDS:
        raise AssertionError("the sole collector must be the source default")
    current = by_id(0)
    if current.moving or current.uses_read_barrier or current.uses_write_barrier:
        raise AssertionError("retired moving/tracing barrier protocols must not be advertised")
    if not current.uses_safepoints or not current.concurrent:
        raise AssertionError("the one collector includes safepoints and conditional concurrent work")
    if tuple(backend_id for backend_id, _ in LEGACY_BACKEND_LABELS) != (0, 1, 2, 3, 4):
        raise AssertionError("historical numeric labels must remain separately identified")
