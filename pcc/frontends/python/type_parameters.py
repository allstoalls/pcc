"""Type parameters and ``type`` statements, Python reference 8.10 and 7.14.

``def f[T]``, ``class C[T]`` and ``type A[T] = ...`` open an annotation scope:
their type parameters are visible in the annotations, the bases and the body,
hide outer names, and are no attributes of an enclosing class. The rewrite
works on the parser's tree, before lifting:

* Each parameter becomes a variable of the enclosing function or module with a
  name no program writes, and every use that the scope rules lead to it is
  renamed. The variable holds a ``typing.TypeVar``. Where only annotations
  that nothing evaluates name it, there is no variable.
* A class gets ``Generic[T]`` as its last base and ``__type_params__``.
* An alias becomes a ``typing.TypeAliasType`` (pcc/stdlib/_typing.py).
* Bounds, constraints, defaults and alias values are functions of a format,
  as an ``__annotate__`` is (class_annotations.with_fake_globals), called when
  first read.

A function carries ``__type_params__`` only in a module that names that
attribute, and only when it has no decorator. Variables of a definition that
runs again are assigned again.
"""

from __future__ import annotations

from copy import copy

from pcc.frontends.python import py_parse as pp
from pcc.frontends.python.private_names import mangle_private_name
from pcc.frontends.python.type_parameter_names import (
    ALIAS, CLASS_CELL, CLASS_EVALUATOR, EVALUATOR, GENERIC, LIST_PARAMETER, PARAMETER, PREFIX,
)

_LIST_KINDS = ("ParamSpec", "TypeVarTuple")


class _Variable:
    """One type parameter: its hidden name and whether something evaluates it."""

    def __init__(self, name: str, parameter) -> None:
        self.name = name
        self.parameter = parameter
        self.evaluated = False


