"""pcc.stdlib.collections — skeleton for pcc's self-host path.

Only the types pcc imports: ``OrderedDict``, ``defaultdict``,
``Counter``, ``deque``, ``namedtuple`` and scoped ``ChainMap`` mappings. Implementations lean on
dict/list primitives pcc already ships natively.
"""
from __future__ import annotations

from keyword import iskeyword


def _count_of(item):
    return item[1]


class OrderedDict(dict):
    """pcc's native dict is already insertion-ordered (phase 2
    contract), so ``OrderedDict`` is a subtype with the same storage
    plus the few extra methods real OrderedDict has."""

    def __repr__(self) -> str:
        shown = dict.__repr__(self) if len(self) else ""
        return type(self).__name__ + "(" + shown + ")"

    def copy(self):
        return self.__class__(self)

    def __or__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        merged = self.__class__(self)
        merged.update(other)
        return merged

    def __ror__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        merged = self.__class__(other)
        merged.update(self)
        return merged

    def move_to_end(self, key, last: bool = True) -> None:
        v = self[key]
        if last:
            del self[key]
            self[key] = v
        else:
            keys = list(self)
            saved = []
            for k in keys:
                if k != key:
                    saved.append((k, self[k]))
            for k in keys:
                del self[k]
            self[key] = v
            for pair in saved:
                self[pair[0]] = pair[1]

    def popitem(self, last: bool = True):
        if not self:
            raise KeyError("dictionary is empty")
        keys = list(self)
        if last:
            k = keys[len(keys) - 1]
        else:
            k = keys[0]
        v = self[k]
        del self[k]
        return k, v


