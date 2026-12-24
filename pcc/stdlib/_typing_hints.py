"""typing.get_type_hints and evaluate_forward_ref.

They evaluate annotations written as text, so a program that names one
contains the compiler's evaluator as well.
"""

import sys
import types

import _typing
import _typing_aliases
import _typing_forms
from _typing import ForwardRef, _GenericAlias
from _typing_forms import NotRequired, ReadOnly, Required, Union, _AnnotatedAlias


def _module_namespace(name):
    module = sys.modules.get(name)
    if module is None:
        return {}
    return module.__dict__


def _typing_names():
    """The names of typing. A module that imports ``Dict`` only to annotate
    has no such global: the compiler resolved the name."""
    names = {}
    for module in (_typing_aliases, _typing_forms, _typing):
        for name, value in module.__dict__.items():
            if not name.startswith("_"):
                names[name] = value
    return names


_names = _typing_names()


def _evaluate(text, globalns, localns):
    names = dict(_names)
    names.update(globalns)
    if localns is not None and localns is not globalns:
        names.update(localns)
    if text.startswith("*"):
        return eval("(" + text + ",)", names)[0]
    return eval(text, names)


def _eval_type(t, globalns, localns, guard=frozenset()):
    """``t`` with its forward references evaluated."""
    if isinstance(t, ForwardRef):
        text = t.__forward_arg__
        if text in guard:
            return t
        if t.__forward_module__ is not None:
            globalns = _module_namespace(t.__forward_module__)
        value = _evaluate(text, globalns, localns)
        if isinstance(value, str):
            value = ForwardRef(value)
        return _eval_type(value, globalns, localns, guard | {text})
    if isinstance(t, (_GenericAlias, types.GenericAlias, Union)):
        old = t.__args__
        args = []
        for arg in old:
            if isinstance(arg, str) and isinstance(t, types.GenericAlias):
                arg = ForwardRef(arg)
            args.append(_eval_type(arg, globalns, localns, guard))
        args = tuple(args)
        if args == old:
            return t
        return _with_arguments(t, args)
    return t


def _with_arguments(t, args):
    if isinstance(t, types.GenericAlias):
        return types.GenericAlias(t.__origin__, args)
    if isinstance(t, Union):
        return Union[args]
    return t.copy_with(args)


def evaluate_forward_ref(forward_ref, *, owner=None, globals=None, locals=None, type_params=None,
                         format=None, _recursive_guard=frozenset()):
    """``forward_ref`` evaluated as a type hint."""
    if globals is None:
        globals = _module_namespace(getattr(owner, "__module__", None) or "")
    if locals is None:
        locals = globals
    globals, locals = _with_type_params(type_params or getattr(owner, "__type_params__", ()),
                                        globals, locals, False)
    return _eval_type(forward_ref, globals, locals, _recursive_guard)


def _with_type_params(type_params, globalns, localns, is_class):
    if not type_params:
        return globalns, localns
    globalns = dict(globalns)
    localns = dict(localns)
    for param in type_params:
        if not is_class or param.__name__ not in globalns:
            globalns[param.__name__] = param
            localns.pop(param.__name__, None)
    return globalns, localns


def _strip_annotations(t):
    """``t`` without Annotated, Required, NotRequired and ReadOnly."""
    if isinstance(t, _AnnotatedAlias):
        return _strip_annotations(t.__origin__)
    if isinstance(t, _GenericAlias) and t.__origin__ in (Required, NotRequired, ReadOnly):
        return _strip_annotations(t.__args__[0])
    if isinstance(t, (_GenericAlias, types.GenericAlias, Union)):
        args = tuple(_strip_annotations(a) for a in t.__args__)
        if args == t.__args__:
            return t
        return _with_arguments(t, args)
    return t


def _hint(value, globalns, localns):
    if isinstance(value, str):
        value = ForwardRef(value)
    value = _eval_type(value, globalns, localns)
    return type(None) if value is None else value


def _class_annotations(cls):
    if cls.__module__ == "builtins":
        return {}
    return getattr(cls, "__annotations__", None) or {}


def get_type_hints(obj, globalns=None, localns=None, include_extras=False, *, format=None):
    """The type hints of a class, function or module, with the annotations
    written as text evaluated and, without ``include_extras``, Annotated
    stripped."""
    if format is not None and int(format) != 1:
        raise NotImplementedError("PCC-PY-TYPE-HINTS-FORMAT-UNIMPLEMENTED: get_type_hints(format=...)")
    if getattr(obj, "__no_type_check__", None):
        return {}
    hints = {}
    if isinstance(obj, type):
        for base in reversed(obj.__mro__):
            annotations = _class_annotations(base)
            if not annotations:
                continue
            base_globals = _module_namespace(base.__module__) if globalns is None else globalns
            base_locals = dict(vars(base)) if localns is None else localns
            if localns is None and globalns is None:
                # As in CPython: the module's globals come first.
                base_globals, base_locals = base_locals, base_globals
            base_globals, base_locals = _with_type_params(
                getattr(base, "__type_params__", ()), base_globals, base_locals, True)
            for name, value in annotations.items():
                hints[name] = _hint(value, base_globals, base_locals)
    else:
        annotations = getattr(obj, "__annotations__", None)
        if annotations is None:
            if isinstance(obj, types.ModuleType) or callable(obj):
                return {}
            raise TypeError(repr(obj) + " is not a module, class, or callable.")
        if globalns is None:
            if isinstance(obj, types.ModuleType):
                globalns = obj.__dict__
            else:
                inner = obj
                while hasattr(inner, "__wrapped__"):
                    inner = inner.__wrapped__
                globalns = _module_namespace(getattr(inner, "__module__", None) or "")
            if localns is None:
                localns = globalns
        elif localns is None:
            localns = globalns
        globalns, localns = _with_type_params(getattr(obj, "__type_params__", ()), globalns, localns, False)
        for name, value in annotations.items():
            hints[name] = _hint(value, globalns, localns)
    if include_extras:
        return hints
    return {name: _strip_annotations(value) for name, value in hints.items()}
