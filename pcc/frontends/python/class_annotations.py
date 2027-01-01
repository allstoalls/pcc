"""``__annotations__`` for the annotated names of a class or a module.

A class keeps a function that evaluates its annotations when something first
reads them (PEP 649; Language Reference 8.8), in the class's own scope. The
lifter writes that function into the class body as a static method with
CPython's name, ``__annotate_func__``, when the module mentions a reader of
annotations (py_parse.reads_annotations). So does a module with annotated
names of its own. A future-annotations module instead writes strings into
its globals at the original statements. Other classes with annotations hold
``NotImplemented`` there, so a read from another module says that they were
not compiled (py_class_annotations.py). A protocol holds a tuple of the names:
its annotated names are members (typing._get_protocol_attrs).
"""

from __future__ import annotations

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.codegen.hoist_boxing import CLASS_NAMESPACE
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.py_ast import Assign, FuncDef, Name, StrLit, StrType, TupleExpr, TupleType
from pcc.frontends.python.type_parameter_names import written_name
from pcc.frontends.python.type_parameters import copied, in_class, rename_reads

ANNOTATE_FUNCTION = "__annotate_func__"
# CPython's set, in the class namespace, of the annotated statements that ran
# among those that a compound statement of the body holds.
CONDITIONAL = "__conditional_annotations__"
_CLASS_NAMES = "__pcc_class_names"
_CLASS_VALUE = "__pcc_class_value_"
_RESULT = "__pcc_annotations"
_FAKE_VALUE = "__pcc_fake_value_"
_FAKE_NAMES = "__pcc_fake_names"
_READER = "__pcc_annotation_name_"


def annotated_statements(body) -> list:
    """``(statement, order)`` of the annotated plain names of a class body as
    parsed. ``order`` numbers those inside a compound statement; it is -1 for
    a statement of the body itself."""
    out: list = []
    _collect(body, False, [0], out, None)
    return out


def declares_only(body) -> bool:
    """Whether a class body as parsed has nothing but annotations of names and
    a docstring, like that of a typed dictionary."""
    at = 1 if isinstance(body[0], pp._Expr) and isinstance(body[0].expr, pp._Str) else 0
    for statement in body[at:]:
        if not _is_annotated(statement) or statement.has_value:
            return False
    return True


def note_conditional_annotations(body, line) -> None:
    """Make each compound statement of a class or module body record in the
    namespace which of its annotated statements ran. ``line`` is the class's: a
    body runs in the order of its lines."""
    out: list = []
    _collect(body, False, [0], out, _note)
    if not out:
        return
    made = pp._Call(func=_name("set", line), args=[], line=line)
    body.insert(first_statement(body), _store(_name(CONDITIONAL, line), made, line))


def first_statement(body) -> int:
    """The index in a parsed body after its docstring and future imports."""
    index = 0
    if body and isinstance(body[0], pp._Expr) and isinstance(body[0].expr, pp._Str):
        index = 1
    while index < len(body) and isinstance(body[index], pp._ImportFrom) and body[index].module == "__future__":
        index += 1
    return index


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
            if note is not None:
                extra = note(statement, order)
                if extra is None:
                    continue
                body.insert(index, extra)
                index += 1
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


def store_module_annotations(body, line, render) -> None:
    """SETUP_ANNOTATIONS and STORE_SUBSCR for postponed module annotations.

    An initializer can fail, a branch may not run and code can replace the
    mapping between stores. Resolve the current mapping after each statement.
    """
    def write(statement, order):
        at = statement.line
        item = pp._Subscript(obj=_name("__annotations__", at),
                             idx=_text(statement.target.ident, at), line=at)
        return _store(item, _text(render(statement.annotation), at), at)

    _collect(body, False, [0], [], write)
    body.insert(first_statement(body), _store(
        _name("__annotations__", line), pp._Dict(keys=[], values=[], line=line), line))


def _note(statement, order):
    if order < 0:
        return None
    line = statement.line
    add = pp._Attr(obj=_name(CONDITIONAL, line), name="add", line=line)
    return pp._Expr(expr=pp._Call(func=add, args=[_number(order, line)], line=line), line=line)


