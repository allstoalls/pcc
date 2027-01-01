"""typing's run-time objects: TypeVar, Generic, Protocol and generic aliases.

pcc resolves ``typing`` imports at compile time, so the provider of those
names never runs. These are the values the names have at run time, as in
CPython, where the _typing module and typing.py define them:
``T = TypeVar("T")`` is a type variable, ``class Box(Generic[T])`` has
Generic in its MRO and ``Box.__parameters__ == (T,)``, and ``Box[int]`` is
an alias whose ``__origin__`` is Box. Name and class lowering reach this
module through the runtime (py_typing_attr); a program whose source uses
these names includes it.

``class Box[T]``, ``def f[T]`` and ``type A = ...`` make their objects with
_type_parameter and _type_alias (pcc/frontends/python/type_parameters.py).

The other names of typing (Optional, List, ParamSpec, ...) are in
_typing_forms, which a program contains only when it evaluates one.

Not provided: the DeprecationWarning of a check with a protocol that only
inherits @runtime_checkable.
"""

from abc import ABCMeta


class _NoDefaultType:
    """The type of the NoDefault singleton."""

    def __repr__(self):
        return "typing.NoDefault"


NoDefault = _NoDefaultType()
_cache = {}
# The bounded, ordered cache of typing._GenericAlias.__getitem__ is separate
# from the one for class subscripts. Pair[T][int] and Pair[int] compare
# equal but come from different subscriptions.
_specializations = {}
_SPECIALIZATION_LIMIT = 128
# For calls that running source makes, typing.py puts a function here that
# names the calling module; in compiled code the compiler passes the name.
_callers = []


def _module_of_caller():
    return _callers[0]() if _callers else None


def _is_dunder(attr):
    return attr.startswith("__") and attr.endswith("__")


def _type_repr(obj):
    """typing._type_repr: a type as module.qualname, builtins bare."""
    if isinstance(obj, tuple):
        return "[" + ", ".join(_type_repr(t) for t in obj) + "]"
    if obj is ...:
        return "..."
    if isinstance(obj, TypeAliasType):
        return obj.__module__ + "." + obj.__name__
    if isinstance(obj, type):
        qualname = getattr(obj, "__qualname__", None) or obj.__name__
        module = getattr(obj, "__module__", "builtins")
        if module == "builtins":
            return qualname
        return module + "." + qualname
    if type(obj).__name__ in ("function", "builtin_function_or_method"):
        module = obj.__module__
        if module is None:
            # A method of a builtin type: the module of the object it is bound to.
            owner = getattr(obj, "__self__", None)
            if owner is not None:
                module = (owner if isinstance(owner, type) else type(owner)).__module__
        if module is None or module == "builtins":
            return obj.__qualname__
        return module + "." + obj.__qualname__
    return repr(obj)