class _Rewrite:
    def __init__(self, reads: bool, collect) -> None:
        self.reads = reads
        self.collect = collect
        self.count = 0
        self.in_annotation = 0
        self.uses_generic = False
        self.uses_typing = False
        self.uses_lists = False
        self.uses_class_scope = False
        self.qualifier = ""  # what __qualname__ has before the name of a definition here

    # -- names -----------------------------------------------------------------

    def without(self, env: dict, names) -> dict:
        hidden = False
        for name in names:
            if name in env:
                hidden = True
        if not hidden:
            return env
        out = {}
        for name in env:
            if name not in names:
                out[name] = env[name]
        return out

    def bound_by(self, params, body) -> dict:
        """The names a function body binds or declares global or nonlocal."""
        bindings: dict = {}
        declared: list = []
        if body:
            self.collect(body, bindings, declared)
        for param in params or ():
            if param[1]:
                bindings[param[1]] = ""
        # Each declaration is the name and whether it is global.
        for declaration in declared:
            bindings[declaration[0]] = ""
        return bindings

    def targets(self, target, names: dict) -> None:
        if isinstance(target, pp._Name):
            names[target.ident] = ""
        elif isinstance(target, (pp._Tuple, pp._List)):
            for element in target.elems:
                self.targets(element, names)
        elif isinstance(target, pp._Starred):
            self.targets(target.value, names)

    # -- expressions -----------------------------------------------------------

    def annotation(self, node, env: dict) -> None:
        self.in_annotation += 1
        self.expr(node, env, env)
        self.in_annotation -= 1

    def exprs(self, nodes, env: dict, inner: dict) -> None:
        for node in nodes:
            self.expr(node, env, inner)

    def expr(self, node, env: dict, inner: dict) -> None:
        """Rename the uses in ``node``. ``inner`` is what functions nested in it
        see: a class body's own names are not theirs."""
        if node is None or not env and not inner:
            return
        if isinstance(node, pp._Name):
            variable = env.get(node.ident)
            if variable is not None:
                if self.reads or not self.in_annotation:
                    variable.evaluated = True
                node.ident = variable.name
        elif isinstance(node, pp._Attr):
            self.expr(node.obj, env, inner)
        elif isinstance(node, pp._Call):
            self.expr(node.func, env, inner)
            self.arguments(node.args, env, inner)
        elif isinstance(node, pp._Subscript):
            self.expr(node.obj, env, inner)
            self.expr(node.idx, env, inner)
        elif isinstance(node, pp._Slice):
            self.expr(node.lo, env, inner)
            self.expr(node.hi, env, inner)
            self.expr(node.step, env, inner)
        elif isinstance(node, (pp._List, pp._Tuple, pp._Set)):
            self.exprs(node.elems, env, inner)
        elif isinstance(node, (pp._BinOp, pp._Compare)):
            self.expr(node.lhs, env, inner)
            self.expr(node.rhs, env, inner)
        elif isinstance(node, pp._UnaryOp):
            self.expr(node.operand, env, inner)
        elif isinstance(node, pp._BoolOp):
            self.exprs(node.values, env, inner)
        elif isinstance(node, pp._Dict):
            self.exprs(node.keys, env, inner)
            self.exprs(node.values, env, inner)
        elif isinstance(node, pp._DictCompElt):
            self.expr(node.key, env, inner)
            self.expr(node.value, env, inner)
        elif isinstance(node, pp._Ternary):
            self.expr(node.cond, env, inner)
            self.expr(node.then_expr, env, inner)
            self.expr(node.else_expr, env, inner)
        elif isinstance(node, (pp._Starred, pp._Yield, pp._Await)):
            self.expr(node.value, env, inner)
        elif isinstance(node, pp._Lambda):
            self.defaults(node.params, env, inner)
            body = self.without(inner, self.bound_by(node.params, ()))
            self.expr(node.body, body, body)
        elif isinstance(node, pp._Comp):
            self.comprehension(node, env, inner)
        elif isinstance(node, (pp._FString, pp._TString)):
            self.exprs(node.parts, env, inner)
        elif isinstance(node, (pp._FStringFormat, pp._TStringField)):
            self.expr(node.expr, env, inner)
            self.expr(node.spec, env, inner)
        elif isinstance(node, pp._Assign):
            # An assignment expression, or the inner part of ``a = b = value``.
            self.assign(node, env, inner)

    def arguments(self, args, env: dict, inner: dict) -> None:
        for argument in args:
            if isinstance(argument, tuple):
                self.expr(argument[2], env, inner)
            else:
                self.expr(argument, env, inner)

    def comprehension(self, node, env: dict, inner: dict) -> None:
        first = True
        own = env
        nested = inner
        for target, source, conditions in node.generators:
            self.expr(source, own, nested)
            if first:
                own = inner
                first = False
            names: dict = {}
            self.targets(target, names)
            own = self.without(own, names)
            nested = own
            self.expr(target, own, nested)
            self.exprs(conditions, own, nested)
        self.expr(node.elt, own, nested)

    def defaults(self, params, env: dict, inner: dict) -> None:
        for param in params or ():
            if len(param) == 4 and param[3] is not None:
                self.expr(param[3], env, inner)

    def assign(self, node, env: dict, inner: dict) -> None:
        self.expr(node.target, env, inner)
        if node.annotation is not None:
            self.annotation(node.annotation, env)
        self.expr(node.value, env, inner)

    # -- parameters ------------------------------------------------------------

    def declare(self, parameters, env: dict) -> tuple:
        """The variables of a parameter list and the names in scope with them."""
        inside = dict(env)
        variables = []
        for parameter in parameters:
            self.count += 1
            variable = _Variable(f"{PREFIX}{self.count}_{parameter.name}", parameter)
            variables.append(variable)
            inside[parameter.name] = variable
        return variables, inside

    def later(self, node, env: dict, class_scope: dict, line: int, out: list):
        """The name of a function that evaluates ``node`` in the scope around
        the definition; ``out`` gets its ``def``."""
        if node is None:
            return pp._None(line=line)
        self.expr(node, env, env)
        from pcc.frontends.python.class_annotations import evaluate_function

        self.count += 1
        name = EVALUATOR + str(self.count)
        owner = class_scope.get("owner", "")
        out.append(evaluate_function(name, node, self.reads, line, owner))
        if not owner:
            return _name(name, line)
        # Bind the cell, not the class name. A decorator may replace the
        # class, and a later execution of this statement has its own cell.
        self.uses_class_scope = True
        cell = class_scope.setdefault("cell", CLASS_CELL + str(self.count))
        return _call(CLASS_EVALUATOR, [_name(name, line), _name(cell, line)], line)

    def assignments(self, variables, env: dict, class_scope: dict) -> list:
        """``T = _type_parameter("T", bound, constraints, default)`` for each
        variable that something evaluates."""
        out = []
        changed = True
        made: dict = {}
        # A bound read at run time may name another parameter of the list.
        while changed:
            changed = False
            for variable in variables:
                if not variable.evaluated or variable.name in made:
                    continue
                changed = True
                parameter = variable.parameter
                line = parameter.line
                made[variable.name] = []
                if parameter.kind in _LIST_KINDS:
                    default = self.later(parameter.default_value, env, class_scope, line, made[variable.name])
                    args = [_text(parameter.kind, line), _text(parameter.name, line), default]
                    self.uses_lists = True
                    made[variable.name].append(_assign(variable.name, _call(LIST_PARAMETER, args, line), line))
                    continue
                bound = parameter.bound
                constraints = None
                if isinstance(bound, pp._Tuple):
                    constraints = bound
                    bound = None
                args = [
                    _text(parameter.name, line),
                    self.later(bound, env, class_scope, line, made[variable.name]),
                    self.later(constraints, env, class_scope, line, made[variable.name]),
                    self.later(parameter.default_value, env, class_scope, line, made[variable.name]),
                ]
                self.uses_typing = True
                made[variable.name].append(_assign(variable.name, _call(PARAMETER, args, line), line))
        for variable in variables:
            if variable.name in made:
                out.extend(made[variable.name])
        return out

    # -- statements ------------------------------------------------------------

    def block(self, body, env: dict, inner: dict, hoisted, class_scope: dict) -> list:
        """The statements of ``body``. A class body passes the list its hidden
        variables go to in ``hoisted``; other bodies keep their own."""
        out: list = []
        before = out if hoisted is None else hoisted
        for statement in body or ():
            self.statement(statement, env, inner, before, hoisted, class_scope, out)
        return out

    def function(self, node, env: dict, inner: dict, before: list, class_scope: dict, out: list) -> None:
        self.exprs(node.decorators or (), env, inner)
        self.defaults(node.params, env, inner)
        parameters = node.type_params or ()
        variables, signature = self.declare(parameters, env)
        for param in node.params:
            if len(param) == 4 and param[2] is not None:
                self.annotation(param[2], signature)
        if node.returns is not None:
            self.annotation(node.returns, signature)
        visible = dict(inner)
        for variable in variables:
            visible[variable.parameter.name] = variable
        own = self.without(visible, self.bound_by(node.params, node.body))
        qualifier = self.qualifier
        self.qualifier = qualifier + node.name + ".<locals>."
        node.body = self.block(node.body, own, own, None, {})
        self.qualifier = qualifier
        reflects = self.reads and not node.decorators and not class_scope
        for variable in variables:
            if reflects or node.decorators:
                variable.evaluated = True
        before.extend(self.assignments(variables, signature, class_scope))
        node.type_params = []
        out.append(node)
        if variables and reflects:
            target = pp._Attr(obj=_name(node.name, node.line), name="__type_params__", line=node.line)
            out.append(pp._Assign(
                target=target, value=_tuple(variables, node.line), annotation=None, line=node.line,
            ))

    def class_(self, node, env: dict, inner: dict, before: list, class_scope: dict, out: list) -> None:
        self.exprs(node.decorators or (), env, inner)
        variables, header = self.declare(node.type_params or (), env)
        self.arguments(node.bases, header, header)
        visible = dict(inner)
        for variable in variables:
            visible[variable.parameter.name] = variable
            variable.evaluated = True
        bound = self.bound_by((), node.body)
        hoisted: list = []
        qualifier = self.qualifier
        self.qualifier = qualifier + node.name + "."
        namespace = {"owner": node.name}
        body = self.block(node.body, self.without(visible, bound), visible, hoisted, namespace)
        self.qualifier = qualifier
        before.extend(self.assignments(variables, header, class_scope))
        if "cell" in namespace:
            cell = namespace["cell"]
            line = node.line
            before.append(_assign(cell, pp._List(elems=[pp._None(line=line)], line=line), line))
            body.append(_assign("__classdictcell__", _name(cell, line), line))
        before.extend(hoisted)
        if variables:
            line = node.line
            self.uses_generic = True
            index = _tuple(variables, line)
            position = 0
            for variable in variables:
                if variable.parameter.kind == "TypeVarTuple":
                    index.elems[position] = pp._Starred(value=index.elems[position], is_kw=False, line=line)
                position += 1
            if len(variables) == 1 and isinstance(index.elems[0], pp._Name):
                index = index.elems[0]
            generic = pp._Subscript(obj=_name(GENERIC, line), idx=index, line=line)
            position = 0
            while position < len(node.bases) and not _is_keyword(node.bases[position]):
                position += 1
            node.bases = list(node.bases[:position]) + [generic] + list(node.bases[position:])
            start = 1 if _is_docstring(body) else 0
            reflection = _assign("__type_params__", _tuple(variables, line), line)
            body = body[:start] + [reflection] + body[start:]
        node.body = body
        node.type_params = []
        out.append(node)

    def alias(self, node, env: dict, before: list, class_scope: dict, out: list) -> None:
        variables, scope = self.declare(node.type_params or (), env)
        for variable in variables:
            variable.evaluated = True
        line = node.line
        evaluator = []
        value = self.later(node.value, scope, class_scope, line, evaluator)
        before.extend(self.assignments(variables, scope, class_scope))
        before.extend(evaluator)
        self.uses_typing = True
        args = [_text(self.qualifier + node.name, line), value, _tuple(variables, line),
                _name("__name__", line)]
        out.append(_assign(node.name, _call(ALIAS, args, line), line))

    def statement(self, node, env, inner, before, hoisted, class_scope, out) -> None:
        if isinstance(node, pp._FuncDef):
            self.function(node, env, inner, before, class_scope, out)
            return
        if isinstance(node, pp._ClassDef):
            self.class_(node, env, inner, before, class_scope, out)
            return
        if isinstance(node, pp._TypeAlias):
            self.alias(node, env, before, class_scope, out)
            return
        out.append(node)
        if isinstance(node, pp._Assign):
            self.assign(node, env, inner)
        elif isinstance(node, pp._AugAssign):
            self.expr(node.target, env, inner)
            self.expr(node.value, env, inner)
        elif isinstance(node, pp._Expr):
            self.expr(node.expr, env, inner)
        elif isinstance(node, pp._Return):
            self.expr(node.value, env, inner)
        elif isinstance(node, (pp._If, pp._While)):
            self.expr(node.cond, env, inner)
            node.body = self.block(node.body, env, inner, hoisted, class_scope)
            node.else_body = self.block(node.else_body, env, inner, hoisted, class_scope)
        elif isinstance(node, pp._For):
            self.expr(node.target, env, inner)
            self.expr(node.iter, env, inner)
            node.body = self.block(node.body, env, inner, hoisted, class_scope)
            node.else_body = self.block(node.else_body, env, inner, hoisted, class_scope)
        elif isinstance(node, pp._Try):
            node.body = self.block(node.body, env, inner, hoisted, class_scope)
            handlers = []
            for caught, name, body in node.handlers:
                self.expr(caught, env, inner)
                handlers.append((caught, name, self.block(body, env, inner, hoisted, class_scope)))
            node.handlers = handlers
            node.else_body = self.block(node.else_body, env, inner, hoisted, class_scope)
            node.finally_body = self.block(node.finally_body, env, inner, hoisted, class_scope)
        elif isinstance(node, pp._With):
            for context, target in node.items:
                self.expr(context, env, inner)
                self.expr(target, env, inner)
            node.body = self.block(node.body, env, inner, hoisted, class_scope)
        elif isinstance(node, pp._Raise):
            self.expr(node.exc, env, inner)
            self.expr(node.cause, env, inner)
        elif isinstance(node, pp._Assert):
            self.expr(node.test, env, inner)
            self.expr(node.msg, env, inner)
        elif isinstance(node, pp._Del):
            self.exprs(node.targets, env, inner)


