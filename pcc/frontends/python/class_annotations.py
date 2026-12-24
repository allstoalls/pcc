"""``C.__annotations__`` for the annotated names of a class statement.

A class keeps a function that evaluates its annotations when something first
reads them (PEP 649; Language Reference 8.8), in the class's own scope. The
lifter writes that function into the class body as a static method with
CPython's name, ``__annotate_func__``, when the module mentions a reader of
annotations (py_parse.reads_annotations). Other classes with annotations hold
``NotImplemented`` there, so a read from another module says that they were
not compiled (py_class_annotations.py). A protocol holds a tuple of the names:
its annotated names are members (typing._get_protocol_attrs).
"""

from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.py_ast import Assign, FuncDef, Name, StrLit, StrType, TupleExpr, TupleType
from pcc.frontends.python.type_parameters import rename_reads

ANNOTATE_FUNCTION = "__annotate_func__"
# CPython's set, in the class namespace, of the annotated statements that ran
# among those that a compound statement of the body holds.
_CONDITIONAL = "__conditional_annotations__"
_CLASS_VALUE = "__pcc_class_value_"
_RESULT = "__pcc_annotations"


def annotated_statements(body) -> list:
    """``(statement, order)`` of the annotated plain names of a class body as
    parsed. ``order`` numbers those inside a compound statement; it is -1 for
    a statement of the body itself."""
    out: list = []
    _collect(body, False, [0], out, False)
    return out


def note_conditional_annotations(body, line) -> None:
    """Make each compound statement of the class body record in the namespace
    which of its annotated statements ran. ``line`` is the class's: a body
    runs in the order of its lines."""
    out: list = []
    _collect(body, False, [0], out, True)
    if not out:
        return
    at = 0
    if body and isinstance(body[0], pp._Expr) and isinstance(body[0].expr, pp._Str):
        at = 1
    made = pp._Call(func=_name("set", line), args=[], line=line)
    body.insert(at, pp._Assign(target=_name(_CONDITIONAL, line), value=made, annotation=None, line=line))


def _is_annotated(statement) -> bool:
    return (isinstance(statement, pp._Assign) and statement.annotation is not None
            and statement.annotation != "walrus" and isinstance(statement.target, pp._Name))


def _collect(body, nested, count, out, note) -> None:
    index = 0
    while index < len(body or ()):
        statement = body[index]
        index += 1
        if _is_annotated(statement):
            order = -1
            if nested:
                order = count[0]
                count[0] = order + 1
                if note:
                    body.insert(index, _note(order, statement.line))
                    index += 1
            if nested or not note:
                out.append((statement, order))
        elif isinstance(statement, (pp._If, pp._While, pp._For)):
            _collect(statement.body, True, count, out, note)
            _collect(statement.else_body, True, count, out, note)
        elif isinstance(statement, pp._With):
            _collect(statement.body, True, count, out, note)
        elif isinstance(statement, pp._Try):
            _collect(statement.body, True, count, out, note)
            for handler in statement.handlers:
                _collect(handler[2], True, count, out, note)
            _collect(statement.else_body, True, count, out, note)
            _collect(statement.finally_body, True, count, out, note)


def _note(order, line):
    add = pp._Attr(obj=_name(_CONDITIONAL, line), name="add", line=line)
    return pp._Expr(expr=pp._Call(func=add, args=[_number(order, line)], line=line), line=line)


def annotate_function(node, statements, bound, texts):
    """The function to add to the class ``node`` for ``statements``.

    ``bound`` lists the names the class body binds, which its annotations
    read from the class. ``texts`` replaces the annotations by their source
    texts, for a module with ``from __future__ import annotations``.
    """
    line = node.line
    keys = []
    values = []
    conditional = False
    index = 0
    for statement, order in statements:
        keys.append(_text(mangle_private_name(node.name, statement.target.ident), line))
        values.append(statement.annotation if texts is None else _text(texts[index], line))
        if order >= 0:
            conditional = True
        index += 1
    body = [
        # VALUE is 1; formats past VALUE_WITH_FAKE_GLOBALS (2) are not
        # supported, as in CPython's own functions.
        pp._If(
            cond=pp._Compare(op=">", lhs=_name("format", line), rhs=_number(2, line), line=line),
            body=[pp._Raise(exc=_name("NotImplementedError", line), cause=None, line=line)],
            else_body=[], line=line,
        ),
    ]
    if texts is None:
        for name in rename_reads(values, bound, _CLASS_VALUE):
            body.append(_class_value(name, line))
    if not conditional:
        body.append(pp._Return(value=pp._Dict(keys=keys, values=values, line=line), line=line))
    else:
        body.append(_store(_name(_RESULT, line), pp._Dict(keys=[], values=[], line=line), line))
        index = 0
        for _statement, order in statements:
            item = pp._Subscript(obj=_name(_RESULT, line), idx=keys[index], line=line)
            stored = _store(item, values[index], line)
            if order >= 0:
                ran = pp._Attr(obj=_name("__class__", line), name=_CONDITIONAL, line=line)
                stored = pp._If(
                    cond=pp._Compare(op="in", lhs=_number(order, line), rhs=ran, line=line),
                    body=[stored], else_body=[], line=line,
                )
            body.append(stored)
            index += 1
        body.append(pp._Return(value=_name(_RESULT, line), line=line))
    return pp._FuncDef(
        name=ANNOTATE_FUNCTION, params=[("", "format", None, None)],
        body=body, line=line, decorators=[_name("staticmethod", line)], type_params=[],
    )


def lacks_annotate_function(body) -> bool:
    """Whether a lifted class body has annotations and no such function."""
    annotated = False
    for statement in body:
        if isinstance(statement, FuncDef) and statement.name == ANNOTATE_FUNCTION:
            return False
        if (isinstance(statement, Assign) and statement.annotation is not None
                and isinstance(statement.targets[0], Name)):
            annotated = True
    return annotated


def annotated_names(cd) -> TupleExpr:
    """The names a lifted class body annotates."""
    names = []
    for statement in cd.body:
        if isinstance(statement, Assign) and statement.annotation is not None:
            for target in statement.targets:
                if isinstance(target, Name):
                    names.append(StrLit(cd.span, StrType("str"), mangle_private_name(cd.name, target.ident)))
    return TupleExpr(cd.span, TupleType(name="tuple", elems=()), tuple(names))


def _class_value(name, line):
    """What ``name`` means in the class's scope: its attribute, or else the
    name around the class."""
    attributes = pp._Attr(obj=_name("__class__", line), name="__dict__", line=line)
    return _store(
        _name(_CLASS_VALUE + name, line),
        pp._Ternary(
            cond=pp._Compare(op="in", lhs=_text(name, line), rhs=attributes, line=line),
            then_expr=pp._Attr(obj=_name("__class__", line), name=name, line=line),
            else_expr=_name(name, line), line=line,
        ),
        line,
    )


def _store(target, value, line):
    return pp._Assign(target=target, value=value, annotation=None, line=line)


def _name(ident, line):
    return pp._Name(ident=ident, line=line)


def _number(value, line):
    return pp._Num(text=str(value), line=line, is_int=True)


def _text(value, line):
    return pp._Str(parts=((value, True),), line=line)