class ForwardRef:
    """Wrapper that holds a forward reference (annotationlib.ForwardRef).

    Constructor arguments:
    * arg: a string representing the code to be evaluated.
    * module: the module where the forward reference was created.
      Must be a string, not a module object.
    * owner: The owning object (module, class, or function).
    * is_argument: Does nothing, retained for compatibility.
    * is_class: True if the forward reference was created in class scope.

    """

    # annotationlib._Stringifier has the same slots and becomes one of these.
    __slots__ = (
        "__forward_is_argument__",
        "__forward_is_class__",
        "__forward_module__",
        "__weakref__",
        "__arg__",
        "__globals__",
        "__extra_names__",
        "__code__",
        "__text_node__",
        "__cell__",
        "__owner__",
        "__stringifier_dict__",
        "__resolved_str_cache__",
    )
    _union_member = True

    def __init__(self, arg, *, module=None, owner=None, is_argument=True, is_class=False):
        if not isinstance(arg, str):
            raise TypeError(f"Forward reference must be a string -- got {arg!r}")
        self.__arg__ = arg
        self.__forward_is_argument__ = is_argument
        self.__forward_is_class__ = is_class
        self.__forward_module__ = module
        self.__owner__ = owner
        # annotationlib gives the ones it makes the names they were read with.
        self.__globals__ = None
        self.__cell__ = None
        self.__extra_names__ = None
        self.__code__ = None
        self.__text_node__ = None
        self.__resolved_str_cache__ = None

    def __init_subclass__(cls, /, *args, **kwds):
        raise TypeError("Cannot subclass ForwardRef")

    def evaluate(self, *, globals=None, locals=None, type_params=None, owner=None, format=1):
        """Evaluate the forward reference and return the value.

        If the forward reference cannot be evaluated, raise an exception.
        """
        # Its text is evaluated by a parser that few programs need: the import
        # is linked for one that names evaluate.
        from annotationlib import _evaluate
        return _evaluate(self, globals=globals, locals=locals, type_params=type_params, owner=owner, format=format)

    @property
    def __forward_arg__(self):
        return self.__arg__

    @property
    def __resolved_str__(self):
        # __forward_arg__ with any names from __extra_names__ replaced
        # with the type_repr of the value they represent
        if self.__resolved_str_cache__ is None:
            text = self.__arg__
            for name, value in (self.__extra_names__ or {}).items():
                text = text.replace(name, _type_repr(value))
            self.__resolved_str_cache__ = text
        return self.__resolved_str_cache__

    @property
    def __forward_code__(self):
        from annotationlib import _forward_code
        return _forward_code(self)

    def _identity(self):
        cell = self.__cell__
        names = self.__extra_names__
        return (
            self.__arg__,
            self.__forward_module__,
            id(self.__globals__),  # dictionaries are not hashable, so hash by identity
            self.__forward_is_class__,
            # Two separate cells are always considered unequal in forward refs.
            tuple(sorted([(name, id(held)) for name, held in cell.items()])) if isinstance(cell, dict) else id(cell),
            self.__owner__,
            tuple(sorted(names.items())) if names else None,
        )

    def __eq__(self, other):
        if not isinstance(other, ForwardRef):
            return NotImplemented
        return self._identity() == other._identity()

    def __hash__(self):
        return hash(self._identity())

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __repr__(self):
        extra = []
        if self.__forward_module__ is not None:
            extra.append(f", module={self.__forward_module__!r}")
        if self.__forward_is_class__:
            extra.append(", is_class=True")
        if self.__owner__ is not None:
            extra.append(f", owner={self.__owner__!r}")
        return f"ForwardRef({self.__resolved_str__!r}{''.join(extra)})"


ForwardRef.__module__ = "annotationlib"


def _type_convert(arg, module=None, *, allow_special_forms=False, owner=None):
    """None is type(None) and a string is a ForwardRef."""
    if arg is None:
        return type(None)
    if isinstance(arg, str):
        return ForwardRef(arg, module=module, is_class=allow_special_forms, owner=owner)
    return arg


class _Final:
    """A class that only a class with the keyword ``_root`` can derive from."""

    __slots__ = ("__weakref__",)

    def __init_subclass__(cls, /, *args, **kwds):
        if "_root" not in kwds:
            raise TypeError("Cannot subclass special typing classes")


class _NotIterable:
    """What an object with ``__getitem__`` needs so that iter() refuses it."""

    __slots__ = ()
    __iter__ = None


class _SpecialForm(_Final, _NotIterable, _root=True):
    """A name of typing that is no class, such as Optional: the function
    ``getitem`` makes ``form[parameters]`` and gives the form its name."""

    _union_member = True
    # 1: a type on its own (Never); 2: one where a class or function is
    # annotated (ClassVar); 0: only with parameters (Optional).
    _plain = 0

    def __init__(self, getitem):
        self._name = getitem.__name__
        self._getitem = getitem
        self.__doc__ = getitem.__doc__

    def __getattr__(self, item):
        if item == "__name__" or item == "__qualname__":
            return self._name
        raise AttributeError(item)

    def __mro_entries__(self, bases):
        raise TypeError("Cannot subclass " + repr(self))

    def __repr__(self):
        return "typing." + self._name

    def __reduce__(self):
        return self._name

    def __call__(self, *args, **kwds):
        raise TypeError("Cannot instantiate " + repr(self))

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __instancecheck__(self, obj):
        raise TypeError(repr(self) + " cannot be used with isinstance()")

    def __subclasscheck__(self, cls):
        raise TypeError(repr(self) + " cannot be used with issubclass()")

    def __getitem__(self, parameters):
        return self._getitem(self, parameters)


def _special_form(name, getitem):
    """The form ``name``, for a ``getitem`` that several forms share."""
    form = _SpecialForm(getitem)
    form._name = name
    form.__doc__ = None
    return form


