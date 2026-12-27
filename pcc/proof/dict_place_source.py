"""How the runtime takes a value from an entry of a dict that it noted.

Written by ``python -m pcc.proof.extract_dict_place``. Do not edit: change the
runtime and write it again. Keys and values are objects; 0 is no object.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Data, Nat


class Entry(Data):
    pass


@dataclass(frozen=True)
class Put(Entry):
    key: Nat
    value: Nat


def at_place(entries: list[Entry], key: Nat, place: Nat) -> Nat:
    """``pcc_dict_value_at_place``."""
    match entries:
        case []:
            return 0
        case [entry, *rest]:
            match place:
                case 0:
                    return entry.value if entry.key == key else 0
                case _:
                    return at_place(rest, key, place - 1)
