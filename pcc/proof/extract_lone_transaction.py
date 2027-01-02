"""Read when the runtime takes and releases the lock of a container.

``python -m pcc.proof.extract_lone_transaction`` reads the container locks of
``freestanding_thread_kernel_pthread.py`` and prints
``pcc/proof/lone_transaction_source.py``. A test repeats this.

This translator is trusted. Each of the functions has to ask ``pcc_one_runs``
as its first statement and to leave there when it is 1, and a lock and an unlock
count the transaction; what follows is the
lock as it was, and is not read.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_one_runs import gate

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "freestanding_thread_kernel_pthread.py"
#: The word, and what the lock and the unlock do in its place (extract_one_runs.py).
ASKS = "if load_i32(global_addr('pcc_one_runs'), 0) != 0:\n"
INSTEAD = {"takes": gate(1), "takes_both": gate(1), "releases": gate(-1), "releases_both": gate(-1), "waits": ASKS + "    return"}
#: The lock words, by any name that the file has for them.
WORDS = ("_container_stripe_word", "_container_stripe", "pcc_container_lock_stripes")
FUNCTIONS = (
    ("takes", "pcc_container_lock"), ("releases", "pcc_container_unlock"),
    ("takes_both", "pcc_container_lock_pair"), ("releases_both", "pcc_container_unlock_pair"),
    ("waits", "pcc_container_lock_drain"),
)
#: The other places of the file that name the lock words: their definition and address.
OWNERS = {"_container_stripe_word", "_container_stripe"}


class Unsupported(Exception):
    pass


def names_a_word(node):
    return any(
        isinstance(part, ast.Constant) and part.value in WORDS or isinstance(part, ast.Name) and part.id in WORDS for part in ast.walk(node)
    )


def translate(root=RUNTIME):
    with open(os.path.join(root, SOURCE), encoding="utf-8") as handle:
        functions = {item.name: item for item in ast.parse(handle.read(), SOURCE).body if isinstance(item, ast.FunctionDef)}
    parts = [HEADER]
    known = {name for _, name in FUNCTIONS}
    for name, function in functions.items():
        if name not in known and name not in OWNERS and names_a_word(function):
            raise Unsupported(name)
    for title, name in FUNCTIONS:
        body = functions[name].body
        if isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
            body = body[1:]
        first = ast.unparse(body[0])
        gated = first == INSTEAD[title]
        if first.startswith(ASKS) and not gated:
            raise Unsupported(name)
        parts.append(f'\n\ndef {title}(alone: Bool) -> Bool:\n    """``{name}``."""\n    return {"not alone" if gated else "True"}\n')
    return "".join(parts)


HEADER = '''"""When the runtime takes and releases the lock of a container, translated from its source.

Written by ``python -m pcc.proof.extract_lone_transaction``. Do not edit: change
the runtime and write it again. ``alone`` says that ``pcc_one_runs`` is 1. Each
function answers whether it gets to the lock words.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