def _union(left, right):
    """``left | right`` where an operand is an object of this module."""
    from pcc.extern import c_obj, extern
    union_of = extern("py_typing_union", (c_obj, c_obj), c_obj)
    return union_of(_type_convert(left), _type_convert(right))


def _type_check(arg, msg, is_argument=True, module=None, *, allow_special_forms=False, owner=None):
    """``arg``, if it can stand where a type is expected. ClassVar and Final
    cannot, but for ``allow_special_forms`` and for a Final that is no
    argument."""
    arg = _type_convert(arg, module=module, allow_special_forms=allow_special_forms, owner=owner)
    if isinstance(arg, _BaseGenericAlias):
        origin = arg.__origin__
        if (origin is Generic or origin is Protocol
                or isinstance(origin, _SpecialForm) and origin._plain == 2 and not allow_special_forms
                and (is_argument or origin._name != "Final")):
            raise TypeError(str(arg) + " is not valid as type argument")
        return arg
    if isinstance(arg, _SpecialForm):
        if arg._plain == 1 or allow_special_forms and arg._plain == 2:
            return arg
        raise TypeError("Plain " + str(arg) + " is not valid as type argument")
    if arg is Generic or arg is Protocol:
        raise TypeError("Plain " + str(arg) + " is not valid as type argument")
    if type(arg) is tuple:
        raise TypeError(msg + " Got " + repr(arg)[:100] + ".")
    return arg


_unread = object()


class _ConstEvaluator:
    """An evaluate function for a value that is known (constevaluator)."""

    def __init__(self, value):
        self._value = value

    def __call__(self, format=1, /):
        value = self._value
        if format != 4:
            return value
        if type(value) is tuple:
            return "(" + ", ".join([_type_repr(item) for item in value]) + ")"
        return _type_repr(value)

    def __repr__(self):
        return "<constevaluator " + repr(self._value) + ">"


class _TypeParameter:
    """What TypeVar and ParamSpec share. The parameters of a type parameter
    list have functions for what is evaluated when first read, by name in
    ``_evaluators``."""

    _union_member = True

    def __init__(self, name, constraints, bound, covariant, contravariant, infer_variance, default, module):
        kind = type(self).__name__
        if not isinstance(name, str):
            raise TypeError(kind + "() argument 'name' must be str, not " + type(name).__name__)
        if covariant and contravariant:
            raise ValueError("Bivariant types are not supported.")
        if infer_variance and (covariant or contravariant):
            raise ValueError("Variance cannot be specified with infer_variance.")
        if bound is not None:
            bound = _type_check(bound, "Bound must be a type.")
        if len(constraints) == 1:
            raise TypeError("A single constraint is not allowed")
        if constraints and bound is not None:
            raise TypeError("Constraints cannot be combined with bound=...")
        self.__name__ = name
        if module is None:
            module = _module_of_caller()
        if module is not None:
            self.__module__ = module
        self._bound = bound
        self._constraints = tuple(constraints)
        self._evaluators = {}
        self.__covariant__ = bool(covariant)
        self.__contravariant__ = bool(contravariant)
        self.__infer_variance__ = bool(infer_variance)
        if default is not NoDefault:
            default = _type_convert(default)
        self._default = default

    @property
    def __bound__(self):
        if self._bound is _unread:
            self._bound = self._evaluators["bound"](1)
        return self._bound

    @property
    def __default__(self):
        if self._default is _unread:
            self._default = self._evaluators["default"](1)
        return self._default

    @property
    def evaluate_default(self):
        if "default" in self._evaluators:
            return self._evaluators["default"]
        return _ConstEvaluator(self._default)

    def __repr__(self):
        if self.__infer_variance__:
            prefix = ""
        elif self.__covariant__:
            prefix = "+"
        elif self.__contravariant__:
            prefix = "-"
        else:
            prefix = "~"
        return prefix + self.__name__

    def has_default(self):
        return self._default is not NoDefault

    def __typing_subst__(self, arg):
        return _type_check(arg, "Parameters to generic types must be types.")

    def __typing_prepare_subst__(self, alias, args):
        params = alias.__parameters__
        index = params.index(self)
        if index < len(args):
            return args
        if index == len(args) and self.has_default():
            return args + (self.__default__,)
        raise TypeError("Too few arguments for " + str(alias) + "; actual "
                        + str(len(args)) + ", expected at least " + str(index + 1))

    def __mro_entries__(self, bases):
        raise TypeError("Cannot subclass an instance of " + type(self).__name__)

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __reduce__(self):
        return self.__name__