# The fields of the parser's expressions that hold other expressions.
_CHILDREN = (
    "obj", "idx", "func", "args", "lo", "hi", "step", "elems", "lhs", "rhs", "operand", "keys", "values", "key",
    "value", "cond", "then_expr", "else_expr", "params", "body", "elt", "generators", "target", "parts",
)


def copied(node, names: dict, replacements=None):
    """A copy of an expression that rename_reads can change; ``names`` gets
    each name in it."""
    if isinstance(node, list):
        return [copied(item, names, replacements) for item in node]
    if isinstance(node, tuple):
        return tuple([copied(item, names, replacements) for item in node])
    if node is None or isinstance(node, (str, int, float, bytes)):
        return node
    made = copy(node)
    if isinstance(node, pp._Name):
        if replacements is not None and node.ident in replacements:
            return replacements[node.ident]
        names[node.ident] = ""
        return made
    for field in _CHILDREN:
        if hasattr(made, field):
            setattr(made, field, copied(getattr(made, field), names, replacements))
    return made


def in_class(node, owner: str):
    """``node``, or a copy of it with its private names as the class
    ``owner`` has them (private_names.py)."""
    if isinstance(node, list):
        return [in_class(item, owner) for item in node]
    if isinstance(node, tuple):
        return tuple([in_class(item, owner) for item in node])
    if node is None or isinstance(node, (str, int, float, bytes)):
        return node
    made = copy(node)
    if isinstance(node, pp._Name):
        made.ident = mangle_private_name(owner, node.ident)
        return made
    if isinstance(node, pp._Attr):
        made.name = mangle_private_name(owner, node.name)
    for field in _CHILDREN:
        if hasattr(made, field):
            setattr(made, field, in_class(getattr(made, field), owner))
    return made