def annotate_function(node, statements, bound, texts, shared=None):
    """The function to add to the class ``node`` for ``statements``.

    ``bound`` lists the names the class body binds, which its annotations
    read from the class. ``texts`` replaces the annotations by their source
    texts, for a module with ``from __future__ import annotations``.
    ``shared`` is that of with_fake_globals.
    """
    line = node.line
    keys = [mangle_private_name(node.name, statement.target.ident) for statement, _order in statements]
    ran = pp._Subscript(obj=_name(_CLASS_NAMES, line), idx=_text(CONDITIONAL, line), line=line)
    values = _annotation_values(statements, texts, line)
    before = []
    reads = any(order >= 0 for _statement, order in statements)
    if texts is None:
        values = in_class(values, node.name)
        bound = [mangle_private_name(node.name, name) for name in bound]
        before = with_fake_globals(
            values, lambda name: _class_read(name, line) if name in bound else _name(name, line),
            lambda shown: _returned(statements, keys, shown, ran, line), line, shared)
        for name in rename_reads(values, bound, _CLASS_VALUE):
            before.append(_class_value(name, line))
            reads = True
    if reads:
        names = pp._Call(func=_name(CLASS_NAMESPACE, line), args=[_name("__class__", line)], line=line)
        before.insert(0, _store(_name(_CLASS_NAMES, line), names, line))
    return _annotate_definition(
        ANNOTATE_FUNCTION, before + _returned(statements, keys, values, ran, line),
        [_name("staticmethod", line)], line)


def class_annotation_texts(node, statements, texts):
    """``__annotations__ = {...}`` for the class ``node`` of a module with
    ``from __future__ import annotations``, whose body holds the mapping
    itself: a metaclass finds it in the namespace."""
    line = node.line
    keys = [_text(mangle_private_name(node.name, statement.target.ident), line) for statement, _order in statements]
    return _store(_name("__annotations__", line), pp._Dict(
        keys=keys, values=[_text(text, line) for text in texts], line=line), line)


def module_annotate_function(statements, shared=None):
    """``__annotate__`` of a module for its annotated ``statements``.
    ``shared`` is that of with_fake_globals."""
    line = statements[0][0].line
    keys = [statement.target.ident for statement, _order in statements]
    ran = _name(CONDITIONAL, line)
    values = [statement.annotation for statement, _order in statements]
    before = with_fake_globals(
        values, lambda name: _name(name, line),
        lambda shown: _returned(statements, keys, shown, ran, line), line, shared)
    return _annotate_definition("__annotate__", before + _returned(statements, keys, values, ran, line), [], line)


def evaluate_function(name, value, reads, line, owner=""):
    """``def name(format=1)`` that returns ``value``, the bound, constraints or
    default of a type parameter or the value of a ``type`` statement. With
    ``reads`` it can give the source text too (annotationlib)."""
    def build(shown):
        return [pp._Return(value=shown[0], line=line)]

    def read(ident):
        if not owner:
            return _name(ident, line)
        key = mangle_private_name(owner, written_name(ident))
        mapping = _name("_pcc_annotation_namespace", line)
        fallback = mangle_private_name(owner, ident)
        # A class namespace stores raw descriptors. getattr would bind them
        # or consult the bases, neither of which is a lexical name lookup.
        return pp._Ternary(
            cond=pp._Compare(op="in", lhs=_text(key, line), rhs=mapping, line=line),
            then_expr=pp._Subscript(obj=mapping, idx=_text(key, line), line=line),
            else_expr=_name(fallback, line), line=line,
        )

    before = with_fake_globals([value], read, build, line) if reads else []
    if owner:
        # Substitute at the read site so short-circuit operands stay lazy.
        # rename_reads understands lambda bodies and comprehension scopes.
        names = {}
        copied(value, names)
        replacements = {}
        for ident in rename_reads([value], list(names), _CLASS_VALUE):
            replacements[_CLASS_VALUE + ident] = read(ident)
        value = copied(value, {}, replacements)
    made = _annotate_definition(name, before + build([value]), [], line)
    if owner:
        made.params = [("", "format", None, None), ("", "_pcc_annotation_namespace", None, None)]
    else:
        made.params = [("", "format", None, _number(1, line))]
    return made


def _annotation_values(statements, texts, line) -> list:
    if texts is None:
        return [statement.annotation for statement, _order in statements]
    return [_text(text, line) for text in texts]


def _annotate_definition(name, body, decorators, line):
    # VALUE is 1; formats past VALUE_WITH_FAKE_GLOBALS (2) are not supported,
    # as in CPython's own functions.
    refuse = pp._If(
        cond=pp._Compare(op=">", lhs=_name("format", line), rhs=_number(2, line), line=line),
        body=[pp._Raise(exc=_name("NotImplementedError", line), cause=None, line=line)],
        else_body=[], line=line,
    )
    return pp._FuncDef(
        name=name, params=[("", "format", None, None)], body=[refuse] + body, line=line,
        decorators=decorators, type_params=[],
    )


def _returned(statements, names, values, ran, line) -> list:
    """The statements that return the ``values`` by name: of a statement in a
    compound statement only if its number is in the set ``ran``."""
    keys = [_text(name, line) for name in names]
    if all(order < 0 for _statement, order in statements):
        return [pp._Return(value=pp._Dict(keys=keys, values=values, line=line), line=line)]
    out = [_store(_name(_RESULT, line), pp._Dict(keys=[], values=[], line=line), line)]
    index = 0
    for _statement, order in statements:
        item = pp._Subscript(obj=_name(_RESULT, line), idx=keys[index], line=line)
        stored = _store(item, values[index], line)
        if order >= 0:
            stored = pp._If(
                cond=pp._Compare(op="in", lhs=_number(order, line), rhs=ran, line=line),
                body=[stored], else_body=[], line=line,
            )
        out.append(stored)
        index += 1
    out.append(pp._Return(value=_name(_RESULT, line), line=line))
    return out