class TypeVar(_TypeParameter):
    """Type variable (typing.TypeVar). The compiler gives a call the name of
    its module, which CPython takes from the calling frame."""

    def __init__(self, name, *constraints, bound=None, covariant=False, contravariant=False,
                 infer_variance=False, default=NoDefault, _module=None):
        super().__init__(name, constraints, bound, covariant, contravariant, infer_variance, default, _module)

    @property
    def __constraints__(self):
        if self._constraints is _unread:
            self._constraints = self._evaluators["constraints"](1)
        return self._constraints

    @property
    def evaluate_bound(self):
        if "bound" in self._evaluators:
            return self._evaluators["bound"]
        return None if self._bound is None else _ConstEvaluator(self._bound)

    @property
    def evaluate_constraints(self):
        if "constraints" in self._evaluators:
            return self._evaluators["constraints"]
        return _ConstEvaluator(self._constraints) if self._constraints else None


TypeVar.__module__ = "typing"


def _type_parameter(name, bound, constraints, default):
    """The TypeVar of a type parameter list. The last three are functions,
    called when their attribute is first read, or None."""
    result = TypeVar(name, infer_variance=True, _module="typing")
    if bound is not None:
        result._bound = _unread
        result._evaluators["bound"] = bound
    if constraints is not None:
        result._constraints = _unread
        result._evaluators["constraints"] = constraints
    return _with_default_evaluator(result, default)


def _with_default_evaluator(parameter, default):
    if default is not None:
        parameter._default = _unread
    parameter._evaluators["default"] = default
    return parameter


class TypeAliasType:
    """What a ``type`` statement binds (typing.TypeAliasType)."""

    _union_member = True

    def __init__(self, name, value, *, type_params=(), qualname=None, _module=None):
        if not isinstance(name, str):
            raise TypeError("typealias() argument 'name' must be str, not " + type(name).__name__)
        self.__name__ = name
        self.__qualname__ = name if qualname is None else qualname
        self.__type_params__ = tuple(type_params)
        if _module is None:
            _module = _module_of_caller()
        if _module is not None:
            self.__module__ = _module
        self._value = value
        self._evaluator = None

    @property
    def __value__(self):
        if self._value is _unread:
            self._value = self._evaluator(1)
        return self._value

    @property
    def evaluate_value(self):
        return _ConstEvaluator(self._value) if self._evaluator is None else self._evaluator

    @property
    def __parameters__(self):
        return self.__type_params__

    def __getitem__(self, args):
        if not self.__type_params__:
            raise TypeError("Only generic type aliases are subscriptable")
        from _pcc_type_alias import GenericAlias
        return GenericAlias(self, args)

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __repr__(self):
        return self.__qualname__


TypeAliasType.__module__ = "typing"


def _class_evaluator(evaluator, namespace):
    """Expose the one-argument evaluator while retaining this class's cell."""
    def evaluate(format=1):
        return evaluator(format, namespace[0])

    return evaluate


def _type_alias(qualname, evaluator, type_params, module):
    result = TypeAliasType(qualname.rpartition(".")[2], _unread, type_params=type_params, qualname=qualname, _module=module)
    result._evaluator = evaluator
    return result


def _collect_type_parameters(args, enforce_default_ordering=True, validate_all=False):
    """The type parameters in ``args`` in order of first appearance."""
    default_encountered = False
    parameters = []
    for t in args:
        if isinstance(t, type):
            pass
        elif isinstance(t, tuple):
            for x in t:
                for collected in _collect_type_parameters((x,)):
                    if collected not in parameters:
                        parameters.append(collected)
        elif hasattr(t, "__typing_subst__"):
            if t not in parameters:
                if enforce_default_ordering:
                    if t.has_default():
                        default_encountered = True
                    elif default_encountered:
                        raise TypeError("Type parameter " + repr(t) + " without a default"
                                        " follows type parameter with a default")
                parameters.append(t)
        elif (not validate_all and isinstance(t, _GenericAlias)
                and (t.__origin__ is Generic or t.__origin__ is Protocol)):
            parameters = list(t.__parameters__)
        else:
            for x in getattr(t, "__parameters__", ()):
                if x not in parameters:
                    parameters.append(x)
    return tuple(parameters)


