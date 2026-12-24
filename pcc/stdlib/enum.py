"""Enumerations.

A class statement over an enum class tells a ``_Members`` record about each
value its body binds (pcc.frontends.python.enum_class_bodies), which chooses
the values of ``auto()`` and refuses a name bound twice. The record's
``__set_name__`` replaces the values by members, so the class is complete
before ``__init_subclass__`` and the class decorators run. A class whose
statement did not show that its base is an enum has no record: its members
come from its namespace.

``enum.property`` is no types.DynamicClassAttribute here: a program that only
declares an enum does not link types. """

__all__ = [
    "EnumType", "EnumMeta", "EnumDict", "Enum", "IntEnum", "StrEnum", "Flag", "IntFlag", "ReprEnum",
    "auto", "unique", "property", "verify", "member", "nonmember", "FlagBoundary", "STRICT", "CONFORM",
    "EJECT", "KEEP", "global_flag_repr", "global_enum_repr", "global_str", "global_enum", "EnumCheck",
    "CONTINUOUS", "NAMED_FLAGS", "UNIQUE", "pickle_by_global_name", "pickle_by_enum_name",
    "show_flag_values", "bin",
]


class nonmember:
    """A value that stays an ordinary attribute of the enum class."""

    def __init__(self, value):
        self.value = value


class member:
    """A value that becomes a member although it is a descriptor."""

    def __init__(self, value):
        self.value = value


class _Unset:
    def __repr__(self):
        return "_auto_null"


_UNSET = _Unset()


class auto:
    """A value the enum chooses when the class body binds it to a name."""

    def __init__(self, value=_UNSET):
        self.value = value

    def __repr__(self):
        return "auto(" + repr(self.value) + ")"


_DATA_TYPES = (int, str, float, bytes, tuple, complex)

_builtin_property = property

# Reserved names a class body may assign, which bind no member.
_HOOKS = ("_generate_next_value_", "_missing_", "_numeric_repr_", "_iter_member_",
          "_iter_member_by_value_", "_iter_member_by_def_", "_add_alias_", "_add_value_alias_")

# What presents a member, when only the builtin type of its value defines it.
_PRESENTATION = ("__repr__", "__str__", "__format__", "__reduce_ex__")

_FLAG_OPERATORS = ("__or__", "__and__", "__xor__", "__ror__", "__rand__", "__rxor__", "__invert__")


def _is_descriptor(value):
    return (hasattr(value, "__get__") or hasattr(value, "__set__")
            or hasattr(value, "__delete__"))


def _is_reserved(name):
    return (len(name) > 2 and name[0] == "_" and name[-1] == "_"
            and name[1] != "_" and name[-2] != "_")


def _is_dunder(name):
    return len(name) > 4 and name[:2] == "__" and name[-2:] == "__"


def _is_flag(cls):
    # FlagBoundary, which is an enum itself, exists before Flag does.
    return hasattr(cls, "_boundary_")


def _is_single_bit(number):
    return number > 0 and number & (number - 1) == 0


def _single_bits(number):
    """The powers of two ``number`` is made of, lowest first."""
    if number < 0:
        raise ValueError(repr(number) + " is not a positive integer")
    bits = []
    while number:
        bit = number & -number
        bits.append(bit)
        number = number ^ bit
    return bits


def show_flag_values(value):
    return _single_bits(value._value_ if isinstance(value, Enum) else value)


def _signed_bits(number, width):
    """``number`` in two's complement, its sign apart from its digits."""
    digits = max(width, number.bit_length())
    sign = "0b1" if number < 0 else "0b0"
    if digits == 0:
        return sign + " "
    return sign + " " + format(number & ((1 << digits) - 1), "0" + str(digits) + "b")


class _Members:
    """The names a class body has bound to member values so far."""

    def __init__(self, base, boundary=None):
        self.base = base
        self.boundary = boundary
        self.generate = base._generate_next_value_
        self.values = {}
        self.last = []
        self.ignored = []
        self.expected = None
        self.chose = False

    def choose(self, name, value):
        if value.value is _UNSET:
            value.value = self.generate(name, 1, len(self.values), self.last[:])
            self.chose = True
        self.last.append(value.value)
        return value.value

    def generate_with(self, function):
        if self.chose:
            raise TypeError("_generate_next_value_ must be defined before members")
        self.generate = function

    def ignore(self, names):
        """``_ignore_ = names``: these names are not members of the class."""
        names = names.replace(",", " ").split() if isinstance(names, str) else list(names)
        already = {name for name in names if name in self.values}
        if already:
            raise ValueError("_ignore_ cannot specify already set names: " + repr(already))
        self.ignored = names

    def order(self, names):
        """``_order_ = names``: the member names, in definition order."""
        self.expected = names.replace(",", " ").split() if isinstance(names, str) else names

    def define(self, name):
        """A function takes ``name``, which no member may have."""
        if name in self.values:
            raise TypeError(repr(name) + " already defined as " + repr(self.values[name]))

    def bind(self, name, value, function=None):
        """Record ``name = value`` and return what the body binds. ``function``
        is what the body bound to the name before."""
        if _is_reserved(name):
            if name == "_generate_next_value_":
                value = value if isinstance(value, staticmethod) else staticmethod(value)
                self.generate_with(value.__func__)
            if name in _HOOKS or name.startswith("_repr_"):
                return value
            raise ValueError("_sunder_ names, such as " + repr(name)
                             + ", are reserved for future Enum use")
        self.define(name)
        if name in self.ignored:
            return value
        if isinstance(value, nonmember):
            return value.value
        if _is_descriptor(value):
            return value
        if function is not None:
            raise TypeError(repr(name) + " already defined as " + repr(function))
        if isinstance(value, member):
            value = value.value
        if isinstance(value, auto):
            value = self.choose(name, value)
        elif isinstance(value, tuple) and any([isinstance(item, auto) for item in value]):
            items = [self.choose(name, item) if isinstance(item, auto) else item for item in value]
            value = tuple(items) if type(value) is tuple else type(value)(*items)
        else:
            self.last.append(value)
        self.values[name] = value
        return value

    def __set_name__(self, cls, name):
        type.__delattr__(cls, name)
        _build(cls, self)


