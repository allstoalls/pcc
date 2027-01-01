"""Which functions of an inferred module return another type than annotated."""
from pcc.frontends.python.py_ast import ClassDef, FuncDef, Name, Return
from pcc.frontends.python.return_hints import RETURNED_OBJECT


def hinted_functions(module) -> list[str]:
    """The names of the functions whose annotation is only a hint for a value
    that they return, in the order of the text."""
    found = []

    def read(body, owner):
        for stmt in body:
            if isinstance(stmt, FuncDef):
                read(stmt.body, stmt.name)
                continue
            if isinstance(stmt, ClassDef):
                read(stmt.body, owner)
                continue
            if (isinstance(stmt, Return) and isinstance(stmt.value, Name) and stmt.value.ident == RETURNED_OBJECT
                    and owner not in found):
                found.append(owner)
            for name in ("body", "else_body", "finally_body"):
                read(getattr(stmt, name, ()), owner)
            for handler in getattr(stmt, "handlers", ()):
                read(handler.body, owner)

    read(module.body, "")
    return found
