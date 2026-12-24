"""The base library, written in Haskell.

It is one module. `library_modules.EXPORTS` says which names a module such as
`Data.List` shows. `foreign import prim` names an operation of the functional
layer, whose arguments are evaluated first. An action is a function of the
state of the world, whose parameter is always called `world`.
"""
from . import library_actions, library_base, library_data, library_handles, library_numbers, library_text

_LETTERS = "abcdefghijklmno"


def _tuples(size):
    """The instances of the tuples of one size."""
    names, others = _LETTERS[:size], [name + "'" for name in _LETTERS[:size]]
    type_, left, right = ("(" + ", ".join(part) + ")" for part in (names, names, others))

    def context(klass):
        return "(" + ", ".join(f"{klass} {name}" for name in names) + ")"
    pairs = list(zip(names, others))
    order = f"compare {pairs[-1][0]} {pairs[-1][1]}"
    for a, b in reversed(pairs[:-1]):
        order = f"thenCompare (compare {a} {b}) ({order})"
    return f"""
instance {context("Eq")} => Eq {type_} where {left} == {right} = {" && ".join(f"{a} == {b}" for a, b in pairs)}
instance {context("Ord")} => Ord {type_} where compare {left} {right} = {order}
instance {context("Show")} => Show {type_} where showsPrec _ {left} = showTuple [{", ".join("shows " + a for a in names)}]
"""


# The instances of larger tuples, each size loaded when a program needs one.
TUPLES = {f"Pcc.Tuple{size}": f"module Pcc.Tuple{size} where\nimport Pcc.Base{_tuples(size)}" for size in range(8, 16)}
SOURCE = "\n".join([library_base.TEXT, library_numbers.TEXT, library_text.TEXT, library_data.TEXT, library_actions.TEXT,
                    library_handles.TEXT, *map(_tuples, range(2, 8))])