class EnumDict(dict):
    """The namespace of a class body whose names become members: it chooses
    the values of auto() and refuses a name bound twice."""

    def __init__(self, cls_name=None):
        super().__init__()
        self._cls_name = cls_name
        self._record = _Members(Enum)

    def __setitem__(self, key, value):
        if self._cls_name is not None and key.startswith("_" + self._cls_name.lstrip("_") + "__"):
            pass
        elif key in ("_order_", "__order__"):
            key = "_order_"
            self._record.order(value)
        elif key == "_ignore_":
            self._record.ignore(value)
        elif not _is_dunder(key):
            value = self._record.bind(key, value, self.get(key))
        super().__setitem__(key, value)

    @property
    def _member_names(self):
        return dict.fromkeys(self._record.values)

    @property
    def _last_values(self):
        return self._record.last

    @property
    def member_names(self):
        return list(self._record.values)

    def update(self, members, **more_members):
        items = members.items() if hasattr(members, "keys") else members
        for name, value in items:
            self[name] = value
        for name, value in more_members.items():
            self[name] = value


def _record_of_namespace(cls):
    """The record of a class whose body reported nothing."""
    record = _Members(cls.__bases__[-1])
    private = "_" + cls.__name__.lstrip("_") + "__"
    namespace = dict(cls.__dict__)
    if "_generate_next_value_" in namespace:
        generate = namespace["_generate_next_value_"]
        record.generate_with(getattr(generate, "__func__", generate))
    for name in ("_ignore_", "_order_"):
        if name in namespace:
            type.__delattr__(cls, name)
    if "_ignore_" in namespace:
        record.ignore(namespace["_ignore_"])
    if "_order_" in namespace:
        record.order(namespace["_order_"])
    for name, value in namespace.items():
        if _is_dunder(name) or _is_reserved(name) or name.startswith(private):
            continue
        if isinstance(value, type) and value.__qualname__ == cls.__qualname__ + "." + name:
            continue
        bound = record.bind(name, value)
        if bound is not value:
            type.__setattr__(cls, name, bound)
    return record


def _data_type(cls):
    """The type that holds a member's value, or object."""
    found = []
    for chain in cls.__bases__:
        candidate = None
        for base in chain.__mro__:
            if base is object:
                continue
            if isinstance(base, EnumType):
                if base._member_type_ is not object:
                    if base._member_type_ not in found:
                        found.append(base._member_type_)
                    break
            elif (base in _DATA_TYPES or "__new__" in base.__dict__
                  or "__dataclass_fields__" in base.__dict__):
                chosen = candidate or base
                if chosen not in found:
                    found.append(chosen)
                break
            elif candidate is None:
                candidate = base
    if len(found) > 1:
        raise TypeError("too many data types for " + repr(cls.__name__) + ": " + repr(set(found)))
    return found[0] if found else object


def _data_repr(cls):
    """How a member shows its value, or None for ``repr``."""
    for chain in cls.__bases__:
        for base in chain.__mro__:
            if base is object:
                continue
            if isinstance(base, EnumType):
                return base._value_repr_
            if base in _DATA_TYPES:
                return base.__repr__
            if "__repr__" in base.__dict__:
                parameters = base.__dict__.get("__dataclass_params__")
                if parameters is not None and parameters.repr:
                    return _dataclass_repr
                return base.__dict__["__repr__"]
    return None


def _dataclass_repr(value):
    fields = value.__dataclass_fields__
    return ", ".join([name + "=" + repr(getattr(value, name))
                      for name in fields if fields[name].repr])


def _definer(cls, name):
    for base in cls.__mro__:
        if name in base.__dict__:
            return base
    return object


def _new_member(cls):
    """The ``__new__`` the class or a base of it defines, or None."""
    for base in cls.__mro__:
        if base is Enum or base in _DATA_TYPES or base is object:
            break
        if "__new__" in base.__dict__:
            return base.__new__
    return None


def _known_member(cls, value):
    try:
        return cls._value2member_map_.get(value)
    except TypeError:
        for found in cls._member_map_.values():
            if found._value_ == value:
                return found
    return None


class _Shared:
    """A member whose name a base class uses for a descriptor: the class
    answers with the member, and a member with the descriptor's value."""

    def __init__(self, found, descriptor):
        self.found = found
        self.descriptor = descriptor

    def __get__(self, instance, owner=None):
        if instance is None:
            return self.found
        return self.descriptor.__get__(instance, owner)

    def __set__(self, instance, value):
        self.descriptor.__set__(instance, value)

    def __delete__(self, instance):
        self.descriptor.__delete__(instance)


def _publish(cls, name, found):
    """Make ``found`` the member ``name`` of ``cls``."""
    known = cls._member_map_.get(name)
    if known is not None:
        if known is not found:
            raise NameError(repr(name) + " is already bound: " + repr(known))
        return
    stored = found
    for base in cls.__mro__[1:]:
        inherited = base.__dict__.get(name)
        if inherited is not None:
            if hasattr(inherited, "__get__") and hasattr(inherited, "__set__"):
                stored = _Shared(found, inherited)
            break
    type.__setattr__(cls, name, stored)
    cls._member_map_[name] = found