def rename_reads(nodes, names, prefix: str, nested: bool = False) -> list:
    """Put ``prefix`` before the reads of ``names`` in the expressions
    ``nodes``, in place, and return the names that they read. ``nested`` says
    that the functions and comprehensions in them see the names too."""
    rewrite = _Rewrite(True, None)
    seen = {}
    for name in names:
        seen[name] = _Variable(prefix + name, None)
    for node in nodes:
        rewrite.expr(node, seen, seen if nested else {})
    out = []
    for name in names:
        if seen[name].evaluated:
            out.append(name)
    return out


class _ReadsOutsideAnnotations(_Rewrite):
    def annotation(self, node, env: dict) -> None:
        return


def rename_module_reads(module, names, prefix: str, collect) -> None:
    """Put ``prefix`` before the reads of ``names`` in a whole parser tree
    where they are the names of no binding of the module, in place.
    Annotations keep their names."""
    rewrite = _ReadsOutsideAnnotations(True, collect)
    seen = {}
    for name in names:
        seen[name] = _Variable(prefix + name, None)
    seen = rewrite.without(seen, rewrite.bound_by((), module.body))
    module.body = rewrite.block(module.body, seen, seen, None, {})


def _name(ident: str, line: int):
    return pp._Name(ident=ident, line=line)


