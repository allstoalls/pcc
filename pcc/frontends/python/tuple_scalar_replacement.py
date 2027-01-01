"""Scalar replacement of non-escaping, read-only local sequences.

A straight-line copy of a single binding is an alias, not an escape by
itself. The whole alias set must pass the same dominance and use checks.
List displays also qualify when projecting them needs no extra owners
across potentially throwing evaluations (see _list_elements_safe).

``pair = (index, 1)`` followed only by ``pair[1]`` allocates a tuple whose
only observers are those reads. A function local qualifies when

- every binding of it is an assignment of a tuple or list display of one
  kind and arity ``n``, without a starred element;
- every other occurrence is a read ``name[k]`` with an integer literal ``k``
  in ``-n <= k < n``, or an unpacking ``t0, ..., tn-1 = name`` of that arity;
- every such read is preceded, in its own block or an enclosing one, by one
  of those assignments at that block's level (so the local is always bound
  where it is read: no UnboundLocalError changes);
- it is not global, nonlocal, deleted, imported, an exception or ``with``
  binding, a loop target, a nested definition's name, nor mentioned inside a
  nested function, lambda, class or comprehension;
- the function does not yield or await, and has no ``locals``/``vars``/
  ``eval``/``exec`` call that could observe its frame;
- each element position has one type in every assignment and every read.

Its elements then live in hidden locals ``__pcc_tuple_<name>_<k>``: an
assignment stores them, a read loads one, an unpacking assigns from them.
Python's order is kept: when an element after the first could raise, every
element is evaluated into a temporary before any hidden local changes, so a
failing assignment leaves the old elements, as it leaves the old tuple.
Nothing else can observe the tuple: no identity, no escape, no frame view.
"""
from __future__ import annotations

from pcc.frontends.python.pipeline_ast_wire import (
    _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace,
)

from pcc.frontends.python.py_ast import (
    Arg,
    Assign,
    Attr,
    AugAssign,
    BoolLit,
    Call,
    ClassDef,
    Delete,
    ExceptHandler,
    Expr,
    FloatLit,
    For,
    FuncDef,
    Global,
    Import,
    ImportFrom,
    IntLit,
    Lambda,
    ListExpr,
    Name,
    Nonlocal,
    NoneLit,
    Stmt,
    StrLit,
    Subscript,
    TupleExpr,
    UnaryOp,
    With,
)


# Both front-end spellings of the comprehension, suspension and starred
# sentinels (the lifter's and the parser's).
_NESTED_SCOPE_CALLS = (
    "_list_comp", "_dict_comp", "_set_comp", "_gen_comp", "_gen_clause",
    "__listcomp__", "__dictcomp__", "__setcomp__", "__genexpr__",
)
_FRAME_OBSERVERS = ("dir", "locals", "vars", "eval", "exec", "_getframe", "currentframe")
_SUSPENDING_CALLS = (
    "_yield", "_yield_from", "_await", "__yield__", "__yield_from__", "__await__",
)
_STARRED_CALLS = ("*", "__starred__")
_LITERALS = (IntLit, FloatLit, StrLit, BoolLit, NoneLit)


def _children(node):
    """The AST nodes directly below ``node`` (statements, expressions,
    handlers), in field order."""
    out = []
    for field_name in _py_ast_field_names(node):
        if field_name in ("span", "ty", "annotation", "return_ty"):
            continue
        value = _py_ast_field_value(node, field_name, None)
        _collect_nodes(value, out)
    return out


def _collect_nodes(value, out) -> None:
    if isinstance(value, (Expr, Stmt, ExceptHandler)):
        out.append(value)
    elif isinstance(value, Arg):
        # A nested function's defaults are evaluated in the defining scope.
        _collect_nodes(value.default, out)
    elif isinstance(value, (tuple, list)):
        for item in value:
            _collect_nodes(item, out)


def _is_call_to(node, names) -> bool:
    return (
        isinstance(node, Call)
        and isinstance(node.func, Name)
        and node.func.ident in names
    )


