"""Whether a module's stores keep a field at the scalar type inferred for it.

A field without an annotation gets the type of the first value its class
stores. That value says nothing about the others: a method, a subclass or any
other code can store None or an object of another type under the same name. A
number read into a machine register cannot stand for such an object, so the
type only holds while every store that the module shows has it.
"""

from __future__ import annotations

from pcc.frontends.python.py_ast import (
    Assign, Attr, AugAssign, BinOp, BoolExpr, BoolLit, BoolType, BytesLit, Call, ClassDef, Compare,
    ComplexLit, Delete, DictExpr, ExprStmt, FloatLit, FloatType, For, FuncDef, If, IfExpr, IntLit, IntType,
    ListExpr, Name, NoneLit, StrLit, Try, TupleExpr, UnaryOp, While, With,
)

_ARITHMETIC = ("+", "-", "*", "/", "//", "%", "**")
_FLOAT_CALLS = {
    "math": (
        "acos", "acosh", "asin", "asinh", "atan", "atan2", "atanh", "cbrt", "copysign", "cos", "cosh",
        "degrees", "dist", "erf", "erfc", "exp", "exp2", "expm1", "fabs", "fmod", "fsum", "gamma",
        "hypot", "ldexp", "lgamma", "log", "log10", "log1p", "log2", "pow", "radians", "sin", "sinh",
        "sqrt", "tan", "tanh",
    ),
    "random": ("random", "uniform", "gauss", "expovariate"),
    "time": ("monotonic", "perf_counter", "process_time", "thread_time", "time"),
}


class _Store:
    """One stored value, and the annotated parameters its names can mean."""

    def __init__(self, value, op: str, parameters: dict, class_default: str = "") -> None:
        self.class_default = class_default
        self.value = value
        self.op = op
        self.parameters = parameters


