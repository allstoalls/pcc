"""The typing module that a running program reads.

Compiled code seldom does: the compiler puts the objects that a module
evaluates into that module (pcc/frontends/python/typing_values.py). Source
that ``exec`` gets and ``getattr(typing, name)`` do, and find the same
objects, each in the ``_typing*`` module that defines it. A program contains
all of these when one of its modules imports typing and uses the module as a
value or calls exec, eval or compile. Elsewhere a name whose module is missing
raises ImportError.
"""

TYPE_CHECKING = False
__all__ = [
    "Annotated", "Any", "Callable", "ClassVar", "Concatenate", "Final", "ForwardRef", "Generic", "Literal",
    "Optional", "ParamSpec", "Protocol", "Tuple", "Type", "TypeVar", "TypeVarTuple", "Union", "AbstractSet",
    "Container", "ContextManager", "Hashable", "ItemsView", "Iterable", "Iterator", "KeysView", "Mapping",
    "MappingView", "MutableMapping", "MutableSequence", "MutableSet", "Sequence", "Sized", "ValuesView",
    "Awaitable", "AsyncIterator", "AsyncIterable", "Coroutine", "Collection", "AsyncGenerator",
    "AsyncContextManager", "Reversible", "SupportsAbs", "SupportsBytes", "SupportsComplex", "SupportsFloat",
    "SupportsIndex", "SupportsInt", "SupportsRound", "ChainMap", "Counter", "Deque", "Dict", "DefaultDict", "List",
    "OrderedDict", "Set", "FrozenSet", "NamedTuple", "TypedDict", "Generator", "BinaryIO", "IO", "Match",
    "Pattern", "TextIO", "AnyStr", "assert_type", "assert_never", "cast", "clear_overloads", "dataclass_transform",
    "disjoint_base", "evaluate_forward_ref", "final", "get_args", "get_origin", "get_overloads",
    "get_protocol_members", "get_type_hints", "is_protocol", "is_typeddict", "LiteralString", "Never", "NewType",
    "no_type_check", "NoDefault", "NoExtraItems", "NoReturn", "NotRequired", "overload", "override",
    "ParamSpecArgs", "ParamSpecKwargs", "ReadOnly", "Required", "reveal_type", "runtime_checkable", "Self", "Text",
    "TYPE_CHECKING", "TypeAlias", "TypeForm", "TypeGuard", "TypeIs", "TypeAliasType", "Unpack",
]
# The modules and the names that they define: typing_values.VALUE_MODULES and
# what source finds in the module besides.
_NAMES = {
    "_typing": (
        "EXCLUDED_ATTRIBUTES", "ForwardRef", "Generic", "NoDefault", "Protocol", "TypeAliasType", "TypeVar",
        "_BaseGenericAlias", "_Final", "_GenericAlias", "_ProtocolMeta", "_SpecialForm", "_collect_type_parameters", "_get_protocol_attrs", "_type_check",
        "_type_convert", "_type_repr",
    ),
    "_typing_aliases": (
        "AbstractSet", "AsyncGenerator", "AsyncIterable", "AsyncIterator", "Awaitable", "Callable", "Collection",
        "Container", "Coroutine", "Generator", "Hashable", "ItemsView", "Iterable", "Iterator", "KeysView",
        "Mapping", "MappingView", "MutableMapping", "MutableSequence", "MutableSet", "Reversible", "Sequence",
        "Sized", "ValuesView",
    ),
    "_typing_cache": (
        "_tp_cache",
    ),
    "_typing_collections": (
        "ChainMap", "Counter", "DefaultDict", "Deque", "OrderedDict",
    ),
    "_typing_contexts": (
        "AsyncContextManager", "ContextManager",
    ),
    "_typing_dicts": (
        "NoExtraItems", "TypedDict", "_TypedDictMeta", "is_typeddict",
    ),
    "_typing_forms": (
        "Annotated", "Any", "AnyStr", "ClassVar", "Dict", "Final", "FrozenSet", "List", "Literal", "LiteralString",
        "Never", "NewType", "NoReturn", "NotRequired", "Optional", "ReadOnly", "Required", "Self", "Set", "Text",
        "Tuple", "Type", "TypeAlias", "TypeForm", "TypeGuard", "TypeIs", "Union", "_ASSERT_NEVER_REPR_MAX_LENGTH",
        "GenericAlias", "_AnnotatedAlias", "_LiteralGenericAlias", "_SpecialGenericAlias",
        "_overload_dummy", "assert_never", "assert_type", "cast", "clear_overloads",
        "dataclass_transform", "disjoint_base", "final", "get_args", "get_origin", "get_overloads",
        "no_type_check", "overload", "override", "reveal_type",
    ),
    "_typing_hints": (
        "_UnionGenericAlias", "_eval_type", "evaluate_forward_ref", "get_type_hints",
    ),
    "_typing_params": (
        "Concatenate", "ParamSpec", "ParamSpecArgs", "ParamSpecKwargs", "TypeVarTuple", "Unpack",
        "_ConcatenateGenericAlias", "_UnpackGenericAlias",
    ),
    "_typing_patterns": (
        "Match", "Pattern",
    ),
    "_typing_protocols": (
        "BinaryIO", "IO", "SupportsAbs", "SupportsBytes", "SupportsComplex", "SupportsFloat", "SupportsIndex",
        "SupportsInt", "SupportsRound", "TextIO", "get_protocol_members", "is_protocol", "runtime_checkable",
    ),
    "_typing_tuples": (
        "NamedTuple", "NamedTupleMeta",
    ),
}


def _owner(name):
    """The module that defines ``name``, or None."""
    for module in _NAMES:
        if name in _NAMES[module]:
            return module
    return None


def _load(module):
    if module == "_typing":
        import _typing as found
    elif module == "_typing_aliases":
        import _typing_aliases as found
    elif module == "_typing_cache":
        import _typing_cache as found
    elif module == "_typing_collections":
        import _typing_collections as found
    elif module == "_typing_contexts":
        import _typing_contexts as found
    elif module == "_typing_dicts":
        import _typing_dicts as found
    elif module == "_typing_forms":
        import _typing_forms as found
    elif module == "_typing_hints":
        import _typing_hints as found
    elif module == "_typing_params":
        import _typing_params as found
    elif module == "_typing_patterns":
        import _typing_patterns as found
    elif module == "_typing_protocols":
        import _typing_protocols as found
    elif module == "_typing_tuples":
        import _typing_tuples as found
    return found


def _calling_module():
    """The name of the module whose code calls typing."""
    import sys

    depth = 0
    while True:
        name = sys._getframemodulename(depth)
        if name is None:
            return None
        if name != "typing" and name != "sys" and name not in _NAMES:
            return name
        depth += 1


def __getattr__(name):
    module = _owner(name)
    if module is None:
        raise AttributeError("module 'typing' has no attribute " + repr(name))
    try:
        callers = _load("_typing")._callers
        found = _load(module)
    except ModuleNotFoundError:
        raise ImportError("typing." + name + " is not part of this program, as none of its modules"
                          " imports typing and uses it as a value or calls exec, eval or compile") from None
    if not callers:
        callers.append(_calling_module)
    value = getattr(found, name)
    globals()[name] = value
    return value


def __dir__():
    return sorted({*globals(), *__all__})
