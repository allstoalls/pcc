"""Method decorators: lowered by class_gen, or applied at class creation.

A decorator on a method is ``m = dec(m)`` executed in the class body: the
decorators are applied to the new function object and the result is bound
to the name. The native class lowering (class_gen ``_declare_method``)
compiles a few decorators into the method itself -- staticmethod,
classmethod, the property family, and decorators it treats as no-ops --
and native_method_decorator names exactly those. Every other decorator is
applied when the class is created: py_lift splits such a method into the
undecorated method, compiled under HIDDEN_METHOD_PREFIX + name as a
class-body temporary that class_gen does not publish, and an assignment
binding the decorated value to the name (split_general_method_decorators).
A dunder method is split too: the class then binds ``__eq__`` or
``__init__`` as an attribute, which operators and construction find through
the class (class_gen class_binds_constructor_attribute).
"""

from __future__ import annotations

from dataclasses import replace

from pcc.frontends.python.py_ast import Assign, Attr, Call, DynType, FuncDef, Name


HIDDEN_METHOD_PREFIX = "__pcc_decorated__"

# class_gen ``_declare_method`` turns these into the method's kind.
_KIND_DECORATORS = frozenset({
    "staticmethod",
    "classmethod",
    "property",
})
# class_gen ``_declare_method`` compiles these as no-ops.
_ABSTRACT_DECORATORS = frozenset({
    "abstractmethod",
    "abc.abstractmethod",
    "abstractclassmethod",
    "abc.abstractclassmethod",
    "abstractstaticmethod",
    "abc.abstractstaticmethod",
    "abstractproperty",
    "abc.abstractproperty",
})
_IGNORED_DECORATORS = _ABSTRACT_DECORATORS | {"errstate"}
_IGNORED_SUFFIXES = (".errstate", ".cache", ".cached")
# functools' caches wrap the method at class creation, as in CPython, so
# cache_info and cache_clear exist; ``.cache`` above is any other memoizer.
_APPLIED_CACHES = frozenset({"cache", "functools.cache", "lru_cache", "functools.lru_cache"})
_TOKEN_CALLS = frozenset({"TOKEN", "lex.TOKEN"})
_CONTINUATION_SUFFIXES = ("continuation_factory", "transparent_call")


def decorator_name(dec):
    """``name``, ``obj.name`` or the called one of those; else None."""
    if isinstance(dec, Name):
        return dec.ident
    if isinstance(dec, Attr) and isinstance(dec.obj, Name):
        return dec.obj.ident + "." + dec.name
    if isinstance(dec, Call):
        return decorator_name(dec.func)
    return None


def native_method_decorator(dec) -> bool:
    """Whether class_gen lowers ``dec`` on a method itself."""
    name = decorator_name(dec)
    if name is None:
        return False
    if name in _APPLIED_CACHES:
        return False
    if name in _KIND_DECORATORS or name in _IGNORED_DECORATORS:
        return True
    if name.endswith(".setter") or name.endswith(".deleter"):
        return True
    if name.endswith(_IGNORED_SUFFIXES):
        return True
    if "Cache" in name and name.endswith(".me"):
        return True
    # class_gen recognizes pcc's continuation_factory and transparent_call by
    # their resolved builtin values; any spelling of those names stays with
    # class_gen.
    if name.endswith(_CONTINUATION_SUFFIXES):
        return True
    return isinstance(dec, Call) and name in _TOKEN_CALLS


# A function defined inside a class body's compound statement, hoisted by
# class_body_statements.lower_class_body_statements: HIDDEN_DEFINITION_PREFIX,
# a number, "__", the source name.
HIDDEN_DEFINITION_PREFIX = "__pcc_cbdef"


def hidden_definition_name(index: int, name: str) -> str:
    return HIDDEN_DEFINITION_PREFIX + str(index) + "__" + name


def implicit_classmethod(name: str) -> bool:
    """Whether type.__new__ makes a plain function of this name a class method.

    Language Reference 3.3.3.2 and 3.3.5.1: ``__init_subclass__`` and
    ``__class_getitem__`` are implicitly class methods.
    """
    return name == "__init_subclass__" or name == "__class_getitem__"