def _discover(fd: FuncDef, names, excluded):
    """Index allocations, collisions and frame observers in one AST walk.

    Collect candidates in the local scope only. A nested definition can
    still observe a name or a frame, but need only be scanned if this
    function has something to replace.
    """
    candidates = set()
    if fd.is_async or fd.manual_pointer_abi:
        return candidates
    pending = list(fd.body)
    nested = []
    for local in (True, False):
        if not local:
            if not candidates:
                break
            pending = nested
        while pending:
            node = pending.pop()
            if isinstance(node, Name):
                if node.ident in _FRAME_OBSERVERS:
                    return set()
                names.add(node.ident)
                if not local:
                    excluded.add(node.ident)
                continue
            if _is_call_to(node, _SUSPENDING_CALLS):
                return set()
            if isinstance(node, Attr) and (node.name in _FRAME_OBSERVERS or node.name == "f_locals"):
                return set()
            if isinstance(node, (Global, Nonlocal, Import, ImportFrom, FuncDef, ClassDef, ExceptHandler)):
                # These bindings are strings, not Name nodes. Reserve them
                # before assigning hidden field or staging names.
                for binding in _other_bindings(node):
                    names.add(binding)
                    excluded.add(binding)
            if local:
                if isinstance(node, (FuncDef, ClassDef, Lambda)) or _is_call_to(node, _NESTED_SCOPE_CALLS):
                    nested.append(node)
                    continue
                if isinstance(node, Assign) and node.has_value and len(node.targets) == 1:
                    target = node.targets[0]
                    if isinstance(target, Name) and _literal_assignment_of(node, target.ident) is not None:
                        candidates.add(target.ident)
            pending.extend(_children(node))
    return candidates


def _int_index(expr):
    """The value of an integer-literal index (``-k`` included), or None."""
    negative = False
    if isinstance(expr, UnaryOp) and expr.op == "-":
        negative = True
        expr = expr.operand
    if isinstance(expr, IntLit) and isinstance(expr.value, int) and not isinstance(expr.value, bool):
        return -expr.value if negative else expr.value
    return None


class _Candidate:
    def __init__(self, name: str, aliases: dict, parameters: set) -> None:
        self.name = name
        self.aliases = aliases
        self.members = {name}
        self.members.update(aliases)
        self.parameters = parameters
        self.is_list = False
        self.bindings = 0
        self.arity = -1
        self.element_types = None
        self.reads = []
        self.unpacked = False
        self.needs_staging = False
        self.ok = True

    def note_types(self, types) -> None:
        if self.element_types is None:
            self.element_types = list(types)
            return
        if len(types) != len(self.element_types):
            self.ok = False
            return
        for index, ty in enumerate(types):
            if ty != self.element_types[index]:
                self.ok = False


def _literal_assignment_of(stmt, name: str):
    """The sequence display ``stmt`` binds to ``name``, or None."""
    if not isinstance(stmt, Assign) or not stmt.has_value or len(stmt.targets) != 1:
        return None
    target = stmt.targets[0]
    if not isinstance(target, Name) or target.ident != name:
        return None
    value = stmt.value
    if not isinstance(value, (TupleExpr, ListExpr)) or not value.elems:
        return None
    for element in value.elems:
        if _is_call_to(element, _STARRED_CALLS):
            return None
    return value


def _list_elements_safe(elements, parameters) -> bool:
    # A second producer could raise or run finalizers. Do not leave an
    # extra owner in a staging local. Besides immediate constants allow a
    # leading name and reads of incoming arguments, never arbitrary calls.
    for index, element in enumerate(elements):
        if isinstance(element, (IntLit, BoolLit, NoneLit, StrLit)):
            continue
        if not isinstance(element, Name) or (index and element.ident not in parameters):
            return False
    return True


def _alias_groups(body, candidates):
    """Potential local aliases, grouped by their original allocation.

    Admit edges only in statement order at function level. The use scan
    still rejects earlier reads, additional stores and indirect escapes.
    """
    owner = {}
    groups = {}
    outer = set()
    for stmt in body:
        if not isinstance(stmt, Assign) or not stmt.has_value or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if not isinstance(target, Name):
            continue
        name = target.ident
        if name in candidates and isinstance(stmt.value, (ListExpr, TupleExpr)):
            owner[name] = name
            outer.add(name)
        elif (isinstance(stmt.value, Name) and stmt.value.ident in owner
              and name not in owner and name not in candidates):
            origin = owner[stmt.value.ident]
            owner[name] = origin
            groups.setdefault(origin, {})[name] = stmt
    return groups, outer


def _unpacking_of(stmt, name: str):
    """The target tuple of ``t0, ..., = name``, or None."""
    if not isinstance(stmt, Assign) or not stmt.has_value or len(stmt.targets) != 1:
        return None
    target = stmt.targets[0]
    if not isinstance(target, TupleExpr):
        return None
    if not isinstance(stmt.value, Name) or stmt.value.ident != name:
        return None
    for element in target.elems:
        if _is_call_to(element, _STARRED_CALLS):
            return None
    return target


