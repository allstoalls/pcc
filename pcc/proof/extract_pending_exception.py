"""Read what the runtime answers to compiled code that asks for a pending exception.

``python -m pcc.proof.extract_pending_exception`` reads ``py_err_occurred`` and
the backend's table of such predicates and prints
``pcc/proof/pending_exception_source.py``. A test repeats this.

This translator is trusted. It takes a function whose body is a run of
``if <a word or a slot> is 0: return <number>`` and a last ``return <number>``:
such a body calls nothing and writes nothing. The first word must be the one
that the table names for the function.
"""
from __future__ import annotations

import ast
import os
import re
import sys

from pcc.backend.self_backend_call_flags import ZERO_WHILE_CLEAR
from pcc.proof.extract_sole_thread import RUNTIME, without_text

FILE = "py_substrate.py"
NAME = "py_err_occurred"
COUNT = re.compile(r"atomic_load_i64\(global_addr\('(\w+)'\), (\d+), 'relaxed'\) == 0")
SLOT = "ptr_is_null(global_load_ptr('py_tls_current_exc_storage'))"
HEADER = '''"""What compiled code asks after a call that may raise, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_pending_exception``. Do not edit:
change the runtime and write it again.
"""
from __future__ import annotations

from pcc.proof.runtime import Bool, Nat


def py_err_occurred(count: Nat, pending: Bool) -> Nat:
    """``count`` is the word of ``{symbol}`` at byte {offset}, as it is read
    here; ``pending``: this thread's slot holds an exception."""
'''


class Unsupported(Exception):
    pass


def number(statement):
    if isinstance(statement, ast.Return) and isinstance(statement.value, ast.Constant) and type(statement.value.value) is int:
        return statement.value.value
    raise Unsupported(ast.unparse(statement))


def translate(root=RUNTIME, table=ZERO_WHILE_CLEAR):
    if list(table) != [NAME]:
        raise Unsupported(f"the table's functions: {list(table)}")
    with open(os.path.join(root, FILE), encoding="utf-8") as handle:
        module = ast.parse(handle.read(), FILE)
    found = [node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == NAME]
    if len(found) != 1 or found[0].args.args:
        raise Unsupported(NAME)
    body = without_text(found[0].body)
    lines, place = [], None
    for index, statement in enumerate(body[:-1]):
        if not isinstance(statement, ast.If) or statement.orelse or len(statement.body) != 1:
            raise Unsupported(ast.unparse(statement))
        test, answer = ast.unparse(statement.test), number(statement.body[0])
        counted = COUNT.fullmatch(test)
        if counted and index == 0:
            place = counted[1], int(counted[2])
            lines.append(f"    if count == 0:\n        return {answer}")
        elif test == SLOT:
            lines.append(f"    if not pending:\n        return {answer}")
        else:
            raise Unsupported(test)
    if place != table[NAME]:
        raise Unsupported(f"{NAME} asks {place} first, the backend {table[NAME]}")
    lines.append(f"    return {number(body[-1])}")
    return HEADER.format(symbol=place[0], offset=place[1]) + "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.stdout.write(translate())