def public_method_name(name: str) -> str:
    """The source name of a class-body function class_gen keeps hidden.

    Those are the undecorated functions split_general_method_decorators
    splits off and the functions class_body_statements hoists out of a
    compound statement; class_gen compiles them without publishing them.
    """
    if name.startswith(HIDDEN_METHOD_PREFIX):
        return name[len(HIDDEN_METHOD_PREFIX):]
    if name.startswith(HIDDEN_DEFINITION_PREFIX):
        rest = name[len(HIDDEN_DEFINITION_PREFIX):]
        digits = 0
        while digits < len(rest) and rest[digits].isdigit():
            digits += 1
        if digits > 0 and rest[digits:digits + 2] == "__":
            return rest[digits + 2:]
    return name


def _is_overload_stub(fd, overload_names, typing_aliases) -> bool:
    for dec in fd.decorators:
        if isinstance(dec, Name) and dec.ident in overload_names:
            return True
        if (
            isinstance(dec, Attr)
            and dec.name == "overload"
            and isinstance(dec.obj, Name)
            and dec.obj.ident in typing_aliases
        ):
            return True
    return False


def drop_superseded_overloads(body, overload_names, typing_aliases):
    """A body without the ``typing.overload`` stubs a later def replaces.

    ``@overload`` returns a placeholder and the next def of the same name
    rebinds it, so only the last def of a name is ever bound.  The stubs'
    ``...`` bodies carry only annotations.  ``overload_names`` are the local
    names ``from typing import overload`` binds, ``typing_aliases`` those
    ``import typing`` binds.  A stub with no later def is kept (CPython
    binds a placeholder that raises NotImplementedError when called).
    """
    if not overload_names and not typing_aliases:
        return body
    out = []
    count = len(body)
    index = 0
    while index < count:
        stmt = body[index]
        superseded = False
        if isinstance(stmt, FuncDef) and _is_overload_stub(stmt, overload_names, typing_aliases):
            later = index + 1
            while later < count:
                other = body[later]
                if isinstance(other, FuncDef) and other.name == stmt.name:
                    superseded = True
                    break
                later += 1
        if not superseded:
            out.append(stmt)
        index += 1
    return tuple(out)


def _splittable(fd) -> bool:
    """Whether some decorator of the method is applied at class creation.

    Then all of them are: ``@classmethod`` over ``@contextmanager`` binds
    ``classmethod(contextmanager(f))``.
    """
    # type.__new__ makes these class methods only when they are functions.
    if implicit_classmethod(fd.name):
        return False
    general = False
    for dec in fd.decorators:
        name = decorator_name(dec)
        if name is not None and name.endswith(_CONTINUATION_SUFFIXES):
            # class_gen resolves these two; they have no run-time value.
            return False
        if not native_method_decorator(dec):
            general = True
    return general


def _accessor_kind(fd):
    """``setter`` for ``@name.setter def name``, which extends the property
    ``name`` already is; likewise ``deleter``. None for any other function."""
    for dec in fd.decorators:
        if (isinstance(dec, Attr) and isinstance(dec.obj, Name)
                and dec.obj.ident == fd.name and dec.name in ("setter", "deleter")):
            return dec.name
    return None


def _binds_property(fd) -> bool:
    return bool(fd.decorators) and decorator_name(fd.decorators[0]) == "property"


def _defines_property(fd) -> bool:
    for dec in fd.decorators:
        if decorator_name(dec) in ("property", "abstractproperty", "abc.abstractproperty"):
            return True
    return False


def _accessors_of_other_descriptors(body):
    """Indexes of the functions whose ``@name.setter`` or ``@name.deleter``
    calls a method of something that no ``@property def name`` made, such as
    a types.DynamicClassAttribute, and of the function that made it."""
    roots = {}
    found = []
    for index in range(len(body)):
        stmt = body[index]
        if not isinstance(stmt, FuncDef):
            continue
        if _accessor_kind(stmt) is None:
            roots[stmt.name] = index
        elif stmt.name not in roots:
            found.append(index)
        elif not _defines_property(body[roots[stmt.name]]):
            found.append(index)
            if roots[stmt.name] not in found:
                found.append(roots[stmt.name])
    return found


def _bound_by_assignment(body):
    """Indexes of the functions that class_gen, which keeps one method for a
    name, cannot bind itself: those a later ``def`` of the name replaces, and
    the functions of a property that defines one kind of accessor twice or
    has an accessor whose value is only known at class creation."""
    chains = {}
    replaced = []
    for index in range(len(body)):
        stmt = body[index]
        if not isinstance(stmt, FuncDef):
            continue
        kind = _accessor_kind(stmt)
        chain = chains.get(stmt.name)
        if chain is None:
            chains[stmt.name] = [(index, kind)]
            continue
        if kind is None:
            replaced.extend([item[0] for item in chain])
            chains[stmt.name] = [(index, kind)]
        else:
            chain.append((index, kind))
    for name in chains:
        chain = chains[name]
        kinds = [item[1] for item in chain if item[1] is not None]
        at_creation = False
        if kinds and _binds_property(body[chain[0][0]]):
            for item in chain:
                if _splittable(body[item[0]]):
                    at_creation = True
        if at_creation or len(set(kinds)) != len(kinds):
            replaced.extend([item[0] for item in chain])
    return replaced