def _invert_negative(values):
    """A flag's negative value excludes bits from those the others define."""
    bits = 0
    negative = []
    for name, value in values.items():
        first = value[0] if isinstance(value, tuple) and value else value
        if isinstance(first, int):
            if first < 0:
                negative.append(name)
            else:
                bits = bits | first
    for name in negative:
        value = values[name]
        if isinstance(value, tuple):
            values[name] = (bits & value[0],) + value[1:]
        else:
            values[name] = bits & value


def _prepare(cls, record):
    """Give the class what looking up its members needs, before it has any."""
    for base in cls.__mro__[1:]:
        if isinstance(base, EnumType) and base._member_names_:
            raise TypeError("<enum " + repr(cls.__name__) + "> cannot extend " + repr(base))
    type.__setattr__(cls, "_member_names_", [])
    type.__setattr__(cls, "_member_map_", {})
    type.__setattr__(cls, "_value2member_map_", {})
    type.__setattr__(cls, "_member_type_", _data_type(cls))
    type.__setattr__(cls, "_new_member_", _new_member(cls))
    type.__setattr__(cls, "_value_repr_", _data_repr(cls))
    type.__setattr__(cls, "_use_args_", cls._new_member_ is not None or cls._member_type_ is not object)
    if ReprEnum in cls.__bases__:
        if cls._member_type_ is object:
            raise TypeError("ReprEnum subclasses must be mixed with a data type "
                            "(i.e. int, str, float, etc.)")
        for name in ("__str__", "__format__"):
            if name not in cls.__dict__:
                defining = cls._member_type_
                if name == "__str__" and defining in (int, float, tuple, bytes, complex):
                    name_of = "__repr__"
                else:
                    name_of = name
                type.__setattr__(cls, name, getattr(defining, name_of))
    for name in _PRESENTATION:
        # A mixed-in builtin type precedes Enum in the method resolution
        # order, but its members present themselves as an enum's.
        if _definer(cls, name) in _DATA_TYPES:
            for base in cls.__mro__:
                if isinstance(base, EnumType) and base is not cls and name in base.__dict__:
                    type.__setattr__(cls, name, base.__dict__[name])
                    break
    if _is_flag(cls):
        if record.boundary is not None:
            type.__setattr__(cls, "_boundary_", record.boundary)
        type.__setattr__(cls, "_flag_mask_", 0)
        type.__setattr__(cls, "_singles_mask_", 0)
        type.__setattr__(cls, "_all_bits_", 0)
        type.__setattr__(cls, "_inverted_", None)
        _invert_negative(record.values)
        for name in _FLAG_OPERATORS:
            if _definer(cls, name) in _DATA_TYPES:
                type.__setattr__(cls, name, Flag.__dict__[name])


def _create(cls, name, value):
    """The member ``name = value`` of the class, or the one it is an alias of."""
    data_type = cls._member_type_
    arguments = value if isinstance(value, tuple) else (value,)
    if data_type is tuple:
        arguments = (arguments,)
    if cls._new_member_ is not None:
        made = cls._new_member_(cls, *arguments)
    elif data_type in _DATA_TYPES:
        made = data_type.__new__(cls, *arguments)
    else:
        made = object.__new__(cls)
    if not hasattr(made, "_value_"):
        if data_type is object:
            made._value_ = value
        else:
            try:
                made._value_ = data_type(*arguments)
            except Exception as error:
                raise TypeError("_value_ not set in __new__, unable to create it") from error
    value = made._value_
    made._name_ = name
    made.__objclass__ = cls
    made.__init__(*arguments)
    made._sort_order_ = len(cls._member_names_)
    is_flag = _is_flag(cls)
    if is_flag:
        if isinstance(value, int):
            type.__setattr__(cls, "_flag_mask_", cls._flag_mask_ | value)
            if _is_single_bit(value):
                type.__setattr__(cls, "_singles_mask_", cls._singles_mask_ | value)
        type.__setattr__(cls, "_all_bits_", (1 << cls._flag_mask_.bit_length()) - 1)
    known = _known_member(cls, value)
    if known is not None:
        return known
    if not is_flag or isinstance(value, int) and _is_single_bit(value):
        # A flag of several bits, or of none, only names a combination.
        cls._member_names_.append(name)
    return made


def _build(cls, record):
    """Replace each recorded value of ``cls`` by a member."""
    for name in record.ignored:
        if name in cls.__dict__:
            type.__delattr__(cls, name)
    invalid = [name for name in record.values if name in ("mro", "")]
    if invalid:
        raise ValueError("invalid enum member name(s) " + ",".join([repr(name) for name in invalid]))
    _prepare(cls, record)
    for name, value in record.values.items():
        type.__delattr__(cls, name)
        made = _create(cls, name, value)
        _publish(cls, name, made)
        try:
            cls._value2member_map_.setdefault(made._value_, made)
        except TypeError:
            # An unhashable value is found by comparing it with each member's.
            pass
    if _is_flag(cls):
        ordered = [cls._member_map_[name]._value_ for name in cls._member_names_]
        type.__setattr__(cls, "_in_value_order_", ordered == sorted(ordered))
    if record.expected is not None:
        expected = [name for name in record.expected
                    if name not in cls._member_map_ or name in cls._member_names_]
        if expected != cls._member_names_:
            raise TypeError("member order does not match _order_:\n  " + repr(cls._member_names_)
                            + "\n  " + repr(expected))