def _check_generic_specialization(cls, arguments):
    expected_len = len(cls.__parameters__)
    if not expected_len:
        raise TypeError(str(cls) + " is not a generic class")
    actual_len = len(arguments)
    if actual_len != expected_len:
        if actual_len < expected_len:
            if cls.__parameters__[actual_len].has_default():
                return
            for param in cls.__parameters__:
                if param.has_default():
                    expected_len = expected_len - 1
            expect_val = "at least " + str(expected_len)
        else:
            expect_val = str(expected_len)
        many = "many" if actual_len > expected_len else "few"
        raise TypeError("Too " + many + " arguments for " + str(cls) + "; actual "
                        + str(actual_len) + ", expected " + expect_val)


def _generic_class_getitem(cls, args):
    """``cls[args]`` for Generic, Protocol and their subclasses."""
    if not isinstance(args, tuple):
        args = (args,)
    try:
        return _cache[(cls, args)]
    except (KeyError, TypeError):
        pass
    key = (cls, args)
    args = tuple(_type_convert(p) for p in args)
    if cls is Generic or cls is Protocol:
        if not args:
            raise TypeError("Parameter list to " + cls.__qualname__ + "[...] cannot be empty")
        for p in args:
            if not isinstance(p, _TypeParameter) and (
                    getattr(p, "__typing_is_unpacked_typevartuple__", False) is not True):
                raise TypeError("Parameters to " + cls.__name__ + "[...] must all be type variables "
                                "or parameter specification variables.")
        if len(set(args)) != len(args):
            raise TypeError("Parameters to " + cls.__name__ + "[...] must all be unique")
    else:
        parameters = cls.__parameters__
        for param in parameters:
            prepare = getattr(param, "__typing_prepare_subst__", None)
            if prepare is not None:
                args = prepare(cls, args)
        _check_generic_specialization(cls, args)
    alias = _GenericAlias(cls, args)
    try:
        _cache[key] = alias
    except TypeError:
        pass
    return alias


class Generic:
    """Abstract base class for generic types (typing.Generic)."""

    __slots__ = ()

    def __class_getitem__(cls, params):
        return _generic_class_getitem(cls, params)

    def __init_subclass__(cls, *args, **kwargs):
        super().__init_subclass__(*args, **kwargs)
        _generic_init_subclass(cls)


Generic.__module__ = "typing"


def _generic_init_subclass(cls):
    """Set ``cls.__parameters__`` from its original bases."""
    namespace = cls.__dict__
    tvars = []
    if "__orig_bases__" in namespace:
        error = Generic in cls.__orig_bases__
    else:
        error = Generic in cls.__bases__ and cls.__name__ != "Protocol"
    if error:
        raise TypeError("Cannot inherit from plain Generic")
    if "__orig_bases__" in namespace:
        tvars = _collect_type_parameters(cls.__orig_bases__, validate_all=True)
        gvars = None
        basename = None
        for base in cls.__orig_bases__:
            if isinstance(base, _GenericAlias) and (base.__origin__ is Generic or base.__origin__ is Protocol):
                if gvars is not None:
                    raise TypeError("Cannot inherit from Generic[...] multiple times.")
                gvars = base.__parameters__
                basename = base.__origin__.__name__
        if gvars is not None:
            missing = [str(t) for t in tvars if t not in gvars]
            if missing:
                listed = ", ".join(str(g) for g in gvars)
                raise TypeError("Some type variables (" + ", ".join(missing) + ") are"
                                " not listed in " + basename + "[" + listed + "]")
            tvars = gvars
    cls.__parameters__ = tuple(tvars)


# What a protocol class can define without making it a member.
EXCLUDED_ATTRIBUTES = frozenset((
    "__abstractmethods__", "__annotate__", "__annotate_func__", "__annotations__", "__annotations_cache__",
    "__class_getitem__", "__dict__", "__doc__", "__firstlineno__", "__init__", "__match_args__", "__module__",
    "__new__", "__non_callable_proto_members__", "__orig_bases__", "__orig_class__", "__parameters__",
    "__protocol_attrs__", "__slots__", "__static_attributes__", "__subclasshook__", "__type_params__",
    "__typing_is_deprecated_inherited_runtime_protocol__", "__weakref__", "_is_protocol",
    "_is_runtime_protocol", "_MutableMapping__marker",
))
# The classes that a protocol can derive from although they are none.
_PROTOCOL_BASES = {
    "collections.abc": (
        "Callable", "Awaitable", "Iterable", "Iterator", "AsyncIterable", "AsyncIterator", "Hashable", "Sized",
        "Container", "Collection", "Reversible", "Buffer",
    ),
    "contextlib": ("AbstractContextManager", "AbstractAsyncContextManager"),
    "io": ("Reader", "Writer"),
    "os": ("PathLike",),
}


