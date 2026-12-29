"""The object for the C functions whose result is a structure."""

from .c_library_names import division_ir
from .owned_object_emit import emit_owned_object


def division_object(target: str) -> bytes:
    """An object with DIVISIONS for a target."""
    return emit_owned_object(division_ir(target), target)