class _MemberProperty:
    """A property of the members whose name a member can have too: the class
    answers with the member, or without one refuses the attribute."""

    member = None

    def __init__(self, fget=None, fset=None, fdel=None, doc=None):
        self.fget = fget
        self.fset = fset
        self.fdel = fdel
        self.__doc__ = doc or fget.__doc__
        self.overwrite_doc = doc is None
        self.__isabstractmethod__ = getattr(fget, "__isabstractmethod__", False)

    def __set_name__(self, ownerclass, name):
        self.name = name
        self.clsname = ownerclass.__name__

    def __get__(self, instance, ownerclass=None):
        if instance is None:
            if self.member is not None:
                return self.member
            raise AttributeError("%r has no attribute %r" % (ownerclass, self.name))
        if self.fget is not None:
            return self.fget(instance)
        try:
            return ownerclass._member_map_[self.name]
        except KeyError:
            raise AttributeError("%r has no attribute %r" % (ownerclass, self.name)) from None

    def __set__(self, instance, value):
        if self.fset is not None:
            return self.fset(instance, value)
        raise AttributeError("<enum %r> cannot set attribute %r" % (self.clsname, self.name))

    def __delete__(self, instance):
        if self.fdel is not None:
            return self.fdel(instance)
        raise AttributeError("<enum %r> cannot delete attribute %r" % (self.clsname, self.name))

    def getter(self, fget):
        doc = fget.__doc__ if self.overwrite_doc else None
        result = type(self)(fget, self.fset, self.fdel, doc or self.__doc__)
        result.overwrite_doc = self.overwrite_doc
        return result

    def setter(self, fset):
        result = type(self)(self.fget, fset, self.fdel, self.__doc__)
        result.overwrite_doc = self.overwrite_doc
        return result

    def deleter(self, fdel):
        result = type(self)(self.fget, self.fset, fdel, self.__doc__)
        result.overwrite_doc = self.overwrite_doc
        return result


_MemberProperty.__name__ = _MemberProperty.__qualname__ = "property"


class EnumType(type):
    def __init__(cls, *arguments, **keywords):
        if "_member_map_" not in cls.__dict__:
            _build(cls, _record_of_namespace(cls))

    def __call__(cls, value, names=_UNSET, *values, module=None, qualname=None, type=None,
                 start=1, boundary=None):
        if cls._member_map_:
            if names is not _UNSET:
                value = (value, names) + values
            return _look_up(cls, value)
        if names is _UNSET and type is None:
            raise TypeError(repr(cls) + " has no members; specify `names=()` if you meant to "
                            "create a new, empty, enum")
        return _create_class(cls, value, () if names is _UNSET else names, module, qualname,
                             type, start, boundary)

    def __bool__(cls):
        return True

    def __contains__(cls, value):
        if isinstance(value, cls):
            return True
        if _is_flag(cls):
            try:
                return isinstance(cls._missing_(value), cls)
            except ValueError:
                pass
        return _known_member(cls, value) is not None

    def __getitem__(cls, name):
        return cls._member_map_[name]

    def __iter__(cls):
        return iter([cls._member_map_[name] for name in cls._member_names_])

    def __reversed__(cls):
        return iter([cls._member_map_[name] for name in reversed(cls._member_names_)])

    def __len__(cls):
        return len(cls._member_names_)

    def __dir__(cls):
        names = {"__class__", "__contains__", "__doc__", "__getitem__", "__init_subclass__", "__iter__", "__len__",
                 "__members__", "__module__", "__name__", "__qualname__"}
        names.update(cls._member_map_ if _is_flag(cls) else cls._member_names_)
        if cls._new_member_ is not None or cls._member_type_ is not object:
            names.add("__new__")
        if cls._member_type_ is not object:
            names.update(dir(cls._member_type_))
        return sorted(names)

    def __instancecheck__(cls, instance):
        return type.__instancecheck__(cls, instance) or _expands_literals(cls, type(instance))

    def __subclasscheck__(cls, subclass):
        return type.__subclasscheck__(cls, subclass) or _expands_literals(cls, subclass)

    @property
    def __members__(cls):
        return cls._member_map_.keys().mapping

    @_MemberProperty
    def __signature__(cls):
        from inspect import Parameter, Signature
        if cls._member_names_:
            return Signature([Parameter('values', Parameter.VAR_POSITIONAL)])
        return Signature([Parameter('new_class_name', Parameter.POSITIONAL_ONLY),
                          Parameter('names', Parameter.POSITIONAL_OR_KEYWORD),
                          Parameter('module', Parameter.KEYWORD_ONLY, default=None),
                          Parameter('qualname', Parameter.KEYWORD_ONLY, default=None),
                          Parameter('type', Parameter.KEYWORD_ONLY, default=None),
                          Parameter('start', Parameter.KEYWORD_ONLY, default=1),
                          Parameter('boundary', Parameter.KEYWORD_ONLY, default=None)])

    def _convert_(cls, name, module, filter, source=None, *, boundary=None, as_global=False):
        """
        Create a new Enum subclass that replaces a collection of global constants
        """
        module_globals = _caller_module(module).__dict__
        converted = _old_convert_(cls, name, module, filter, source, boundary=boundary)
        type.__setattr__(converted, "__doc__", "An enumeration.")
        if as_global:
            global_enum(converted)
        else:
            module_globals.update(converted.__members__)
        module_globals[name] = converted
        return converted

    def __repr__(cls):
        kind = "flag" if _is_flag(cls) else "enum"
        return "<" + kind + " " + repr(cls.__name__) + ">"

    def __setattr__(cls, name, value):
        if name in cls.__dict__.get("_member_map_", {}):
            raise AttributeError("cannot reassign member " + repr(name))
        type.__setattr__(cls, name, value)

    def __delattr__(cls, name):
        if name in cls.__dict__.get("_member_map_", {}):
            raise AttributeError(repr(cls.__name__) + " cannot delete member " + repr(name) + ".")
        type.__delattr__(cls, name)


