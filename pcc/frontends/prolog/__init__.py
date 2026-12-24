"""The Prolog frontend: README.md says what it reads and what `lowering` compiles."""
from pcc.frontends.prolog.operators import Operator
from pcc.frontends.prolog.reader import Reader, module_operators

__all__ = ["Operator", "module_operators", "parse_source"]


def parse_source(text, filename, libraries=None):
    """The tree of a Prolog file.

    `libraries` maps the spelling of an imported file, such as "library(lists)",
    to its exported operators or to its source text; only its `get` is used.
    The operators of a file without an entry stay unknown: the value of the tree
    names these files, and a clause that then does not read fails with the code
    prolog.unsupported.unknown-imported-operators.
    """
    return Reader(text, filename, libraries).program()