def _with_accessor(fd, dyn, kind, value):
    """``name.setter(value)`` as the property it returns: ``name``, whose
    ``kind`` accessor is ``value``."""
    replaced = "fset" if kind == "setter" else "fdel"
    accessors = []
    for name in ("fget", "fset", "fdel"):
        if name == replaced:
            accessors.append(value)
        else:
            accessors.append(Attr(fd.span, dyn, Name(fd.span, dyn, fd.name), name))
    return Call(fd.span, dyn, Name(fd.span, dyn, "property"), tuple(accessors))


def _ignored_by_class_gen(dec) -> bool:
    name = decorator_name(dec)
    return (native_method_decorator(dec) and name not in _KIND_DECORATORS
            and not name.endswith(".setter") and not name.endswith(".deleter"))


def _has_no_receiver_parameter(fd) -> bool:
    """Whether a plain function of a class body declares no positional
    parameter that could be the receiver: ``def f():``, ``def f(*args):``.

    A function that ``@staticmethod`` covers directly needs none, and
    type.__new__ makes ``__new__`` and the implicit class methods so.
    """
    if fd.args and fd.args[0].kind in ("pos", "pos_only"):
        return False
    if fd.name == "__new__" or implicit_classmethod(fd.name):
        return False
    return not fd.decorators or decorator_name(fd.decorators[len(fd.decorators) - 1]) != "staticmethod"


def split_general_method_decorators(body):
    """A class body with each generally decorated method split in two.

    So is each method a later ``def`` of its name replaces: the body runs
    them all, in order, and the last one stays bound. Each function then
    needs a hidden name of its own; class_body_statements numbers its names
    from 1000.

    A function without a receiver parameter is split as well. class_gen
    passes a method's receiver apart from ``*args``, so the hidden function
    is a static method and the name binds its ``__func__``, which takes the
    receiver, when there is one, as an ordinary argument.
    """
    out = []
    dyn = DynType(name="dyn")
    replaced = _bound_by_assignment(body)
    others = _accessors_of_other_descriptors(body)
    split = []
    for index in range(len(body)):
        stmt = body[index]
        unreceived = isinstance(stmt, FuncDef) and _has_no_receiver_parameter(stmt)
        if isinstance(stmt, FuncDef) and (
                index in replaced or index in others or unreceived or _splittable(stmt)):
            hidden = HIDDEN_METHOD_PREFIX + stmt.name
            if stmt.name in split:
                hidden = hidden_definition_name(len(split), stmt.name)
            split.append(stmt.name)
            position = len(stmt.decorators) - 1
            kind = ()
            if unreceived:
                kind = (Name(stmt.span, dyn, "staticmethod"),)
            elif position >= 0 and decorator_name(stmt.decorators[position]) in ("staticmethod", "classmethod"):
                # The kind says what the first parameter is; the hidden name
                # then reads as the staticmethod or classmethod object.
                kind = (stmt.decorators[position],)
                position = position - 1
            # A code object starts at the first decorator.
            span = stmt.span
            if stmt.decorators:
                span = replace(span, line=stmt.decorators[0].span.line)
            out.append(replace(stmt, name=hidden, decorators=kind, span=span))
            value = Name(stmt.span, dyn, hidden)
            if unreceived:
                value = Attr(stmt.span, dyn, value, "__func__")
            while position >= 0:
                dec = stmt.decorators[position]
                accessor = _accessor_kind(replace(stmt, decorators=(dec,)))
                if accessor is not None and index not in others:
                    value = _with_accessor(stmt, dyn, accessor, value)
                elif not _ignored_by_class_gen(dec) or (
                        decorator_name(dec) in _ABSTRACT_DECORATORS and (unreceived or _splittable(stmt))):
                    # The value reads its own abstractness, so an abstract
                    # marker among general decorators has to run too.
                    value = Call(stmt.span, dyn, dec, (value,))
                position = position - 1
            out.append(Assign(stmt.span, (Name(stmt.span, dyn, stmt.name),), value))
        else:
            out.append(stmt)
    return tuple(out)