EnumMeta = EnumType


def _expands_literals(cls, subclass):
    """Whether ``subclass`` is an enum of literals that its module made without
    this one (pcc.frontends.python.intenum_classes)."""
    if not hasattr(subclass, "_pcc_enum_members_"):
        return False
    return cls is Enum or cls is IntEnum and type.__subclasscheck__(int, subclass)


def _caller_module(wanted=None):
    """The module ``wanted``, or the name of the one that called ``Enum("Name", names)``."""
    # An import here, read only for these two, adds no module to the program.
    import sys

    if wanted is not None:
        return sys.modules[wanted]
    frame = sys._getframe(1)
    while frame is not None:
        name = frame.f_globals.get("__name__")
        if name != __name__:
            return name
        frame = frame.f_back
    return None


def _look_up(cls, value):
    """The member ``cls(value)`` denotes."""
    if type(value) is cls:
        return value
    found = _known_member(cls, value)
    if found is not None:
        return found
    invalid = ValueError(repr(value) + " is not a valid " + cls.__qualname__)
    try:
        found = cls._missing_(value)
    except ValueError:
        raise
    except Exception as error:
        error.__context__ = invalid
        raise
    if isinstance(found, cls):
        return found
    if _is_flag(cls) and cls._boundary_ is EJECT and isinstance(found, int):
        return found
    if found is None:
        raise invalid
    error = TypeError("error in " + cls.__name__ + "._missing_: returned " + repr(found)
                      + " instead of None or a valid member")
    error.__context__ = invalid
    raise error


def _create_class(base, name, names, module, qualname, mixin, start, boundary):
    """``Enum("Name", names)``: a new class over the enum class ``base``."""
    record = _Members(base, boundary)
    if isinstance(names, str):
        names = names.replace(",", " ").split()
    if isinstance(names, (tuple, list)) and names and isinstance(names[0], str):
        last_values = []
        for count, item in enumerate(names):
            value = base._generate_next_value_(item, start, count, last_values[:])
            last_values.append(value)
            record.bind(item, value)
    else:
        for item in names:
            if isinstance(item, str):
                record.bind(item, names[item])
            else:
                record.bind(item[0], item[1])
    namespace = {"_pcc_members_": record}
    namespace.update(record.values)
    namespace["__module__"] = _caller_module() if module is None else module
    if qualname is not None:
        namespace["__qualname__"] = qualname
    bases = (base,) if mixin is None else (mixin, base)
    return type.__new__(type(base), name, bases, namespace)


class Enum(metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _member_type_ = object
    _new_member_ = None
    _value_repr_ = None
    _use_args_ = False

    def __init__(self, *arguments):
        pass

    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        if not last_values:
            return start
        try:
            last_value = sorted(last_values)[-1]
        except TypeError:
            raise TypeError("unable to sort non-numeric values") from None
        try:
            return last_value + 1
        except TypeError:
            raise TypeError("unable to increment " + repr(last_value)) from None

    @classmethod
    def _missing_(cls, value):
        return None

    def _add_alias_(self, name):
        _publish(type(self), name, self)

    def _add_value_alias_(self, value):
        cls = type(self)
        known = _known_member(cls, value)
        if known is None:
            cls._value2member_map_[value] = self
        elif known is not self:
            raise ValueError(repr(value) + " is already bound: " + repr(known))

    @property
    def name(self):
        return self._name_

    @name.setter
    def name(self, stored):
        raise AttributeError("<enum 'Enum'> cannot set attribute 'name'")

    @property
    def value(self):
        return self._value_

    @value.setter
    def value(self, stored):
        raise AttributeError("<enum 'Enum'> cannot set attribute 'value'")

    def __repr__(self):
        shown = type(self)._value_repr_ or repr
        return "<" + type(self).__name__ + "." + self._name_ + ": " + shown(self._value_) + ">"

    def __str__(self):
        return type(self).__name__ + "." + self._name_

    def __dir__(self):
        cls = type(self)
        names = {"__class__", "__doc__", "__eq__", "__hash__", "__module__"}
        if cls._member_type_ is not object:
            names.update(object.__dir__(self))
        members = cls._member_map_
        for name in self.__dict__:
            if name[0] != "_" and name not in members:
                names.add(name)
        for base in cls.__mro__:
            for name, value in base.__dict__.items():
                if name[0] == "_":
                    continue
                if name not in members or isinstance(value, (_builtin_property, _MemberProperty)):
                    names.add(name)
        return sorted(names)

    def __format__(self, spec):
        return format(str(self), spec)

    def __hash__(self):
        return hash(self._name_)

    def __reduce_ex__(self, protocol):
        return type(self), (self._value_,)

    def __copy__(self):
        return self

    def __deepcopy__(self, memo):
        return self


class ReprEnum(Enum, metaclass=EnumType):
    """An enum whose members str() and format() show as their values."""

    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}