class FieldStores:
    """The attribute stores of one module, by class family and by name.

    A class, its bases and its subclasses share their instances, so a store
    through ``self`` counts for all of them. A store through anything else can
    reach every class. Private names are mangled in the lifted module.
    """

    def __init__(self, module) -> None:
        self._family: dict = {}
        self._stores: dict = {}
        self._single_base: dict = {}
        self._literal_defaults: dict = {}
        self._deleted_names: set = set()
        self._unknown_delete = False
        self._collect(module.body, "", {})

    def keeps(self, class_name: str, field_name: str, ty) -> bool:
        """Whether every visible store of the field has the scalar type ``ty``."""
        family = self._root(class_name)
        shadowed = None
        for owner in ("", family):
            for store in self._stores.get((owner, field_name), ()):
                # An ancestor class-cell default cannot be read through a
                # receiver whose class has a definite overriding value. This
                # does not exempt stores through self, siblings or subclasses.
                if _store_keeps(store, field_name, ty):
                    continue
                if store.class_default and isinstance(store.value, NoneLit):
                    if shadowed is None:
                        shadowed = self._shadowed_defaults(class_name, field_name, ty)
                    if store.class_default in shadowed:
                        continue
                return False
        return True

    def _shadowed_defaults(self, class_name: str, field_name: str, ty) -> set:
        # Only a straightforward local single-inheritance chain and explicit
        # scalar literal establish shadowing. A deletion could expose the
        # ancestor default again; conservatively keep the family-wide join.
        if self._unknown_delete or field_name in self._deleted_names:
            return set()
        shadowed: set = set()
        found = False
        visited: set = set()
        name = class_name
        while name and name not in visited:
            visited.add(name)
            if found:
                shadowed.add(name)
            value = self._literal_defaults.get((name, field_name))
            if ((isinstance(ty, IntType) and isinstance(value, IntLit))
                    or (isinstance(ty, BoolType) and isinstance(value, BoolLit))
                    or (isinstance(ty, FloatType) and isinstance(value, FloatLit))):
                found = True
            name = self._single_base.get(name, "")
        return shadowed

    def _root(self, class_name: str) -> str:
        name = class_name
        while self._family.get(name, name) != name:
            name = self._family[name]
        return name

    def _join(self, first: str, second: str) -> None:
        """One family for both classes; what each stored so far moves along."""
        kept, moved = self._root(first), self._root(second)
        if kept == moved:
            return
        self._family[moved] = kept
        for owner, name in list(self._stores):
            if owner == moved:
                stores = self._stores.pop((owner, name))
                self._stores.setdefault((kept, name), []).extend(stores)

    def _note(self, owner: str, name: str, value, op: str, parameters: dict, class_default: str = "") -> None:
        self._stores.setdefault((owner, name), []).append(_Store(value, op, parameters, class_default))

    def _note_target(self, target, value, op: str, class_name: str, parameters: dict) -> None:
        if isinstance(target, Attr):
            own = isinstance(target.obj, Name) and target.obj.ident == "self" and class_name != ""
            self._note(self._root(class_name) if own else "", target.name, value, op, parameters)
        elif isinstance(target, (TupleExpr, ListExpr)):
            values = ()
            if isinstance(value, (TupleExpr, ListExpr)) and len(value.elems) == len(target.elems):
                values = value.elems
            for index, element in enumerate(target.elems):
                self._note_target(element, values[index] if values else None, "", class_name, parameters)

    def _collect(self, body, class_name: str, parameters: dict, in_class_body: bool = False) -> None:
        for statement in body:
            if isinstance(statement, Assign):
                if not statement.has_value:
                    continue
                for target in statement.targets:
                    if in_class_body and isinstance(target, Name):
                        if statement.annotation is None:
                            self._note(self._root(class_name), target.ident, statement.value, "", parameters, class_name)
                    elif statement.annotation is None:
                        self._note_target(target, statement.value, "", class_name, parameters)
            elif isinstance(statement, Delete):
                for target in statement.targets:
                    if isinstance(target, Attr):
                        self._deleted_names.add(target.name)
                    elif in_class_body and isinstance(target, Name):
                        self._deleted_names.add(target.ident)
                    elif isinstance(target, (TupleExpr, ListExpr)):
                        self._unknown_delete = True
            elif isinstance(statement, AugAssign):
                self._note_target(statement.target, statement.value, statement.op[:-1], class_name, parameters)
            elif isinstance(statement, ExprStmt):
                call = statement.expr
                if (isinstance(call, Call) and isinstance(call.func, Name) and call.func.ident == "delattr"):
                    if len(call.args) == 2 and isinstance(call.args[1], StrLit):
                        self._deleted_names.add(call.args[1].value)
                    else:
                        self._unknown_delete = True
                if (isinstance(call, Call) and isinstance(call.func, Name) and call.func.ident == "setattr"
                        and len(call.args) == 3 and isinstance(call.args[1], StrLit)):
                    self._note("", call.args[1].value, call.args[2], "", parameters)
            elif isinstance(statement, For):
                self._note_target(statement.target, None, "", class_name, parameters)
                self._collect(statement.body, class_name, parameters, in_class_body)
                self._collect(statement.else_body, class_name, parameters, in_class_body)
            elif isinstance(statement, (If, While)):
                self._collect(statement.body, class_name, parameters, in_class_body)
                self._collect(statement.else_body, class_name, parameters, in_class_body)
            elif isinstance(statement, With):
                for item in statement.items:
                    if item[1] is not None:
                        self._note_target(item[1], None, "", class_name, parameters)
                self._collect(statement.body, class_name, parameters, in_class_body)
            elif isinstance(statement, Try):
                self._collect(statement.body, class_name, parameters, in_class_body)
                for handler in statement.handlers:
                    self._collect(handler.body, class_name, parameters, in_class_body)
                self._collect(statement.else_body, class_name, parameters, in_class_body)
                self._collect(statement.finally_body, class_name, parameters, in_class_body)
            elif isinstance(statement, FuncDef):
                annotated = {arg.name: arg.annotation for arg in statement.args if arg.annotation is not None}
                self._collect(statement.body, class_name, annotated)
            elif isinstance(statement, ClassDef):
                if len(statement.bases) == 1 and isinstance(statement.bases[0], Name):
                    self._single_base[statement.name] = statement.bases[0].ident
                # Only top-level assignments in the class body establish a
                # definite value (not conditional assignments or annotations).
                simple_body = not statement.decorators and not statement.keywords
                for item in statement.body:
                    if not isinstance(item, (Assign, FuncDef)):
                        simple_body = False
                        break
                if simple_body:
                    for item in statement.body:
                        if isinstance(item, Assign) and item.has_value:
                            for target in item.targets:
                                if isinstance(target, Name):
                                    key = (statement.name, target.ident)
                                    if isinstance(item.value, (IntLit, BoolLit, FloatLit)):
                                        self._literal_defaults[key] = item.value
                                    else:
                                        self._literal_defaults.pop(key, None)
                for base in statement.bases:
                    if isinstance(base, Name):
                        self._join(base.ident, statement.name)
                self._collect(statement.body, statement.name, {}, True)


