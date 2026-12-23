"""The enum classes behind every declaration that needs its members built at
run time.

intenum_classes expands a declaration whose member values are literals. For
any other one, computed_enum_classes makes the class derive from ``Enum`` or
``IntEnum`` of this module and has its body tell a ``Members`` record about
each value as it is bound. ``Enum.__init_subclass__`` then replaces the
recorded values by members, so the class is complete before its decorators run.
"""


class auto:
    """A value the enum chooses when the class body binds it to a name."""

    def __init__(self):
        self.chosen = False
        self.value = None


def _is_descriptor(value):
    return (hasattr(value, "__get__") or hasattr(value, "__set__")
            or hasattr(value, "__delete__"))


def _is_reserved(name):
    return (len(name) > 2 and name[0] == "_" and name[-1] == "_"
            and name[1] != "_" and name[-2] != "_")


# Reserved names a class body may assign, which bind no member.
_HOOKS = ("_generate_next_value_", "_missing_", "_numeric_repr_", "_iter_member_",
          "_iter_member_by_value_", "_iter_member_by_def_", "_add_alias_", "_add_value_alias_")


class Members:
    """The names a class body has bound to member values so far."""

    def __init__(self, base):
        self.base = base
        self.generate = base._generate_next_value_
        self.values = {}
        self.last = []
        self.ignored = []
        self.expected = None
        self.chose = False

    def choose(self, name, value):
        if not value.chosen:
            value.value = self.generate(name, 1, len(self.values), self.last[:])
            value.chosen = True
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
        if name in self.ignored or _is_descriptor(value):
            return value
        if function is not None:
            raise TypeError(repr(name) + " already defined as " + repr(function))
        if isinstance(value, auto):
            value = self.choose(name, value)
        elif type(value) is tuple and any([isinstance(item, auto) for item in value]):
            value = tuple([self.choose(name, item) if isinstance(item, auto) else item
                           for item in value])
        else:
            self.last.append(value)
        self.values[name] = value
        return value


_DATA_TYPES = (int, str, float, bytes, tuple, complex)


def _data_type(cls):
    """The builtin type that holds a member's value, or object."""
    for base in cls.__mro__:
        if base in _DATA_TYPES:
            return base
    return object


def _definer(cls, name):
    for base in cls.__mro__:
        if name in base.__dict__:
            return base
    return object


def _new_member(cls):
    """The ``__new__`` the class or a base of it defines, or None."""
    for base in cls.__mro__:
        if base is Enum or base in _DATA_TYPES:
            break
        if "__new__" in base.__dict__:
            return base.__new__
    return None


def _known_member(cls, value):
    try:
        return cls._value2member_map_.get(value)
    except TypeError:
        for member in cls._member_map_.values():
            if member._value_ == value:
                return member
    return None


def _build(cls, record):
    """Replace each recorded value of ``cls`` by a member."""
    for name in record.ignored:
        if name in cls.__dict__:
            type.__delattr__(cls, name)
    data_type = cls._member_type_
    creates = cls._new_member_
    for name, value in record.values.items():
        arguments = value if isinstance(value, tuple) else (value,)
        if data_type is tuple:
            arguments = (arguments,)
        if creates is not None:
            member = creates(cls, *arguments)
        elif data_type is object:
            member = object.__new__(cls)
        else:
            member = data_type.__new__(cls, *arguments)
        if not hasattr(member, "_value_"):
            member._value_ = value if data_type is object else data_type(*arguments)
        value = member._value_
        member._name_ = name
        member.__objclass__ = cls
        member.__init__(*arguments)
        member._sort_order_ = len(cls._member_names_)
        known = _known_member(cls, value)
        if known is None:
            cls._member_names_.append(name)
        else:
            member = known
        type.__setattr__(cls, name, member)
        cls._member_map_[name] = member
        try:
            cls._value2member_map_.setdefault(value, member)
        except TypeError:
            # An unhashable value is found by comparing it with each member's.
            pass
    if record.expected is not None:
        expected = [name for name in record.expected
                    if name not in cls._member_map_ or name in cls._member_names_]
        if expected != cls._member_names_:
            raise TypeError("member order does not match _order_:\n  " + repr(cls._member_names_)
                            + "\n  " + repr(expected))


