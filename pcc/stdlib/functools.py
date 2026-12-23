"""Owned functools helpers for the native standard-library provider.

LRU caches preserve finite capacity, keyword order, typed keys and statistics,
which cache_info reports as CPython's CacheInfo named tuple. singledispatch
picks an implementation by the first argument's class: its nearest registered
class in the MRO, then a registered abstract base class it is a subclass of,
then object's.
"""
from __future__ import annotations

from threading import RLock

from pcc.virtual_thread import forward_call, transparent_call

_CACHE_LOCK = RLock()
WRAPPER_ASSIGNMENTS = ("__module__", "__name__", "__qualname__", "__doc__", "__annotate__", "__type_params__")
WRAPPER_UPDATES = ("__dict__",)


def update_wrapper(wrapper, wrapped, assigned=WRAPPER_ASSIGNMENTS, updated=WRAPPER_UPDATES):
    for name in assigned:
        try:
            value = getattr(wrapped, name)
        except AttributeError:
            continue
        setattr(wrapper, name, value)
    for name in updated:
        getattr(wrapper, name).update(getattr(wrapped, name, {}))
    wrapper.__wrapped__ = wrapped
    return wrapper


def wraps(wrapped, assigned=WRAPPER_ASSIGNMENTS, updated=WRAPPER_UPDATES):
    def _decorate(fn):
        return update_wrapper(fn, wrapped, assigned, updated)
    return _decorate


class _ReduceInitial:
    """Marks reduce()'s omitted ``initial``; None is a real initial value."""


_REDUCE_NO_INITIAL = _ReduceInitial()


def reduce(function, iterable, /, initial=_REDUCE_NO_INITIAL):
    """CPython's functools.reduce: an empty iterable without an initial
    value is a TypeError, and ``initial`` may be passed by keyword."""
    it = iter(iterable)
    if initial is _REDUCE_NO_INITIAL:
        try:
            value = next(it)
        except StopIteration:
            raise TypeError("reduce() of empty iterable with no initial value")
    else:
        value = initial
    for element in it:
        value = function(value, element)
    return value


class partial:
    """``functools.partial``: ``func`` with leading ``args`` and ``keywords``."""

    def __init__(self, func, /, *args, **keywords) -> None:
        if not callable(func):
            raise TypeError("the first argument must be callable")
        if isinstance(func, partial):
            args = func.args + args
            keywords = {**func.keywords, **keywords}
            func = func.func
        self.func = func
        self.args = args
        self.keywords = keywords

    # Transparent to a deferred caller: pcc.virtual_thread.call(partial(f, x))
    # parks with f, as CPython's C partial calls f directly.
    @transparent_call
    def __call__(self, *more_args, **more_kwargs):
        kw = dict(self.keywords)
        kw.update(more_kwargs)
        return forward_call(self.func, self.args + more_args, kw)

    def __repr__(self) -> str:
        shown = [repr(self.func)]
        for value in self.args:
            shown.append(repr(value))
        for name, value in self.keywords.items():
            shown.append(name + "=" + repr(value))
        return "functools.partial(" + ", ".join(shown) + ")"


def _cache_key(args, kwargs, typed):
    # Keep keyword insertion order, and distinguish single int/str fast keys
    # from the general tuple keys as CPython does when typed=False.
    ordered = tuple(kwargs.items())
    if typed:
        return (args, ordered, tuple(type(value) for value in args),
                tuple(type(value) for value in kwargs.values()))
    if not kwargs and len(args) == 1 and type(args[0]) in (int, str):
        return args[0]
    return args, ordered


class CacheInfo(tuple):
    """CPython's ``_CacheInfo``: the named tuple (hits, misses, maxsize,
    currsize) that cache_info returns."""

    def __new__(cls, hits, misses, maxsize, currsize, /):
        return super().__new__(cls, (hits, misses, maxsize, currsize))

    @property
    def hits(self):
        return self[0]

    @property
    def misses(self):
        return self[1]

    @property
    def maxsize(self):
        return self[2]

    @property
    def currsize(self):
        return self[3]

    def __repr__(self):
        return (f"CacheInfo(hits={self[0]!r}, misses={self[1]!r}, "
                f"maxsize={self[2]!r}, currsize={self[3]!r})")


_CacheInfo = CacheInfo
del CacheInfo


def lru_cache(maxsize=128, typed=False):
    """Cache results, evicting the least recently used finite-cache entry."""
    if isinstance(maxsize, int):
        if maxsize < 0:
            maxsize = 0
    elif maxsize is not None and not callable(maxsize):
        raise TypeError("Expected first argument to be an integer, a callable, or None")

    def _decorate(fn):
        cache: dict = {}
        stats = {"hits": 0, "misses": 0}

        def wrapper(*args, **kwargs):
            if maxsize == 0:
                with _CACHE_LOCK:
                    stats["misses"] += 1
                return fn(*args, **kwargs)
            key = _cache_key(args, kwargs, typed)
            with _CACHE_LOCK:
                if key in cache:
                    if maxsize is None:
                        value = cache[key]
                    else:
                        value = cache.pop(key)
                        cache[key] = value
                    stats["hits"] += 1
                    return value
                stats["misses"] += 1
            # User code may recurse or run concurrently. It runs outside the
            # cache lock; preserve any entry installed by another invocation.
            value = fn(*args, **kwargs)
            with _CACHE_LOCK:
                if key not in cache:
                    if maxsize is not None and len(cache) >= maxsize:
                        del cache[next(iter(cache))]
                    cache[key] = value
            return value

        def cache_info():
            with _CACHE_LOCK:
                return _CacheInfo(stats["hits"], stats["misses"], maxsize, len(cache))

        def cache_clear():
            with _CACHE_LOCK:
                cache.clear()
                stats["hits"] = 0
                stats["misses"] = 0

        def cache_parameters():
            return {"maxsize": maxsize, "typed": typed}

        wrapper.cache_info = cache_info
        wrapper.cache_clear = cache_clear
        wrapper.cache_parameters = cache_parameters
        return wraps(fn)(wrapper)

    if callable(maxsize):
        fn = maxsize
        maxsize = 128
        return _decorate(fn)
    return _decorate