def _store_keeps(store: _Store, field_name: str, ty) -> bool:
    if isinstance(ty, IntType):
        # An int read keeps the object it finds. Only a store that is known
        # to hold something else says that the field is no int.
        return not (store.op == "/" or _is_no_int(store.value, store.parameters))
    if store.op != "":
        return isinstance(ty, FloatType) and store.op in _ARITHMETIC and not _is_no_number(store.value)
    return store.value is not None and _has_type(store.value, field_name, ty, store.parameters)


def _is_no_number(value) -> bool:
    return isinstance(value, (NoneLit, StrLit, BytesLit, ComplexLit, ListExpr, TupleExpr, DictExpr))


def _is_no_int(value, parameters: dict) -> bool:
    if value is None:
        return False
    if isinstance(value, FloatLit) or _is_no_number(value):
        return True
    if isinstance(value, Name):
        annotation = parameters.get(value.ident)
        return annotation is not None and annotation.name in ("float", "str", "bytes", "complex", "NoneType")
    if isinstance(value, BinOp):
        return value.op == "/" or _is_no_int(value.lhs, parameters) or _is_no_int(value.rhs, parameters)
    if isinstance(value, IfExpr):
        return _is_no_int(value.then_e, parameters) or _is_no_int(value.else_e, parameters)
    if isinstance(value, BoolExpr):
        return _is_no_int(value.left, parameters) or _is_no_int(value.right, parameters)
    return (isinstance(value, Call) and isinstance(value.func, Name)
            and value.func.ident in ("float", "str", "list", "dict", "tuple", "set", "bytes", "repr"))


def _has_type(value, field_name: str, ty, parameters: dict) -> bool:
    """Whether ``value`` certainly is a float, or a bool, as ``ty`` says."""
    if isinstance(value, Name):
        annotation = parameters.get(value.ident)
        return annotation is not None and annotation.name == ty.name
    if isinstance(value, Attr):
        return value.name == field_name
    if isinstance(value, IfExpr):
        return (_has_type(value.then_e, field_name, ty, parameters)
                and _has_type(value.else_e, field_name, ty, parameters))
    if isinstance(value, BoolExpr):
        return (_has_type(value.left, field_name, ty, parameters)
                and _has_type(value.right, field_name, ty, parameters))
    if isinstance(ty, BoolType):
        if isinstance(value, Compare):
            return value.op in ("is", "is not", "in", "not in")
        return isinstance(value, BoolLit) or isinstance(value, UnaryOp) and value.op == "not"
    if isinstance(value, FloatLit):
        return True
    if isinstance(value, UnaryOp):
        return value.op in ("-", "+") and _has_type(value.operand, field_name, ty, parameters)
    if isinstance(value, BinOp):
        # One float makes the result of arithmetic with a number a float.
        if value.op not in _ARITHMETIC or _is_no_number(value.lhs) or _is_no_number(value.rhs):
            return False
        return (_has_type(value.lhs, field_name, ty, parameters)
                or _has_type(value.rhs, field_name, ty, parameters))
    if isinstance(value, Call):
        if isinstance(value.func, Name):
            if value.func.ident == "float":
                return True
            if value.func.ident not in ("abs", "min", "max") or not value.args:
                return False
            for argument in value.args:
                if not _has_type(argument, field_name, ty, parameters):
                    return False
            return True
        if isinstance(value.func, Attr) and isinstance(value.func.obj, Name):
            return value.func.name in _FLOAT_CALLS.get(value.func.obj.ident, ())
    return False


__all__ = ["FieldStores"]