class IntEnum(int, ReprEnum, metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _member_type_ = int
    _value_repr_ = int.__repr__

    def __repr__(self):
        return Enum.__repr__(self)

    def __str__(self):
        return int.__repr__(self)

    def __format__(self, spec):
        return int.__format__(self, spec)

    def __reduce_ex__(self, protocol):
        return type(self), (self._value_,)


class StrEnum(str, ReprEnum, metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _member_type_ = str
    _value_repr_ = str.__repr__

    def __new__(cls, *values):
        if len(values) > 3:
            raise TypeError("too many arguments for str(): " + repr(values))
        if len(values) == 1 and not isinstance(values[0], str):
            raise TypeError(repr(values[0]) + " is not a string")
        if len(values) >= 2 and not isinstance(values[1], str):
            raise TypeError("encoding must be a string, not " + repr(values[1]))
        if len(values) == 3 and not isinstance(values[2], str):
            raise TypeError("errors must be a string, not " + repr(values[2]))
        value = str(*values)
        made = str.__new__(cls, value)
        made._value_ = value
        return made

    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        return name.lower()

    def __repr__(self):
        return Enum.__repr__(self)

    def __str__(self):
        return str.__str__(self)

    def __format__(self, spec):
        return str.__format__(self, spec)

    def __reduce_ex__(self, protocol):
        return type(self), (self._value_,)


class FlagBoundary(StrEnum, metaclass=EnumType):
    """What a flag does with bits none of its members has."""

    _pcc_members_ = _Members(StrEnum)
    STRICT = _pcc_members_.bind("STRICT", "strict")
    CONFORM = _pcc_members_.bind("CONFORM", "conform")
    EJECT = _pcc_members_.bind("EJECT", "eject")
    KEEP = _pcc_members_.bind("KEEP", "keep")


STRICT = FlagBoundary.STRICT
CONFORM = FlagBoundary.CONFORM
EJECT = FlagBoundary.EJECT
KEEP = FlagBoundary.KEEP


def _flag_value(flag, other):
    """The bits ``other`` contributes to an operation on ``flag``."""
    if isinstance(other, type(flag)):
        return other._value_
    if flag._member_type_ is not object and isinstance(other, flag._member_type_):
        return other
    return NotImplemented


def _check_combined(flag, value, other, operator):
    for item, bits in ((flag, flag._value_), (other, value)):
        if bits is None:
            raise TypeError("'" + str(item) + "' cannot be combined with other flags with "
                            + operator)


class Flag(Enum, metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _boundary_ = STRICT
    _flag_mask_ = 0
    _singles_mask_ = 0
    _all_bits_ = 0
    _inverted_ = None
    _in_value_order_ = True

    @staticmethod
    def _numeric_repr_(value):
        return repr(value)

    @staticmethod
    def _generate_next_value_(name, start, count, last_values):
        if not count:
            return start if start is not None else 1
        last_value = max(last_values)
        try:
            return 1 << last_value.bit_length()
        except Exception:
            raise TypeError("invalid flag value " + repr(last_value)) from None

    @classmethod
    def _iter_member_by_value_(cls, value):
        return iter([cls._value2member_map_.get(bit)
                     for bit in _single_bits(value & cls._flag_mask_)])

    @classmethod
    def _iter_member_by_def_(cls, value):
        return iter(sorted(cls._iter_member_by_value_(value), key=lambda item: item._sort_order_))

    @classmethod
    def _iter_member_(cls, value):
        if cls._in_value_order_:
            return cls._iter_member_by_value_(value)
        return cls._iter_member_by_def_(value)

    @classmethod
    def _missing_(cls, value):
        """The combination of members that ``value`` is made of."""
        if not isinstance(value, int):
            raise ValueError(repr(value) + " is not a valid " + cls.__qualname__)
        mask = cls._flag_mask_
        singles = cls._singles_mask_
        every = cls._all_bits_
        boundary = cls._boundary_
        negative = None
        if value < ~every or value > every or value & (every ^ mask):
            if boundary is STRICT:
                width = max(value.bit_length(), mask.bit_length())
                raise ValueError(repr(cls) + " invalid value " + repr(value) + "\n    given "
                                 + _signed_bits(value, width) + "\n  allowed "
                                 + _signed_bits(mask, width))
            elif boundary is CONFORM:
                value = value & mask
            elif boundary is EJECT:
                return value
            elif boundary is KEEP:
                if value < 0:
                    value = max(every + 1, 1 << value.bit_length()) + value
            else:
                raise ValueError(repr(cls) + " unknown flag boundary " + repr(boundary))
        if value < 0:
            negative = value
            if boundary is EJECT or boundary is KEEP:
                value = every + 1 + value
            else:
                value = singles & value
        unknown = value & ~mask
        if unknown and boundary is not KEEP:
            raise ValueError(cls.__name__ + "(" + repr(value) + ") -->  unknown values "
                             + repr(unknown) + " [" + _signed_bits(unknown, 0) + "]")
        if cls._member_type_ is object:
            made = object.__new__(cls)
        else:
            made = cls._member_type_.__new__(cls, value)
        if not hasattr(made, "_value_"):
            made._value_ = value
        made._name_ = None
        if value:
            parts = []
            combined = 0
            for item in cls._iter_member_(value & singles):
                parts.append(item)
                combined = combined | item._value_
            if value & ~singles:
                for item in cls._member_map_.values():
                    bits = item._value_
                    if bits and bits & value == bits and item not in parts:
                        parts.append(item)
                        combined = combined | bits
            unknown = value ^ combined
            if combined:
                if unknown and boundary is STRICT:
                    raise ValueError(repr(cls) + ": no members with value " + repr(unknown))
                shown = "|".join([item._name_ for item in parts])
                if unknown:
                    shown = shown + "|" + cls._numeric_repr_(unknown)
                made._name_ = shown
        made = cls._value2member_map_.setdefault(value, made)
        if negative is not None:
            cls._value2member_map_[negative] = made
        return made

    def __contains__(self, other):
        if not isinstance(other, type(self)):
            raise TypeError("unsupported operand type(s) for 'in': " + repr(type(other).__qualname__)
                            + " and " + repr(type(self).__qualname__))
        return other._value_ & self._value_ == other._value_

    def __iter__(self):
        return type(self)._iter_member_(self._value_)

    def __len__(self):
        return self._value_.bit_count()

    def __bool__(self):
        return bool(self._value_)

    def __repr__(self):
        shown = (type(self)._value_repr_ or repr)(self._value_)
        if self._name_ is None:
            return "<" + type(self).__name__ + ": " + shown + ">"
        return "<" + type(self).__name__ + "." + self._name_ + ": " + shown + ">"

    def __str__(self):
        if self._name_ is None:
            return type(self).__name__ + "(" + repr(self._value_) + ")"
        return type(self).__name__ + "." + self._name_

    def __or__(self, other):
        value = _flag_value(self, other)
        if value is NotImplemented:
            return NotImplemented
        _check_combined(self, value, other, "|")
        return type(self)(self._value_ | value)

    def __and__(self, other):
        value = _flag_value(self, other)
        if value is NotImplemented:
            return NotImplemented
        _check_combined(self, value, other, "&")
        return type(self)(self._value_ & value)

    def __xor__(self, other):
        value = _flag_value(self, other)
        if value is NotImplemented:
            return NotImplemented
        _check_combined(self, value, other, "^")
        return type(self)(self._value_ ^ value)

    def __ror__(self, other):
        return self.__or__(other)

    def __rand__(self, other):
        return self.__and__(other)

    def __rxor__(self, other):
        return self.__xor__(other)

    def __invert__(self):
        if self._value_ is None:
            raise TypeError("'" + str(self) + "' cannot be inverted")
        if self._inverted_ is None:
            cls = type(self)
            if cls._boundary_ is EJECT or cls._boundary_ is KEEP:
                self._inverted_ = cls(~self._value_)
            else:
                self._inverted_ = cls(cls._singles_mask_ & ~self._value_)
        return self._inverted_


class IntFlag(int, ReprEnum, Flag, metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _member_type_ = int
    _value_repr_ = int.__repr__
    _boundary_ = KEEP

    def __repr__(self):
        return Flag.__repr__(self)

    def __str__(self):
        return int.__repr__(self)

    def __format__(self, spec):
        return int.__format__(self, spec)

    def __reduce_ex__(self, protocol):
        return type(self), (self._value_,)

    def __bool__(self):
        return self._value_ != 0

    def __or__(self, other):
        return Flag.__or__(self, other)

    def __and__(self, other):
        return Flag.__and__(self, other)

    def __xor__(self, other):
        return Flag.__xor__(self, other)

    def __ror__(self, other):
        return Flag.__or__(self, other)

    def __rand__(self, other):
        return Flag.__and__(self, other)

    def __rxor__(self, other):
        return Flag.__xor__(self, other)

    def __invert__(self):
        return Flag.__invert__(self)


def _aliases(enumeration):
    return [name + " -> " + found.name for name, found in enumeration.__members__.items()
            if name != found.name]


def unique(enumeration):
    """Class decorator that refuses two names for one value."""
    aliases = _aliases(enumeration)
    if aliases:
        raise ValueError("duplicate values found in " + repr(enumeration) + ": " + ", ".join(aliases))
    return enumeration


class EnumCheck(StrEnum, metaclass=EnumType):
    """What ``verify`` can check."""

    _pcc_members_ = _Members(StrEnum)
    CONTINUOUS = _pcc_members_.bind("CONTINUOUS", "no skipped integer values")
    NAMED_FLAGS = _pcc_members_.bind(
        "NAMED_FLAGS", "multi-flag aliases may not contain unnamed flags")
    UNIQUE = _pcc_members_.bind("UNIQUE", "one name per value")


CONTINUOUS = EnumCheck.CONTINUOUS
NAMED_FLAGS = EnumCheck.NAMED_FLAGS
UNIQUE = EnumCheck.UNIQUE


def _check_continuous(enumeration, kind):
    values = {item.value for item in enumeration}
    if len(values) < 2:
        return
    low = min(values)
    high = max(values)
    if kind == "flag":
        missing = [1 << bit for bit in range(low.bit_length(), high.bit_length() - 1)
                   if 1 << bit not in values]
    else:
        missing = [value for value in range(low + 1, high) if value not in values]
    if missing:
        message = ("invalid " + kind + " " + repr(enumeration.__name__) + ": missing values "
                   + ", ".join([str(value) for value in missing]))
        raise ValueError(message[:256])


def _check_named_flags(enumeration):
    known = [item.value for item in enumeration]
    names = []
    missing = 0
    for name, alias in enumeration._member_map_.items():
        if name in enumeration._member_names_ or alias.value < 0:
            continue
        missed = [bit for bit in _single_bits(alias.value) if bit not in known]
        if missed:
            names.append(name)
            for bit in missed:
                missing = missing | bit
    if not names:
        return
    if len(names) == 1:
        subject = "alias " + names[0] + " is missing"
    else:
        subject = "aliases " + ", ".join(names[:-1]) + " and " + names[-1] + " are missing"
    amount = "value " if _is_single_bit(missing) else "combined values of "
    raise ValueError("invalid Flag " + repr(enumeration.__name__) + ": " + subject + " " + amount
                     + hex(missing) + " [use enum.show_flag_values(value) for details]")


class verify:
    """Class decorator that checks an enumeration (see EnumCheck)."""

    def __init__(self, *checks):
        self.checks = checks

    def __call__(self, enumeration):
        if issubclass(enumeration, Flag):
            kind = "flag"
        elif issubclass(enumeration, Enum):
            kind = "enum"
        else:
            raise TypeError("the 'verify' decorator only works with Enum and Flag")
        for check in self.checks:
            if check is UNIQUE:
                aliases = _aliases(enumeration)
                if aliases:
                    raise ValueError("aliases found in " + repr(enumeration) + ": "
                                     + ", ".join(aliases))
            elif check is CONTINUOUS:
                _check_continuous(enumeration, kind)
            elif check is NAMED_FLAGS:
                _check_named_flags(enumeration)
        return enumeration


def _simple_enum(etype=Enum, *, boundary=None, use_args=None):
    """
    Class decorator that converts a normal class into an :class:`Enum`.  No
    safety checks are done, and some advanced behavior (such as
    :func:`__init_subclass__`) is not available.  Enum creation can be faster
    using :func:`_simple_enum`.

        >>> from enum import Enum, _simple_enum
        >>> @_simple_enum(Enum)
        ... class Color:
        ...     RED = auto()
        ...     GREEN = auto()
        ...     BLUE = auto()
        >>> Color
        <enum 'Color'>
    """
    # The decorator of a class statement does not come here: the statement is
    # compiled as one over the enum class (enum_class_bodies).
    def convert_class(cls):
        record = _Members(etype, boundary)
        namespace = {"_pcc_members_": record}
        private = "_" + cls.__name__ + "__"
        for name, value in cls.__dict__.items():
            if name in ("__dict__", "__weakref__"):
                continue
            if not (_is_dunder(name) or name.startswith(private) or _is_reserved(name)
                    or _is_descriptor(value)):
                value = record.bind(name, value)
            namespace[name] = value
        if namespace.get("__doc__") is None:
            namespace["__doc__"] = "An enumeration."
        return type.__new__(type(etype), cls.__name__, (etype,), namespace)

    return convert_class


def _old_convert_(etype, name, module, filter, source=None, *, boundary=None):
    """
    Create a new Enum subclass that replaces a collection of global constants
    """
    source = source.__dict__ if source else _caller_module(module).__dict__
    members = [(key, value) for key, value in source.items() if filter(key)]
    try:
        # sort by value
        members.sort(key=lambda t: (t[1], t[0]))
    except TypeError:
        # unless some values aren't comparable, in which case sort by name
        members.sort(key=lambda t: t[0])
    return etype(name, members, module=module, boundary=boundary or KEEP)


def _make_class_unpicklable(obj):
    """
    Make the given obj un-picklable.

    obj should be either a dictionary, or an Enum
    """
    def _break_on_call_reduce(self, proto):
        raise TypeError('%r cannot be pickled' % self)
    if isinstance(obj, dict):
        obj['__reduce_ex__'] = _break_on_call_reduce
        obj['__module__'] = '<unknown>'
    else:
        setattr(obj, '__reduce_ex__', _break_on_call_reduce)
        setattr(obj, '__module__', '<unknown>')


def pickle_by_global_name(self, protocol):
    return self.name


def pickle_by_enum_name(self, protocol):
    return getattr, (type(self), self._name_)


def global_enum_repr(self):
    """
    use module.enum_name instead of class.enum_name

    the module is the last module in case of a multi-module name
    """
    module = self.__class__.__module__.split('.')[-1]
    return '%s.%s' % (module, self._name_)


def global_flag_repr(self):
    """
    use module.flag_name instead of class.flag_name

    the module is the last module in case of a multi-module name
    """
    module = self.__class__.__module__.split('.')[-1]
    cls_name = self.__class__.__name__
    if self._name_ is None:
        return "%s.%s(%r)" % (module, cls_name, self._value_)
    if _is_single_bit(self._value_):
        return '%s.%s' % (module, self._name_)
    if self._boundary_ is not FlagBoundary.KEEP:
        return '|'.join(['%s.%s' % (module, name) for name in self.name.split('|')])
    else:
        name = []
        for n in self._name_.split('|'):
            if n[0].isdigit():
                name.append(n)
            else:
                name.append('%s.%s' % (module, n))
        return '|'.join(name)


def global_str(self):
    """
    use enum_name instead of class.enum_name
    """
    if self._name_ is None:
        cls_name = self.__class__.__name__
        return "%s(%r)" % (cls_name, self._value_)
    else:
        return self._name_


def global_enum(cls, update_str=False):
    """
    decorator that makes the repr() of an enum member reference its module
    instead of its class; also exports all members to the enum's module's
    global namespace
    """
    if issubclass(cls, Flag):
        cls.__repr__ = global_flag_repr
    else:
        cls.__repr__ = global_enum_repr
    if not issubclass(cls, ReprEnum) or update_str:
        cls.__str__ = global_str
    _caller_module(cls.__module__).__dict__.update(cls.__members__)
    return cls


# The names below hide builtins from the rest of the module, so they are last.

def _bin(num, max_bits=None):
    """
    Like built-in bin(), except negative values are represented in
    twos-complement, and the leading bit always indicates sign
    (0=positive, 1=negative).

    >>> bin(10)
    '0b0 1010'
    >>> bin(~10)   # ~10 is -11
    '0b1 0101'
    """
    num = num.__index__()
    return _signed_bits(num, num.bit_length() if max_bits is None else max_bits)


_bin.__name__ = _bin.__qualname__ = "bin"
property = _MemberProperty
bin = _bin