def cache(fn):
    """Shorthand for ``@lru_cache(maxsize=None)``."""
    return lru_cache(maxsize=None)(fn)


def _is_union_type(cls):
    return type(cls).__name__ in ("UnionType", "Union") and hasattr(cls, "__args__")


def _is_dispatch_type(cls):
    if isinstance(cls, type):
        return True
    if _is_union_type(cls):
        for arg in cls.__args__:
            if not isinstance(arg, type):
                return False
        return True
    return False


def _find_impl(cls, registry):
    # Classes in the MRO first, nearest wins; object is every MRO's last
    # entry, so a registered abstract base class comes before it. CPython
    # also places such a class inside the MRO; this keeps their relative
    # order only where one is a subclass of the other.
    mro = cls.__mro__
    for base in mro:
        if base is not object and base in registry:
            return registry[base]
    match = None
    for typ in registry:
        if typ is object or typ in mro or not issubclass(cls, typ):
            continue
        if match is None or issubclass(typ, match):
            match = typ
        elif not issubclass(match, typ):
            raise RuntimeError(f"Ambiguous dispatch: {match} or {typ}")
    if match is not None:
        return registry[match]
    return registry[object]


def singledispatch(func):
    """Dispatch on the class of the first positional argument."""
    from types import MappingProxyType

    registry = {object: func}

    def dispatch(cls):
        return _find_impl(cls, registry)

    def register(cls, func=None):
        if _is_dispatch_type(cls):
            if func is None:
                return lambda f: register(cls, f)
        else:
            if func is not None:
                raise TypeError(
                    f"Invalid first argument to `register()`. {cls!r} is not a class or union type."
                )
            annotations = getattr(cls, "__annotations__", None) or {}
            if not annotations:
                raise TypeError(
                    f"Invalid first argument to `register()`: {cls!r}. "
                    "Use either `@register(some_class)` or plain `@register` on an annotated function."
                )
            func = cls
            for name, annotation in annotations.items():
                if name == "return":
                    continue
                cls = annotation
                break
            if not _is_dispatch_type(cls):
                if _is_union_type(cls):
                    raise TypeError(f"Invalid annotation for {name!r}. {cls!r} not all arguments are classes.")
                raise TypeError(f"Invalid annotation for {name!r}. {cls!r} is not a class.")
        if _is_union_type(cls):
            for arg in cls.__args__:
                registry[arg] = func
        else:
            registry[cls] = func
        return func

    funcname = getattr(func, "__name__", "singledispatch function")

    def wrapper(*args, **kw):
        if not args:
            raise TypeError(f"{funcname} requires at least 1 positional argument")
        return dispatch(args[0].__class__)(*args, **kw)

    wrapper.register = register
    wrapper.dispatch = dispatch
    wrapper.registry = MappingProxyType(registry)
    update_wrapper(wrapper, func)
    return wrapper


class singledispatchmethod:
    """Dispatch a method on the class of its first argument after self."""

    def __init__(self, func) -> None:
        if not callable(func) and not hasattr(func, "__get__"):
            raise TypeError(f"{func!r} is not callable or a descriptor")
        self.dispatcher = singledispatch(func)
        self.func = func

    def register(self, cls, method=None):
        return self.dispatcher.register(cls, func=method)

    def __get__(self, obj, cls=None):
        dispatch = self.dispatcher.dispatch
        funcname = getattr(self.func, "__name__", "singledispatchmethod method")

        def _method(*args, **kwargs):
            if not args:
                raise TypeError(f"{funcname} requires at least 1 positional argument")
            impl = dispatch(args[0].__class__)
            if obj is None:
                return impl(*args, **kwargs)
            return impl(obj, *args, **kwargs)

        _method.register = self.register
        update_wrapper(_method, self.func)
        return _method


class cached_property:
    def __init__(self, fn) -> None:
        self.fn = fn
        self.__name__ = getattr(fn, "__name__", "")
        self.__doc__ = getattr(fn, "__doc__", None)

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        value = self.fn(obj)
        setattr(obj, self.__name__, value)
        return value


def total_ordering(cls):
    if "__le__" not in cls.__dict__:
        def __le__(self, other):
            return self < other or self == other
        cls.__le__ = __le__
    if "__gt__" not in cls.__dict__:
        def __gt__(self, other):
            return not (self < other or self == other)
        cls.__gt__ = __gt__
    if "__ge__" not in cls.__dict__:
        def __ge__(self, other):
            return not (self < other)
        cls.__ge__ = __ge__
    return cls


def cmp_to_key(mycmp):
    class K:
        def __init__(self, obj) -> None:
            self.obj = obj

        def __lt__(self, other):
            return mycmp(self.obj, other.obj) < 0

        def __gt__(self, other):
            return mycmp(self.obj, other.obj) > 0

        def __eq__(self, other):
            return mycmp(self.obj, other.obj) == 0

        def __le__(self, other):
            return mycmp(self.obj, other.obj) <= 0

        def __ge__(self, other):
            return mycmp(self.obj, other.obj) >= 0

        def __ne__(self, other):
            return mycmp(self.obj, other.obj) != 0
    return K