def _annotated_names(cls):
    """The names that the body of ``cls`` annotates."""
    names = cls.__dict__.get("__annotate_func__")
    if isinstance(names, tuple):
        # The module that defines the class compiled only the names.
        return names
    try:
        return tuple(cls.__annotations__)
    except NameError:
        try:
            import annotationlib
        except ModuleNotFoundError:
            pass
        else:
            return tuple(annotationlib.get_annotations(cls, format=annotationlib.Format.FORWARDREF))
        raise


def _get_protocol_attrs(cls):
    """The members of a protocol: what it and the protocols above it define
    or annotate."""
    attrs = set()
    for base in cls.__mro__[:-1]:
        if base.__name__ == "Protocol" or base.__name__ == "Generic":
            continue
        for attr in (*base.__dict__, *_annotated_names(base)):
            if not attr.startswith("_abc_") and attr not in EXCLUDED_ATTRIBUTES:
                attrs.add(attr)
    return attrs


_MISSING = object()


def _static_class_attribute(cls, attr):
    """``attr`` in the namespace of ``cls`` or of a class above it."""
    for entry in cls.__mro__:
        namespace = entry.__dict__
        if attr in namespace:
            return namespace[attr]
    return _MISSING


def _static_attribute(instance, attr):
    """The attribute without running code of it (inspect.getattr_static), or
    _MISSING."""
    if isinstance(instance, type):
        found = _static_class_attribute(instance, attr)
        if found is not _MISSING:
            return found
        return _static_class_attribute(type(instance), attr)
    cls = type(instance)
    found = _static_class_attribute(cls, attr)
    if found is not _MISSING:
        return found
    if "__static_attributes__" not in cls.__dict__:
        # Not every builtin type lists its members (a file's does not), and
        # reading one of those runs no code of the program.
        return getattr(instance, attr, _MISSING)
    try:
        namespace = object.__getattribute__(instance, "__dict__")
    except AttributeError:
        return _MISSING
    return namespace.get(attr, _MISSING)


class _ProtocolMeta(ABCMeta):
    """The metaclass of protocols: isinstance() and issubclass() with a
    @runtime_checkable protocol compare members."""

    # A check that abc makes for a class above a protocol does not need
    # @runtime_checkable (py_abc_runtime.py).
    _abc_asks_directly = True

    def __init__(cls, name, bases, namespace, **kwargs):
        if name == "Protocol" and bases == (Generic,):
            return
        if Protocol in bases:
            for base in bases:
                if not (base is object or base is Generic
                        or base.__name__ in _PROTOCOL_BASES.get(base.__module__, ())
                        or issubclass(base, Generic) and getattr(base, "_is_protocol", False)):
                    raise TypeError("Protocols can only inherit from other protocols, got " + repr(base))
        if getattr(cls, "_is_protocol", False):
            cls.__protocol_attrs__ = _get_protocol_attrs(cls)

    def __subclasscheck__(cls, other):
        if cls is Protocol:
            return type.__subclasscheck__(cls, other)
        if getattr(cls, "_is_protocol", False):
            if not getattr(cls, "_is_runtime_protocol", False):
                _check_is_class(other)
                raise TypeError("Instance and class checks can only be used with @runtime_checkable protocols")
            if (cls.__non_callable_proto_members__
                    and cls.__dict__.get("__subclasshook__") is _proto_hook):
                _check_is_class(other)
                names = sorted(cls.__non_callable_proto_members__)
                raise TypeError("Protocols with non-method members don't support issubclass()."
                                " Non-method members: " + str(names)[1:-1] + ".")
        return ABCMeta.__subclasscheck__(cls, other)

    def __instancecheck__(cls, instance):
        # A member can be assigned in __init__, so this asks the instance.
        if cls is Protocol:
            return type.__instancecheck__(cls, instance)
        if not getattr(cls, "_is_protocol", False):
            return ABCMeta.__instancecheck__(cls, instance)
        if not getattr(cls, "_is_runtime_protocol", False):
            raise TypeError("Instance and class checks can only be used with @runtime_checkable protocols")
        if ABCMeta.__instancecheck__(cls, instance):
            return True
        for attr in cls.__protocol_attrs__:
            value = _static_attribute(instance, attr)
            if value is _MISSING or value is None and attr not in cls.__non_callable_proto_members__:
                return False
        return True


