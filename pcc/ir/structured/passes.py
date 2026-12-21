"""Explicit ordered passes. No registrations in the default frontend pipeline."""

from dataclasses import dataclass

from .model import Function, verify
from .rewrite import fold_constants, identities, rewrite


@dataclass(frozen=True)
class PassEvent:
    name: str
    changed: bool


PATTERNS = {"identities": identities, "fold-constants": fold_constants}


def run(function: Function, names: tuple[str, ...]) -> tuple[Function, tuple[PassEvent, ...]]:
    verify(function)
    for name in names:
        if name not in PATTERNS:
            raise ValueError(f"unknown structured pass {name!r}")
    events = []
    for name in names:
        updated = rewrite(function, PATTERNS[name])
        events.append(PassEvent(name, updated != function))
        function = updated
    return function, tuple(events)
