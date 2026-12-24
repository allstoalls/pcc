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

Not provided: runtime_checkable protocol checks, and refusing to instantiate
a protocol class.
"""


class _NoDefaultType:
    """The type of the NoDefault singleton."""

    def __repr__(self):
        return "typing.NoDefault"


NoDefault = _NoDefaultType()
_cache = {}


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
    return repr(obj)


class ForwardRef:
    """A string used as a type argument (typing.ForwardRef)."""

    _union_member = True

    def __init__(self, arg, is_argument=True, module=None, *, is_class=False):
        if not isinstance(arg, str):
            raise TypeError("Forward reference must be a string -- got " + repr(arg))
        self.__forward_arg__ = arg
        self.__forward_module__ = module
        self.__forward_is_class__ = is_class

    def __eq__(self, other):
        if not isinstance(other, ForwardRef):
            return NotImplemented
        return (self.__forward_arg__ == other.__forward_arg__
                and self.__forward_module__ == other.__forward_module__
                and self.__forward_is_class__ == other.__forward_is_class__)

    def __hash__(self):
        return hash((self.__forward_arg__, self.__forward_module__, self.__forward_is_class__))

    def __repr__(self):
        extra = ""
        if self.__forward_module__ is not None:
            extra = ", module=" + repr(self.__forward_module__)
        if self.__forward_is_class__:
            extra = extra + ", is_class=True"
        return "ForwardRef(" + repr(self.__forward_arg__) + extra + ")"


ForwardRef.__module__ = "typing"


def _type_convert(arg):
    """None is type(None) and a string is a ForwardRef."""
    if arg is None:
        return type(None)
    if isinstance(arg, str):
        return ForwardRef(arg)
    return arg


class _SpecialForm:
    """A name of typing that is no class, such as Optional: ``getitem``
    makes ``form[parameters]``."""

    _union_member = True
    # 1: a type on its own (Never); 2: one where a class or function is
    # annotated (ClassVar); 0: only with parameters (Optional).
    _plain = 0

    def __init__(self, name, getitem):
        self._name = name
        self._getitem = getitem
        self.__name__ = name
        self.__qualname__ = name
        self.__module__ = "typing"

    def __mro_entries__(self, bases):
        raise TypeError("Cannot subclass " + repr(self))

    def __repr__(self):
        return "typing." + self._name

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


def _union(left, right):
    """``left | right`` where an operand is an object of this module."""
    from pcc.extern import c_obj, extern
    union_of = extern("py_typing_union", (c_obj, c_obj), c_obj)
    return union_of(_type_convert(left), _type_convert(right))


def _type_check(arg, msg, allow_special_forms=False):
    arg = _type_convert(arg)
    if isinstance(arg, _GenericAlias):
        origin = arg.__origin__
        if (origin is Generic or origin is Protocol
                or isinstance(origin, _SpecialForm) and origin._plain == 2 and not allow_special_forms):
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


class TypeVar:
    """Type variable (typing.TypeVar)."""

    _union_member = True

    def __init__(self, name, *constraints, bound=None, covariant=False,
                 contravariant=False, infer_variance=False, default=NoDefault):
        if not isinstance(name, str):
            raise TypeError("TypeVar() argument 'name' must be str, not " + type(name).__name__)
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
        self._bound = bound
        self._constraints = tuple(constraints)
        self._later = {}
        self.__covariant__ = bool(covariant)
        self.__contravariant__ = bool(contravariant)
        self.__infer_variance__ = bool(infer_variance)
        if default is not NoDefault:
            default = _type_convert(default)
        self._default = default

    @property
    def __bound__(self):
        if "bound" in self._later:
            self._bound = self._later["bound"]()
            del self._later["bound"]
        return self._bound

    @property
    def __constraints__(self):
        if "constraints" in self._later:
            self._constraints = tuple(self._later["constraints"]())
            del self._later["constraints"]
        return self._constraints

    @property
    def __default__(self):
        if "default" in self._later:
            self._default = self._later["default"]()
            del self._later["default"]
        return self._default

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
        return "default" in self._later or self._default is not NoDefault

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


TypeVar.__module__ = "typing"


def _type_parameter(name, bound, constraints, default):
    """The TypeVar of a type parameter list. The last three are functions,
    called when their attribute is first read, or None."""
    result = TypeVar(name, infer_variance=True)
    if bound is not None:
        result._later["bound"] = bound
    if constraints is not None:
        result._later["constraints"] = constraints
    if default is not None:
        result._later["default"] = default
    return result


class TypeAliasType:
    """What a ``type`` statement binds (typing.TypeAliasType)."""

    _union_member = True

    def __init__(self, name, value, *, type_params=()):
        if not isinstance(name, str):
            raise TypeError("typealias() argument 'name' must be str, not " + type(name).__name__)
        self.__name__ = name
        self.__type_params__ = tuple(type_params)
        self._value = value
        self._later = None

    @property
    def __value__(self):
        if self._later is not None:
            self._value = self._later()
            self._later = None
        return self._value

    @property
    def __parameters__(self):
        return self.__type_params__

    def __getitem__(self, args):
        if not self.__type_params__:
            raise TypeError("Only generic type aliases are subscriptable")
        if not isinstance(args, tuple):
            args = (args,)
        return _GenericAlias(self, args)

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __repr__(self):
        return self.__name__


TypeAliasType.__module__ = "typing"


def _type_alias(name, later, type_params, module):
    result = TypeAliasType(name, None, type_params=type_params)
    result.__module__ = module
    result._later = later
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
            if not isinstance(p, TypeVar):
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


class Protocol(Generic):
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


Protocol.__module__ = "typing"


class _GenericAlias:
    """A subscripted generic class: ``Box[int]`` (typing._GenericAlias)."""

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
                if (isinstance(base, _GenericAlias)
                        or isinstance(base, type) and issubclass(base, Generic)):
                    return () if self.__origin__ in bases else (self.__origin__,)
            return (Generic,) if self.__origin__ in bases else (self.__origin__, Generic)
        if self.__origin__ is Generic:
            if Protocol in bases:
                return ()
            index = bases.index(self)
            for base in bases[index + 1:]:
                if isinstance(base, _GenericAlias) and base is not self:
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
        if not isinstance(other, _GenericAlias):
            return NotImplemented
        return self.__origin__ == other.__origin__ and self.__args__ == other.__args__

    def __hash__(self):
        return hash((self.__origin__, self.__args__))

    def __or__(self, other):
        return _union(self, other)

    def __ror__(self, other):
        return _union(other, self)

    def __getitem__(self, args):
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


for _class in (_NoDefaultType, _SpecialForm, _GenericAlias):
    _class.__module__ = "typing"