def _check_is_class(value):
    if not isinstance(value, type):
        raise TypeError("issubclass() arg 1 must be a class")


@classmethod
def _proto_hook(cls, other):
    if not cls.__dict__.get("_is_protocol", False):
        return NotImplemented
    for attr in cls.__protocol_attrs__:
        value = _static_class_attribute(other, attr)
        if value is None:
            return NotImplemented
        if value is _MISSING:
            if not (issubclass(other, Generic) and getattr(other, "_is_protocol", False)
                    and attr in other.__protocol_attrs__):
                return NotImplemented
    return True


def _no_init_or_replace_init(self, *args, **kwargs):
    """The __init__ of a protocol without one: it refuses an instance of the
    protocol, and gives a concrete class below it the __init__ it inherits."""
    cls = type(self)
    if cls._is_protocol:
        raise TypeError("Protocols cannot be instantiated")
    if cls.__init__ is not _no_init_or_replace_init:
        return
    for base in cls.__mro__:
        init = base.__dict__.get("__init__", _no_init_or_replace_init)
        if init is not _no_init_or_replace_init:
            cls.__init__ = init
            break
    else:
        cls.__init__ = object.__init__
    cls.__init__(self, *args, **kwargs)


class Protocol(Generic, metaclass=_ProtocolMeta):
    """Base class for protocol classes (typing.Protocol)."""

    __slots__ = ()
    _is_protocol = True
    _is_runtime_protocol = False

    def __init_subclass__(cls, *args, **kwargs):
        super().__init_subclass__(*args, **kwargs)
        if not cls.__dict__.get("_is_protocol", False):
            protocol = False
            for base in cls.__bases__:
                if base is Protocol:
                    protocol = True
            cls._is_protocol = protocol
        if "__subclasshook__" not in cls.__dict__:
            cls.__subclasshook__ = _proto_hook
        if cls._is_protocol and cls.__init__ is Protocol.__init__:
            cls.__init__ = _no_init_or_replace_init


for _class in (Protocol, _ProtocolMeta):
    _class.__module__ = "typing"