def _other_bindings(node):
    """Bindings encoded by strings rather than Name occurrences."""
    if isinstance(node, (Global, Nonlocal)):
        return node.names
    if isinstance(node, (ExceptHandler, FuncDef, ClassDef)):
        return (node.name,) if node.name else ()
    if isinstance(node, (Import, ImportFrom)):
        names = []
        for module, alias in node.names:
            if alias is not None:
                names.append(alias)
            elif isinstance(node, Import):
                names.append(module.split(".")[0])
            else:
                names.append(module)
        return tuple(names)
    return ()


def _note_literal(candidate: _Candidate, literal) -> None:
    candidate.bindings += 1
    is_list = isinstance(literal, ListExpr)
    if is_list and not _list_elements_safe(literal.elems, candidate.parameters):
        candidate.ok = False
        return
    if candidate.arity < 0:
        candidate.arity = len(literal.elems)
        candidate.is_list = is_list
    elif (candidate.aliases or candidate.arity != len(literal.elems)
          or candidate.is_list != is_list):
        candidate.ok = False
        return
    candidate.note_types([element.ty for element in literal.elems])
    if is_list and any(not isinstance(item, _LITERALS) for item in literal.elems[1:]):
        candidate.needs_staging = True


def _scan(by_name, stmts, bound) -> None:
    """Scan all alias groups together. A binding dominates the subsequent
    statements in its block and their children, but not sibling blocks.
    Roll back just the newly bound names, not a copy of the entire index.
    """
    added = []
    for stmt in stmts:
        if isinstance(stmt, Assign) and stmt.has_value and len(stmt.targets) == 1:
            target = stmt.targets[0]
            if isinstance(target, Name) and target.ident in by_name:
                name = target.ident
                candidate = by_name[name]
                literal = _literal_assignment_of(stmt, name)
                if candidate.aliases.get(name) is stmt:
                    if stmt.value.ident not in bound:
                        candidate.ok = False
                elif literal is not None and candidate.name == name:
                    # Never skip an RHS, even when this group's invalid:
                    # its elements may observe or escape a different group.
                    _scan_expr(by_name, literal, bound)
                    _note_literal(candidate, literal)
                else:
                    candidate.ok = False
                    _scan_expr(by_name, stmt.value, bound)
                    continue
                if name not in bound:
                    bound.add(name)
                    added.append(name)
                continue
            if isinstance(stmt.value, Name) and stmt.value.ident in by_name:
                source = stmt.value.ident
                unpack = _unpacking_of(stmt, source)
                if unpack is not None:
                    candidate = by_name[source]
                    candidate.unpacked = True
                    if source not in bound or candidate.arity != len(unpack.elems):
                        candidate.ok = False
                    _reject_element_stores(by_name, unpack)
                    _scan_expr(by_name, unpack, bound)
                    continue
        _scan_stmt(by_name, stmt, bound)
    for name in added:
        bound.remove(name)


def _reject_element_stores(by_name, target) -> None:
    # A store into a list mutates it, a store into a tuple raises. Both
    # require the original object. Index expressions remain ordinary reads.
    if isinstance(target, Subscript) and isinstance(target.obj, Name):
        if target.obj.ident in by_name:
            by_name[target.obj.ident].ok = False
    elif isinstance(target, (TupleExpr, ListExpr)):
        for element in target.elems:
            _reject_element_stores(by_name, element)
    elif _is_call_to(target, _STARRED_CALLS):
        for arg in target.args:
            _reject_element_stores(by_name, arg)


def _scan_stmt(by_name, stmt, bound) -> None:
    if isinstance(stmt, (FuncDef, ClassDef)):
        return  # _discover excluded every name in the nested scope.
    if isinstance(stmt, (Assign, Delete)):
        for target in stmt.targets:
            _reject_element_stores(by_name, target)
    elif isinstance(stmt, (AugAssign, For)):
        _reject_element_stores(by_name, stmt.target)
    elif isinstance(stmt, With):
        for _, target in stmt.items:
            if target is not None:
                _reject_element_stores(by_name, target)
    for field_name in _py_ast_field_names(stmt):
        if field_name in ("span", "ty", "annotation", "return_ty"):
            continue
        value = _py_ast_field_value(stmt, field_name, None)
        if isinstance(value, tuple) and value and all(isinstance(item, Stmt) for item in value):
            _scan(by_name, value, bound)
        else:
            nodes = []
            _collect_nodes(value, nodes)
            for node in nodes:
                if isinstance(node, Stmt):
                    _scan(by_name, (node,), bound)
                elif isinstance(node, ExceptHandler):
                    if node.exc_type is not None:
                        _scan_expr(by_name, node.exc_type, bound)
                    _scan(by_name, node.body, bound)
                else:
                    _scan_expr(by_name, node, bound)