def _text(value: str, line: int):
    return pp._Str(parts=((value, True),), line=line)


def _assign(name: str, value, line: int):
    return pp._Assign(target=_name(name, line), value=value, annotation=None, line=line)


def _call(name: str, args: list, line: int):
    return pp._Call(func=_name(name, line), args=args, line=line)


def _tuple(variables, line: int):
    elems = []
    for variable in variables:
        elems.append(_name(variable.name, line))
    return pp._Tuple(elems=elems, line=line)


def _is_keyword(base) -> bool:
    if isinstance(base, tuple):
        return True
    if isinstance(base, pp._Starred):
        return bool(base.is_kw)
    return isinstance(base, pp._Assign)


def _is_docstring(body) -> bool:
    return bool(body) and isinstance(body[0], pp._Expr) and isinstance(body[0].expr, pp._Str)


def lower_type_parameters(module, collect) -> None:
    """Rewrite ``module``, a parser tree, in place.

    ``collect`` is py_lift's reader of the names a statement list binds.
    """
    if not module.type_parameters:
        return
    # Postponed annotations are source texts. Rewriting their names would
    # expose the compiler's hidden type-parameter variables.
    postponed = any(isinstance(stmt, pp._ImportFrom) and stmt.module == "__future__"
                     and any(name == "annotations" for name, _ in stmt.names)
                     for stmt in module.body)
    if postponed:
        rewrite = _ReadsOutsideAnnotations(module.type_parameters > 1, collect)
    else:
        rewrite = _Rewrite(module.type_parameters > 1, collect)
    body = rewrite.block(module.body, {}, {}, None, {})
    start = 1 if _is_docstring(body) else 0
    while (start < len(body) and isinstance(body[start], pp._ImportFrom)
           and body[start].module == "__future__"):
        start += 1
    imports = []
    if rewrite.uses_generic:
        imports.append(pp._ImportFrom(module="typing", names=[("Generic", GENERIC)], level=0, line=1))
    if rewrite.uses_typing:
        names = [("_type_parameter", PARAMETER), ("_type_alias", ALIAS)]
        if rewrite.uses_class_scope:
            names.append(("_class_evaluator", CLASS_EVALUATOR))
        imports.append(pp._ImportFrom(module="_typing", names=names, level=0, line=1))
    if rewrite.uses_lists:
        imports.append(pp._ImportFrom(
            module="_typing_params", names=[("_list_parameter", LIST_PARAMETER)], level=0, line=1,
        ))
    module.body = body[:start] + imports + body[start:]
    module.type_parameters = 0