def with_fake_globals(values, value_of, build, line, shared=None) -> list:
    """The part of an annotate function that annotationlib calls for the
    formats that need no value for each name (annotationlib._FakeGlobals).

    It reads the names of ``values``, which nothing has renamed yet, into
    variables of its own: ``value_of(name)`` is the expression of a name's
    value, and annotationlib's object gives another for a name without one.
    ``build`` makes the statements that return the annotations from the
    renamed values. ``shared`` gives the module's reader of a name that means
    the same everywhere in the module (name_reader), or None: a module has
    few such names and reads them in many annotations.
    """
    names: dict = {}
    renamed = copied(values, names)
    read = rename_reads(renamed, list(names), _FAKE_VALUE, True)
    if not read:
        return []
    source = _name(_FAKE_NAMES, line)
    body = []
    for name in read:
        variable = _name(_FAKE_VALUE + name, line)
        value = value_of(name)
        reader = None
        if shared is not None and isinstance(value, pp._Name) and value.ident == name:
            reader = shared(name)
        if reader is not None:
            given = pp._Call(func=_name(reader, line), args=[source, _name("format", line)], line=line)
            body.append(_store(variable, given, line))
            continue
        given = pp._Subscript(obj=source, idx=_text(written_name(name), line), line=line)
        body.append(pp._If(
            cond=pp._Attr(obj=_name("format", line), name="every", line=line),
            body=[_store(variable, given, line)],
            else_body=[pp._Try(
                body=[_store(variable, value, line)],
                handlers=[(_name("NameError", line), None, [_store(variable, given, line)])],
                else_body=[], finally_body=[], line=line,
            )],
            line=line,
        ))
    return [
        _store(source, pp._Call(
            func=_name("getattr", line), args=[_name("format", line), _text("_pcc_names", line), pp._None(line=line)],
            line=line,
        ), line),
        pp._If(
            cond=pp._Compare(op="is not", lhs=source, rhs=pp._None(line=line), line=line),
            body=body + build(renamed), else_body=[], line=line,
        ),
    ]


def name_reader(name, line):
    """``def reader(names, format)``: what a variable of the module or a
    builtin has for annotationlib, which is the object of ``names`` where
    ``format.every`` asks for one or the name has no value."""
    given = pp._Return(value=pp._Subscript(obj=_name("names", line), idx=_text(name, line), line=line), line=line)
    return pp._FuncDef(
        name=_READER + name, params=[("", "names", None, None), ("", "format", None, None)],
        body=[
            pp._If(
                cond=pp._UnaryOp(op="not", operand=pp._Attr(obj=_name("format", line), name="every", line=line), line=line),
                body=[pp._Try(
                    body=[pp._Return(value=_name(name, line), line=line)],
                    handlers=[(_name("NameError", line), None, [pp._Pass(line=line)])],
                    else_body=[], finally_body=[], line=line,
                )],
                else_body=[], line=line,
            ),
            given,
        ],
        line=line, decorators=[], type_params=[],
    )


def name_reader_of(name) -> str:
    """The name of name_reader's function for ``name``."""
    return _READER + name


def lacks_annotate_function(body) -> bool:
    """Whether a lifted class body has annotations and neither such a
    function nor the mapping itself."""
    annotated = False
    for statement in body:
        if isinstance(statement, FuncDef) and statement.name == ANNOTATE_FUNCTION:
            return False
        if (isinstance(statement, Assign) and isinstance(statement.targets[0], Name)
                and statement.targets[0].ident == "__annotations__"):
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
    return _store(_name(_CLASS_VALUE + name, line), _class_read(name, line), line)


def _class_read(name, line):
    """What ``name`` means in the class's scope: the value its namespace has,
    which an attribute access would bind, or else the name around the class."""
    names = _name(_CLASS_NAMES, line)
    return pp._Ternary(
        cond=pp._Compare(op="in", lhs=_text(name, line), rhs=names, line=line),
        then_expr=pp._Subscript(obj=names, idx=_text(name, line), line=line),
        else_expr=_name(name, line), line=line,
    )


def _store(target, value, line):
    return pp._Assign(target=target, value=value, annotation=None, line=line)


def _name(ident, line):
    return pp._Name(ident=ident, line=line)


def _number(value, line):
    return pp._Num(text=str(value), line=line, is_int=True)


def _text(value, line):
    return pp._Str(parts=((value, True),), line=line)