def _scan_expr(by_name, expr, bound) -> None:
    pending = [expr]
    while pending:
        node = pending.pop()
        if isinstance(node, Name):
            if node.ident in by_name:
                by_name[node.ident].ok = False
            continue
        if isinstance(node, Lambda) or _is_call_to(node, _NESTED_SCOPE_CALLS):
            continue
        if (isinstance(node, Subscript) and isinstance(node.obj, Name)
                and node.obj.ident in by_name):
            candidate = by_name[node.obj.ident]
            index = _int_index(node.idx)
            if index is None or node.obj.ident not in bound:
                candidate.ok = False
                pending.append(node.idx)
            else:
                candidate.reads.append((index, node.ty))
            continue
        pending.extend(_children(node))


def _qualifies(candidate: _Candidate) -> bool:
    if not candidate.ok or candidate.arity <= 0 or candidate.element_types is None:
        return False
    if candidate.is_list and not candidate.unpacked and not candidate.reads:
        return False
    for index, ty in candidate.reads:
        if index < -candidate.arity or index >= candidate.arity:
            return False
        if ty != candidate.element_types[index % candidate.arity]:
            return False
    return True


def _hidden(name: str, index: int) -> str:
    return "__pcc_tuple_" + name + "_" + str(index)


def _temporary(name: str, index: int) -> str:
    return "__pcc_tuple_" + name + "_" + str(index) + "_next"


def _rewrite_stmts(stmts, plans):
    out = []
    for stmt in stmts:
        out.extend(_rewrite_stmt(stmt, plans))
    return tuple(out)


def _rewrite_stmt(stmt, plans):
    if isinstance(stmt, Assign) and stmt.has_value and len(stmt.targets) == 1:
        target = stmt.targets[0]
        if isinstance(target, Name) and target.ident in plans:
            if isinstance(stmt.value, Name):
                # A proven alias introduces neither storage nor an owner.
                return []
            if isinstance(stmt.value, (TupleExpr, ListExpr)):
                return _rewrite_literal_assignment(stmt, target.ident, plans)
        if (isinstance(target, TupleExpr) and isinstance(stmt.value, Name)
                and stmt.value.ident in plans):
            name, plan, _single = plans[stmt.value.ident]
            assigns = []
            for index, element in enumerate(target.elems):
                source = Name(span=stmt.value.span, ty=plan[index], ident=_hidden(name, index))
                assigns.append(Assign(
                    span=stmt.span,
                    targets=(_rewrite_expr(element, plans),),
                    value=source,
                ))
            return assigns
    if isinstance(stmt, (FuncDef, ClassDef)):
        # A nested scope never mentions a replaced local.
        return [stmt]
    changes = {}
    for field_name in _py_ast_field_names(stmt):
        if field_name in ("span", "ty", "annotation", "return_ty"):
            continue
        value = _py_ast_field_value(stmt, field_name, None)
        rewritten = _rewrite_value(value, plans)
        if rewritten is not value:
            changes[field_name] = rewritten
    if changes:
        return [_py_ast_node_replace(stmt, changes)]
    return [stmt]


def _rewrite_literal_assignment(stmt, name, plans):
    plan = plans[name][1]
    elements = [_rewrite_expr(element, plans) for element in stmt.value.elems]
    span = stmt.span
    # Only the first element may raise when the others are literals: then
    # each hidden local can take its element directly. Otherwise every
    # element is evaluated before any hidden local changes.
    # A single, unconditional outer binding has no old fields or enclosing
    # handler that can observe a partially evaluated replacement.
    direct = plans[name][2] or all(isinstance(element, _LITERALS) for element in elements[1:])
    assigns = []
    if direct:
        for index, element in enumerate(elements):
            assigns.append(Assign(
                span=span,
                targets=(Name(span=span, ty=plan[index], ident=_hidden(name, index)),),
                value=element,
            ))
        return assigns
    for index, element in enumerate(elements):
        assigns.append(Assign(
            span=span,
            targets=(Name(span=span, ty=plan[index], ident=_temporary(name, index)),),
            value=element,
        ))
    for index in range(len(elements)):
        assigns.append(Assign(
            span=span,
            targets=(Name(span=span, ty=plan[index], ident=_hidden(name, index)),),
            value=Name(span=span, ty=plan[index], ident=_temporary(name, index)),
        ))
    return assigns


