"""The program of the functional layer for one Scheme file."""
from pcc.ir.functional import Call, Int, Lambda, Make, Primitive, Program, Switch, Text, Var

from . import parse_source
from .expansion import CELL, EMPTY, FALSE, PAIR, UNBOUND, Expander, Variable
from .library import CAPTURING, CONTINUATIONS, DIRECT, FORMS, INLINE, RAISING, SOURCE
from .syntax import Scope


class ProgramExpander(Expander):
    def call_library(self, name, *arguments):
        return Call(self.library(name), arguments)

    def symbol_text(self):
        """The function that gives the text of a symbol of the source, or #f."""
        cases = tuple((("int", index), Text(name.encode("latin-1", "replace")))
                      for name, index in self.symbols.items())
        return Lambda(("index",), Switch(Var("index"), cases, FALSE), "symbol-text")

    def finish(self):
        """All definitions in order. Variables with cells exist from the start."""
        cells, result = {}, []
        for scope in (self.base, self.user):
            for variable in scope.names.values():
                if isinstance(variable, Variable) and variable.is_global and (variable.cell or not variable.defined):
                    if not variable.defined and variable.key in self.supplied:
                        continue
                    cells[variable.key] = Make(CELL, (UNBOUND,))
        for variable, code in self.definitions:
            term = code.build()
            if variable is None:
                result.append((None, term))
            elif variable.key in cells:
                result.append((None, Primitive("assign_field", (variable.place(), Int(0), term))))
            else:
                result.append((variable.key, term))
        names = [(key, self.symbol_text()) for key in self.supplied]
        return (*names, *cells.items(), *result)


def mentions(nodes, names):
    pending = list(nodes)
    while pending:
        node = pending.pop()
        if node.kind == "symbol" and node.value in names:
            return True
        pending.extend(node.children)
    return False


def elaborate(text, filename):
    tree = parse_source(text, filename)
    base = Scope()
    base.names.update(FORMS)
    expander = ProgramExpander(base)
    expander.internal = True
    # The library calls this function, which exists when every symbol is known.
    names = base.names["symbol-text"] = expander.fresh("symbol-text", True)
    expander.supplied = {names.key}
    raising = CAPTURING if mentions(tree.children, CONTINUATIONS) else DIRECT
    expander.program(parse_source(SOURCE + raising + RAISING, "library.ss").children, base)
    for name, inline in INLINE.items():
        base.names[name].inline = inline
    expander.locked = {name: value for name, value in base.names.items() if isinstance(value, Variable)}
    expander.internal = False
    user = expander.scope = expander.user = Scope(base)
    expander.program(tree.children, user)
    return Program(expander.finish(), pair=PAIR, empty=EMPTY, failure_status=255,
                   arity_message=b"Exception: incorrect argument count in a call\n",
                   call_message=b"Exception: attempt to apply non-procedure\n")
