"""Effect checks are necessary but do not establish dominance or equivalence."""

from .model import SCHEMAS


def permits(action: str, opcode: str) -> bool:
    """Only proven pure operations qualify. Arguments define the external ABI
    and parameters the edges into their block."""
    if action not in ("erase", "duplicate", "move"):
        raise ValueError(f"unknown transformation {action!r}")
    schema = SCHEMAS.get(opcode)
    return schema is not None and schema.effects == frozenset() and opcode not in ("arg", "param")