def _rewrite_value(value, plans):
    if isinstance(value, Stmt):
        rewritten = _rewrite_stmt(value, plans)
        if len(rewritten) == 1:
            return rewritten[0]
        return value
    if isinstance(value, ExceptHandler):
        body = _rewrite_stmts(value.body, plans)
        exc_type = _rewrite_expr(value.exc_type, plans) if value.exc_type is not None else None
        if body != value.body or exc_type is not value.exc_type:
            return _py_ast_node_replace(value, {"body": body, "exc_type": exc_type})
        return value
    if isinstance(value, Expr):
        return _rewrite_expr(value, plans)
    if isinstance(value, tuple):
        if value and all(isinstance(item, Stmt) for item in value):
            rewritten = _rewrite_stmts(value, plans)
            return rewritten if rewritten != value else value
        items = tuple(_rewrite_value(item, plans) for item in value)
        if any(new is not old for new, old in zip(items, value)):
            return items
        return value
    return value


def _rewrite_expr(expr, plans):
    if isinstance(expr, Subscript) and isinstance(expr.obj, Name) and expr.obj.ident in plans:
        name, plan, _single = plans[expr.obj.ident]
        index = _int_index(expr.idx) % len(plan)
        return Name(span=expr.span, ty=expr.ty, ident=_hidden(name, index))
    if isinstance(expr, Lambda) or _is_call_to(expr, _NESTED_SCOPE_CALLS):
        return expr
    changes = {}
    for field_name in _py_ast_field_names(expr):
        if field_name in ("span", "ty"):
            continue
        value = _py_ast_field_value(expr, field_name, None)
        rewritten = _rewrite_value(value, plans)
        if rewritten is not value:
            changes[field_name] = rewritten
    if changes:
        return _py_ast_node_replace(expr, changes)
    return expr


def _plan_function(fd: FuncDef):
    """Map each non-escaping binding to its shared storage and field types."""
    names = set()
    excluded = set()
    assigned_names = _discover(fd, names, excluded)
    if not assigned_names:
        return {}
    parameters = {arg.name for arg in fd.args}
    groups, outer = _alias_groups(fd.body, assigned_names)
    names.update(parameters)
    excluded.update(parameters)
    by_name = {}
    candidates = []
    for name in sorted(assigned_names):
        if name in excluded or name.startswith("__pcc_tuple_"):
            continue
        aliases = groups.get(name, {})
        if any(alias in excluded or alias.startswith("__pcc_tuple_") for alias in aliases):
            continue
        candidate = _Candidate(name, aliases, parameters)
        candidates.append(candidate)
        for member in candidate.members:
            by_name[member] = candidate
    if not candidates:
        return {}
    _scan(by_name, fd.body, set())
    plans = {}
    for candidate in candidates:
        name = candidate.name
        if not _qualifies(candidate):
            continue
        hidden = [_hidden(name, index) for index in range(candidate.arity)]
        hidden += [_temporary(name, index) for index in range(candidate.arity)]
        if any(ident in names for ident in hidden):
            continue
        single = candidate.bindings == 1 and name in outer
        if candidate.needs_staging and not single:
            continue
        plan = (name, tuple(candidate.element_types), single)
        for member in sorted(candidate.members):
            plans[member] = plan
    return plans


def _rewrite_function(fd: FuncDef) -> FuncDef:
    body = _rewrite_nested(fd.body)
    plans = _plan_function(_py_ast_node_replace(fd, {"body": body}) if body is not fd.body else fd)
    if plans:
        body = _rewrite_stmts(body, plans)
    if body is fd.body:
        return fd
    return _py_ast_node_replace(fd, {"body": body})


def _rewrite_nested(stmts):
    """Rewrite the functions defined in ``stmts`` (methods, nested defs)."""
    out = []
    changed = False
    for stmt in stmts:
        new = stmt
        if isinstance(stmt, FuncDef):
            new = _rewrite_function(stmt)
        elif isinstance(stmt, ClassDef):
            body = _rewrite_nested(stmt.body)
            if body is not stmt.body:
                new = _py_ast_node_replace(stmt, {"body": body})
        if new is not stmt:
            changed = True
        out.append(new)
    if not changed:
        return stmts
    return tuple(out)


def scalar_replace_local_tuples(body):
    """The module body with every function's non-escaping local tuples
    replaced by their elements (see the module docstring)."""
    return _rewrite_nested(tuple(body))