class EnumType(type):
    def __call__(cls, value, *values):
        if values:
            value = (value,) + values
        if type(value) is cls:
            return value
        member = _known_member(cls, value)
        if member is not None:
            return member
        if not cls._member_map_:
            raise TypeError(repr(cls) + " has no members")
        invalid = ValueError(repr(value) + " is not a valid " + cls.__qualname__)
        try:
            member = cls._missing_(value)
        except ValueError:
            raise
        except Exception as error:
            error.__context__ = invalid
            raise
        if isinstance(member, cls):
            return member
        if member is None:
            raise invalid
        error = TypeError("error in " + cls.__name__ + "._missing_: returned " + repr(member)
                          + " instead of None or a valid member")
        error.__context__ = invalid
        raise error

    def __bool__(cls):
        return True

    def __contains__(cls, value):
        return isinstance(value, cls) or _known_member(cls, value) is not None

    def __getitem__(cls, name):
        return cls._member_map_[name]

    def __iter__(cls):
        return iter([cls._member_map_[name] for name in cls._member_names_])

    def __reversed__(cls):
        return iter([cls._member_map_[name] for name in reversed(cls._member_names_)])

    def __len__(cls):
        return len(cls._member_names_)

    @property
    def __members__(cls):
        return dict(cls._member_map_)

    def __repr__(cls):
        return "<enum " + repr(cls.__name__) + ">"

    def __setattr__(cls, name, value):
        if name in cls.__dict__.get("_member_map_", {}):
            raise AttributeError("cannot reassign member " + repr(name))
        type.__setattr__(cls, name, value)

    def __delattr__(cls, name):
        if name in cls.__dict__.get("_member_map_", {}):
            raise AttributeError(repr(cls.__name__) + " cannot delete member " + repr(name) + ".")
        type.__delattr__(cls, name)


class Enum(metaclass=EnumType):
    _member_names_ = []
    _member_map_ = {}
    _value2member_map_ = {}
    _member_type_ = object
    _new_member_ = None

    def __init_subclass__(cls):
        record = cls.__dict__.get("_pcc_members_")
        if record is None:
            raise NotImplementedError(
                "pcc builds no enum class whose base enum another module defines: " + cls.__name__)
        type.__delattr__(cls, "_pcc_members_")
        if record.base._member_names_:
            raise TypeError("<enum " + repr(cls.__name__) + "> cannot extend " + repr(record.base))
        type.__setattr__(cls, "_member_names_", [])
        type.__setattr__(cls, "_member_map_", {})
        type.__setattr__(cls, "_value2member_map_", {})
        type.__setattr__(cls, "_member_type_", _data_type(cls))
        type.__setattr__(cls, "_new_member_", _new_member(cls))
        for name in ("__repr__", "__str__", "__format__", "__reduce_ex__"):
            # A mixed-in builtin type precedes Enum in the method resolution
            # order, but its members present themselves as an enum's.
            if _definer(cls, name) in _DATA_TYPES:
                type.__setattr__(cls, name, Enum.__dict__[name])
        _build(cls, record)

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
        return "<" + type(self).__name__ + "." + self._name_ + ": " + repr(self._value_) + ">"

    def __str__(self):
        return type(self).__name__ + "." + self._name_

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


class IntEnum(int, Enum, metaclass=EnumType):
    _pcc_members_ = Members(Enum)

    def __repr__(self):
        return Enum.__repr__(self)

    def __str__(self):
        return int.__repr__(self)

    def __format__(self, spec):
        return int.__format__(self, spec)