class _BaseGenericAlias(_Final, _root=True):
    """What a subscripted generic class and a bare alias such as ``List`` share."""

    _union_member = True
    # Whether __args__ holds the elements of an argument list (Callable).
    _flat = False

    def __init__(self, origin, args, *, inst=True, name=None):
        self._inst = inst
        self._name = name
        self.__origin__ = origin
        if not isinstance(args, tuple):
            args = (args,)
        self.__args__ = args
        enforce = origin is Generic or origin is Protocol
        self.__parameters__ = _collect_type_parameters(args, enforce_default_ordering=enforce)
        if not name:
            self.__module__ = origin.__module__

    def __call__(self, *args, **kwargs):
        if not self._inst:
            raise TypeError("Type " + str(self._name) + " cannot be instantiated; use "
                            + self.__origin__.__name__ + "() instead")
        result = self.__origin__(*args, **kwargs)
        try:
            result.__orig_class__ = self
        except Exception:
            pass
        return result

    def __mro_entries__(self, bases):
        if isinstance(self.__origin__, _SpecialForm):
            raise TypeError("Cannot subclass " + repr(self))
        if self._name:
            # typing's alias of a builtin or of an ABC: Generic joins the
            # bases unless a later one brings it.
            index = bases.index(self)
            for base in bases[index + 1:]:
                if (isinstance(base, _BaseGenericAlias)
                        or isinstance(base, type) and issubclass(base, Generic)):
                    return () if self.__origin__ in bases else (self.__origin__,)
            return (Generic,) if self.__origin__ in bases else (self.__origin__, Generic)
        if self.__origin__ is Generic:
            if Protocol in bases:
                return ()
            index = bases.index(self)
            for base in bases[index + 1:]:
                if isinstance(base, _BaseGenericAlias) and base is not self:
                    return ()
        return (self.__origin__,)

    def __getattr__(self, attr):
        if attr == "__name__" or attr == "__qualname__":
            return self._name or self.__origin__.__name__
        if not _is_dunder(attr):
            return getattr(self.__origin__, attr)
        raise AttributeError(attr)

    def __instancecheck__(self, obj):
        return self.__subclasscheck__(type(obj))

    def __subclasscheck__(self, cls):
        raise TypeError("Subscripted generics cannot be used with class and instance checks")

    def __eq__(self, other):
        if not isinstance(other, _BaseGenericAlias):
            return NotImplemented
        return self.__origin__ == other.__origin__ and self.__args__ == other.__args__

    def __hash__(self):
        return hash((self.__origin__, self.__args__))

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __getitem__(self, args):
        # CPython's typing._tp_cache keys the original arguments, before
        # converting a single argument into a tuple or resolving None.
        # Unhashable substitutions (e.g. a list of parameters) remain legal.
        key = (self, args)
        try:
            known = _specializations.pop(key, None)
        except TypeError:
            # An argument error below must not inherit this lookup failure
            # as its exception context.
            key = None
        else:
            if known is not None:
                _specializations[key] = known
                return known
        result = self._specialize(args)
        if key is None:
            return result
        # A substitution hook may itself subscribe an alias. Only install
        # successful results and preserve a recursively installed entry.
        _specializations.setdefault(key, result)
        if len(_specializations) > _SPECIALIZATION_LIMIT:
            del _specializations[next(iter(_specializations))]
        return result

    def _specialize(self, args):
        if self.__origin__ is Generic or self.__origin__ is Protocol:
            raise TypeError("Cannot subscript already-subscripted " + repr(self))
        if not self.__parameters__:
            raise TypeError(repr(self) + " is not a generic class")
        if not isinstance(args, tuple):
            args = (args,)
        args = tuple(_type_convert(p) for p in args)
        params = self.__parameters__
        for param in params:
            prepare = getattr(param, "__typing_prepare_subst__", None)
            if prepare is not None:
                args = prepare(self, args)
        if len(args) != len(params):
            many = "many" if len(args) > len(params) else "few"
            raise TypeError("Too " + many + " arguments for " + repr(self) + "; actual "
                            + str(len(args)) + ", expected " + str(len(params)))
        substitution = {}
        for index in range(len(params)):
            substitution[params[index]] = args[index]
        return self.copy_with(tuple(self._make_substitution(self.__args__, substitution)))

    def _make_substitution(self, args, substitution):
        new_args = []
        for old_arg in args:
            if isinstance(old_arg, type):
                new_args.append(old_arg)
                continue
            subst = getattr(old_arg, "__typing_subst__", None)
            if subst is not None:
                new_arg = subst(substitution[old_arg])
            else:
                subparams = getattr(old_arg, "__parameters__", ())
                if not subparams:
                    new_arg = old_arg
                else:
                    inner = []
                    for x in subparams:
                        if hasattr(x, "__typing_subst__") and isinstance(substitution[x], tuple) and (
                                type(x).__name__ == "TypeVarTuple"):
                            inner.extend(substitution[x])
                        else:
                            inner.append(substitution[x])
                    new_arg = old_arg[tuple(inner)]
            unpacked = getattr(old_arg, "__typing_is_unpacked_typevartuple__", False) is True
            if isinstance(new_arg, tuple) and (unpacked or self._flat):
                new_args.extend(new_arg)
            elif isinstance(old_arg, tuple):
                new_args.append(tuple(self._make_substitution(old_arg, substitution)))
            else:
                new_args.append(new_arg)
        return new_args

    def copy_with(self, args):
        return _GenericAlias(self.__origin__, args, name=self._name, inst=self._inst)

    def __repr__(self):
        if self._name:
            name = "typing." + self._name
        else:
            name = _type_repr(self.__origin__)
        if self.__args__:
            args = ", ".join(_type_repr(a) for a in self.__args__)
        else:
            args = "()"
        return name + "[" + args + "]"


class _GenericAlias(_BaseGenericAlias, _root=True):
    """A subscripted generic class: ``Box[int]``."""


for _class in (_NoDefaultType, _Final, _NotIterable, _SpecialForm, _BaseGenericAlias, _GenericAlias):
    _class.__module__ = "typing"