class defaultdict(dict):
    def __init__(self, default_factory=None, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.default_factory = default_factory

    def __repr__(self) -> str:
        return (
            type(self).__name__ + "(" + repr(self.default_factory) + ", "
            + dict.__repr__(self) + ")"
        )

    def copy(self):
        return type(self)(self.default_factory, self)

    def __or__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        merged = type(self)(self.default_factory, self)
        merged.update(other)
        return merged

    def __ror__(self, other):
        if not isinstance(other, dict):
            return NotImplemented
        merged = type(self)(self.default_factory, other)
        merged.update(self)
        return merged

    def __missing__(self, key):
        if self.default_factory is None:
            raise KeyError(key)
        v = self.default_factory()
        self[key] = v
        return v


class Counter(dict):
    def __init__(self, iterable=None, /, **kwargs) -> None:
        super().__init__()
        self.update(iterable, **kwargs)

    def __repr__(self) -> str:
        if not len(self):
            return type(self).__name__ + "()"
        try:
            shown = dict(self.most_common())
        except TypeError:
            shown = dict(self)  # counts that do not compare
        return type(self).__name__ + "(" + repr(shown) + ")"

    def copy(self):
        return self.__class__(self)

    def __delitem__(self, key) -> None:
        if key in self:
            super().__delitem__(key)

    def __missing__(self, key):
        return 0

    def __getitem__(self, key):
        return self.get(key, 0)

    def update(self, iterable=None, /, **kwargs) -> None:
        if iterable is not None:
            if isinstance(iterable, dict):
                for key in iterable:
                    self[key] = self.get(key, 0) + iterable[key]
            else:
                for item in iterable:
                    # CPython counts through _count_elements, which hashes
                    # each element first: an unhashable one is "unhashable
                    # type", not the dict-key wording of self.get.
                    hash(item)
                    self[item] = self.get(item, 0) + 1
        for key in kwargs:
            self[key] = self.get(key, 0) + kwargs[key]

    def subtract(self, iterable=None, **kwargs) -> None:
        if iterable is not None:
            if isinstance(iterable, dict):
                for key in iterable:
                    self[key] = self.get(key, 0) - iterable[key]
            else:
                for item in iterable:
                    self[item] = self.get(item, 0) - 1
        for key in kwargs:
            self[key] = self.get(key, 0) - kwargs[key]

    def elements(self):
        for key in self:
            value = self[key]
            i = 0
            while i < value:
                yield key
                i += 1

    def most_common(self, n=None):
        # Equal counts keep the order in which their keys were first met.
        items = sorted(self.items(), key=_count_of, reverse=True)
        return items if n is None else items[:n]


class deque:
    def __init__(self, iterable=None, maxlen=None) -> None:
        self._data = [] if iterable is None else list(iterable)
        self.maxlen = maxlen

    def append(self, v) -> None:
        self._data.append(v)
        if self.maxlen is not None and len(self._data) > self.maxlen:
            self._data.pop(0)

    def appendleft(self, v) -> None:
        self._data.insert(0, v)
        if self.maxlen is not None and len(self._data) > self.maxlen:
            self._data.pop()

    def pop(self):
        return self._data.pop()

    def popleft(self):
        return self._data.pop(0)

    def __iter__(self):
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __contains__(self, value) -> bool:
        return value in self._data

    def rotate(self, n: int = 1) -> None:
        length = len(self._data)
        if length == 0:
            return
        n = n % length
        if n:
            self._data[:] = self._data[-n:] + self._data[:-n]


class ChainMap:
    def __init__(self, *maps) -> None:
        self.maps = list(maps) if maps else [{}]

    def __getitem__(self, key):
        for mapping in self.maps:
            try:
                return mapping[key]
            except KeyError:
                pass
        return self.__missing__(key)

    def __missing__(self, key):
        raise KeyError(key)

    def __setitem__(self, key, value):
        self.maps[0][key] = value

    def __delitem__(self, key):
        del self.maps[0][key]

    def __contains__(self, key):
        for mapping in self.maps:
            if key in mapping:
                return True
        return False

    def __iter__(self):
        keys = {}
        for mapping in reversed(self.maps):
            for key in mapping:
                keys[key] = None
        return iter(keys)

    def __len__(self):
        keys = set()
        for mapping in self.maps:
            for key in mapping:
                keys.add(key)
        return len(keys)

    def __bool__(self):
        for mapping in self.maps:
            if mapping:
                return True
        return False

    def get(self, key, default=None):
        return self[key] if key in self else default

    def new_child(self, m=None, **kwargs):
        child = {} if m is None else m
        if kwargs:
            child.update(kwargs)
        return type(self)(child, *self.maps)

    @property
    def parents(self):
        return type(self)(*self.maps[1:])


def _field_getter(index):
    return property(lambda self: self[index])


def _namedtuple_arguments(typename, fields, defaults, args, kwargs):
    """The field values that a call of the class gives, in order."""
    given = len(args)
    total = len(fields)
    if given > total:
        low = total - len(defaults)
        wanted = str(total + 1) if not defaults else "from " + str(low + 1) + " to " + str(total + 1)
        raise TypeError(
            f"{typename}.__new__() takes {wanted} positional argument{'s' if total or defaults else ''}"
            f" but {given + 1} were given")
    if given == total and not kwargs:
        return args
    values = list(args)
    missing = []
    for name in fields[given:]:
        if name in kwargs:
            values.append(kwargs.pop(name))
        elif name in defaults:
            values.append(defaults[name])
        else:
            missing.append(repr(name))
    for name in kwargs:
        if name in fields:
            raise TypeError(f"{typename}.__new__() got multiple values for argument {name!r}")
        raise TypeError(f"{typename}.__new__() got an unexpected keyword argument {name!r}")
    if missing:
        if len(missing) == 1:
            listed = missing[0]
        elif len(missing) == 2:
            listed = missing[0] + " and " + missing[1]
        else:
            listed = ", ".join(missing[:-1]) + ", and " + missing[-1]
        raise TypeError(
            f"{typename}.__new__() missing {len(missing)} required positional"
            f" argument{'s' if len(missing) > 1 else ''}: {listed}")
    return values


def namedtuple(typename, field_names, *, rename=False, defaults=None, module=None):
    """Returns a new subclass of tuple with named fields.

    CPython 3.15's function, except that ``__new__`` binds its arguments here
    instead of in a lambda made with ``eval``, the field properties have no
    docstrings, and the module recorded on the class is the ``module``
    argument or ``"__main__"``.
    """
    # Validate the field names.  At the user's option, either generate an error
    # message or automatically replace the field name with a valid name.
    if isinstance(field_names, str):
        field_names = field_names.replace(',', ' ').split()
    field_names = list(map(str, field_names))
    typename = str(typename)

    if rename:
        seen = set()
        for index, name in enumerate(field_names):
            if (not name.isidentifier()
                or iskeyword(name)
                or name.startswith('_')
                or name in seen):
                field_names[index] = f'_{index}'
            seen.add(name)

    for name in [typename] + field_names:
        if type(name) is not str:
            raise TypeError('Type names and field names must be strings')
        if not name.isidentifier():
            raise ValueError('Type names and field names must be valid '
                             f'identifiers: {name!r}')
        if iskeyword(name):
            raise ValueError('Type names and field names cannot be a '
                             f'keyword: {name!r}')

    seen = set()
    for name in field_names:
        if name.startswith('_') and not rename:
            raise ValueError('Field names cannot start with an underscore: '
                             f'{name!r}')
        if name in seen:
            raise ValueError(f'Encountered duplicate field name: {name!r}')
        seen.add(name)

    field_defaults = {}
    if defaults is not None:
        defaults = tuple(defaults)
        if len(defaults) > len(field_names):
            raise TypeError('Got more default values than field names')
        field_defaults = dict(reversed(list(zip(reversed(field_names),
                                                reversed(defaults)))))

    field_names = tuple(field_names)
    num_fields = len(field_names)
    arg_list = ', '.join(field_names)
    if num_fields == 1:
        arg_list += ','
    repr_fmt = '(' + ', '.join(f'{name}=%r' for name in field_names) + ')'

    def __new__(_cls, *args, **kwargs):
        return tuple.__new__(_cls, _namedtuple_arguments(typename, field_names, field_defaults, args, kwargs))

    @classmethod
    def _make(cls, iterable):
        result = tuple.__new__(cls, iterable)
        if len(result) != num_fields:
            raise TypeError(f'Expected {num_fields} arguments, got {len(result)}')
        return result

    def _replace(self, /, **kwds):
        result = self._make(map(kwds.pop, field_names, self))
        if kwds:
            raise TypeError(f'Got unexpected field names: {list(kwds)!r}')
        return result

    def __repr__(self):
        'Return a nicely formatted representation string'
        return self.__class__.__name__ + repr_fmt % tuple(self)

    def _asdict(self):
        'Return a new dict which maps field names to their values.'
        return dict(zip(self._fields, self))

    def __getnewargs__(self):
        'Return self as a plain tuple.  Used by copy and pickle.'
        return tuple(self)

    class_namespace = {
        '__doc__': f'{typename}({arg_list})',
        '__slots__': (),
        '_fields': field_names,
        '_field_defaults': field_defaults,
        '__new__': __new__,
        '_make': _make,
        '__replace__': _replace,
        '_replace': _replace,
        '__repr__': __repr__,
        '_asdict': _asdict,
        '__getnewargs__': __getnewargs__,
        '__match_args__': field_names,
        '__module__': '__main__' if module is None else module,
    }
    for index, name in enumerate(field_names):
        class_namespace[name] = _field_getter(index)
    return type(typename, (tuple,), class_namespace)


# Attributes a typing.NamedTuple class body must not bind, and those that the
# namespace holds for the class statement alone.
_NAMEDTUPLE_PROHIBITED = ('__init__', '__new__', '__slots__', '__getnewargs__',
                          '_fields', '_field_defaults', '_make', '_replace', '_asdict', '_source')
_NAMEDTUPLE_SPECIAL = ('__name__', '__module__', '__annotations__', '__annotate__',
                       '__annotate_func__', '__annotations_cache__')


def _namedtuple_class(typename, bases, ns, *, fields):
    """The class of a ``class typename(typing.NamedTuple)`` statement that ran
    its body in ``ns``, which annotates ``fields``: typing.NamedTupleMeta."""
    if '__classcell__' in ns:
        raise TypeError(
            "uses of super() and __class__ are unsupported in methods of NamedTuple subclasses")
    default_names = []
    for field_name in fields:
        if field_name in ns:
            default_names.append(field_name)
        elif default_names:
            raise TypeError(f"Non-default namedtuple field {field_name} "
                            f"cannot follow default field"
                            f"{'s' if len(default_names) > 1 else ''} "
                            f"{', '.join(default_names)}")
    nm_tpl = namedtuple(typename, fields, defaults=[ns[n] for n in default_names],
                        module=ns['__module__'])
    for key, val in ns.items():
        if key in _NAMEDTUPLE_PROHIBITED:
            raise AttributeError("Cannot overwrite NamedTuple attribute " + key)
        if key in _NAMEDTUPLE_SPECIAL:
            continue
        if key not in fields:
            setattr(nm_tpl, key, val)
        set_name = getattr(type(val), '__set_name__', None)
        if set_name is not None:
            try:
                set_name(val, nm_tpl, key)
            except BaseException as error:
                error.add_note(f"Error calling __set_name__ on {type(val).__name__!r} "
                               f"instance {key!r} in {typename!r}")
                raise
    return nm_tpl
