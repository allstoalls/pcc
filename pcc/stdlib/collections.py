"""Specialized container datatypes.

Counter, ChainMap, UserDict, UserList and UserString are those of CPython
3.15.3's Lib/collections/__init__.py. OrderedDict, defaultdict and deque, which
CPython writes in C, are classes over the runtime's dict, which keeps insertion
order, and list. The file imports only the abstract classes: every program
that uses a deque links what it imports.
"""
from __future__ import annotations

import _thread
import collections.abc as _collections_abc
import sys as _sys
from _pcc_type_alias import GenericAlias as _GenericAlias
from keyword import iskeyword as _iskeyword

from pcc.extern import c_int64, c_obj, c_void, extern

# CPython has these functions in C.
__pcc_builtin_functions__ = ("_count_elements",)

__all__ = [
    'ChainMap',
    'Counter',
    'OrderedDict',
    'UserDict',
    'UserList',
    'UserString',
    'defaultdict',
    'deque',
    'namedtuple',
]

# 1 when a match pattern takes the instances of a class for sequences, 2 for
# mappings (py_match_runtime.py).
_mark_pattern_kind = extern("py_class_mark_pattern_kind", (c_obj, c_int64), c_void)
# An item of a tuple or of an instance of a subclass, which this asks nothing.
_tuple_field = extern("py_tuple_field", (c_obj, c_int64), c_obj)
_note_tuple_getter = extern("py_class_note_tuple_getter", (c_obj,), c_void)
_namedtuple_values = extern("py_namedtuple_values", (c_obj, c_obj, c_obj, c_obj), c_obj)
_namedtuple_wrap = extern("py_namedtuple_wrap", (c_obj, c_obj), c_obj)
_namedtuple_changes = extern("py_namedtuple_changes", (c_obj, c_obj, c_obj, c_obj, c_obj), c_obj)


def _count_of(item):
    return item[1]


def _recursive_repr(fillvalue="..."):
    """reprlib.recursive_repr()."""
    def decorating_function(user_function):
        running = set()

        def __repr__(self):
            key = id(self), _thread.get_ident()
            if key in running:
                return fillvalue
            running.add(key)
            try:
                return user_function(self)
            finally:
                running.discard(key)
        return __repr__
    return decorating_function


class OrderedDict(dict):
    """pcc's native dict is already insertion-ordered (phase 2
    contract), so ``OrderedDict`` is a subtype with the same storage
    plus the few extra methods real OrderedDict has."""

    @_recursive_repr()
    def __repr__(self) -> str:
        shown = dict.__repr__(self) if len(self) else ""
        return type(self).__name__ + "(" + shown + ")"

    def __eq__(self, other):
        """Whether the items are equal, and in the same order as those of
        another OrderedDict."""
        equal = dict.__eq__(self, other)
        if equal is True and isinstance(other, OrderedDict):
            for mine, theirs in zip(self, other):
                if mine is not theirs and mine != theirs:
                    return False
        return equal

    def __ne__(self, other):
        equal = self.__eq__(other)
        return equal if equal is NotImplemented else not equal

    __hash__ = None

    def copy(self):
        return self.__class__(self)

    def __reduce__(self):
        return type(self), (), self.__getstate__(), None, iter(self.items())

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
        k = next(reversed(self) if last else iter(self))
        v = self[k]
        del self[k]
        return k, v


class defaultdict(dict):
    # A member of the C type in CPython: instances have no __dict__.
    __slots__ = ("default_factory",)

    def __init__(self, default_factory=None, /, *args, **kwargs) -> None:
        if default_factory is not None and not callable(default_factory):
            raise TypeError("first argument must be callable or None")
        super().__init__(*args, **kwargs)
        self.default_factory = default_factory

    @_recursive_repr()
    def __repr__(self) -> str:
        return (
            type(self).__name__ + "(" + repr(self.default_factory) + ", "
            + dict.__repr__(self) + ")"
        )

    def copy(self):
        return type(self)(self.default_factory, self)

    def __copy__(self):
        return type(self)(self.default_factory, self)

    def __reduce__(self):
        args = () if self.default_factory is None else (self.default_factory,)
        return type(self), args, None, None, iter(self.items())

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


def _count_elements(mapping, iterable):
    'Tally elements from the iterable.'
    mapping_get = mapping.get
    for elem in iterable:
        try:
            mapping[elem] = mapping_get(elem, 0) + 1
        except TypeError:
            hash(elem)  # names the element, not a key of the dictionary
            raise

class Counter(dict):
    '''Dict subclass for counting hashable items.  Sometimes called a bag
    or multiset.  Elements are stored as dictionary keys and their counts
    are stored as dictionary values.

    When constructed from a Mapping or Counter, the original object's
    values will be used as the initial counts.

    >>> c = Counter('abcdeabcdabcaba')  # count elements from a string

    >>> c.most_common(3)                # three most common elements
    [('a', 5), ('b', 4), ('c', 3)]
    >>> sorted(c)                       # list all unique elements
    ['a', 'b', 'c', 'd', 'e']
    >>> ''.join(sorted(c.elements()))   # list elements with repetitions
    'aaaaabbbbcccdde'
    >>> sum(c.values())                 # total of all counts
    15

    >>> c['a']                          # count of letter 'a'
    5
    >>> for elem in 'shazam':           # update counts from an iterable
    ...     c[elem] += 1                # by adding 1 to each element's count
    >>> c['a']                          # now there are seven 'a'
    7
    >>> del c['b']                      # remove all 'b'
    >>> c['b']                          # now there are zero 'b'
    0

    >>> d = Counter('simsalabim')       # make another counter
    >>> c.update(d)                     # add in the second counter
    >>> c['a']                          # now there are nine 'a'
    9

    >>> c.clear()                       # empty the counter
    >>> c
    Counter()

    Note:  If a count is set to zero or reduced to zero, it will remain
    in the counter until the entry is deleted or the counter is cleared:

    >>> c = Counter('aaabbc')
    >>> c['b'] -= 2                     # reduce the count of 'b' by two
    >>> c.most_common()                 # 'b' is still in, but its count is zero
    [('a', 3), ('c', 1), ('b', 0)]

    '''
    # References:
    #   http://en.wikipedia.org/wiki/Multiset
    #   http://www.gnu.org/software/smalltalk/manual-base/html_node/Bag.html
    #   http://www.java2s.com/Tutorial/Cpp/0380__set-multiset/Catalog0380__set-multiset.htm
    #   http://code.activestate.com/recipes/259174/
    #   Knuth, TAOCP Vol. II section 4.6.3

    def __init__(self, iterable=None, /, **kwds):
        '''Create a new, empty Counter object.  And if given, count elements
        from an input iterable.  Or, initialize the count from another mapping
        of elements to their counts.

        >>> c = Counter()                           # a new, empty counter
        >>> c = Counter('gallahad')                 # a new counter from an iterable
        >>> c = Counter({'a': 4, 'b': 2})           # a new counter from a mapping
        >>> c = Counter(a=4, b=2)                   # a new counter from keyword args

        '''
        super().__init__()
        self.update(iterable, **kwds)

    def __missing__(self, key):
        'The count of elements not in the Counter is zero.'
        # Needed so that self[missing_item] does not raise KeyError
        return 0

    def total(self):
        'Sum of the counts'
        return sum(self.values())

    def most_common(self, n=None):
        '''List the n most common elements and their counts from the most
        common to the least.  If n is None, then list all element counts.

        >>> Counter('abracadabra').most_common(3)
        [('a', 5), ('b', 2), ('r', 2)]

        '''
        # Emulate Bag.sortedByCount from Smalltalk
        if n is None:
            return sorted(self.items(), key=_count_of, reverse=True)

        return sorted(self.items(), key=_count_of, reverse=True)[:max(n, 0)]

    def elements(self):
        '''Iterator over elements repeating each as many times as its count.

        >>> c = Counter('ABCABC')
        >>> sorted(c.elements())
        ['A', 'A', 'B', 'B', 'C', 'C']

        Knuth's example for prime factors of 1836:  2**2 * 3**3 * 17**1

        >>> import math
        >>> prime_factors = Counter({2: 2, 3: 3, 17: 1})
        >>> math.prod(prime_factors.elements())
        1836

        Note, if an element's count has been set to zero or is a negative
        number, elements() will ignore it.

        '''
        for elem, count in self.items():
            for _ in range(count):
                yield elem

    # Override dict methods where necessary

    @classmethod
    def fromkeys(cls, iterable, v=None):
        # There is no equivalent method for counters because the semantics
        # would be ambiguous in cases such as Counter.fromkeys('aaabbc', v=2).
        # Initializing counters to zero values isn't necessary because zero
        # is already the default value for counter lookups.  Initializing
        # to one is easily accomplished with Counter(set(iterable)).  For
        # more exotic cases, create a dictionary first using a dictionary
        # comprehension or dict.fromkeys().
        raise NotImplementedError(
            'Counter.fromkeys() is undefined.  Use Counter(iterable) instead.')

    def update(self, iterable=None, /, **kwds):
        '''Like dict.update() but add counts instead of replacing them.

        Source can be an iterable, a dictionary, or another Counter instance.

        >>> c = Counter('which')
        >>> c.update('witch')           # add elements from another iterable
        >>> d = Counter('watch')
        >>> c.update(d)                 # add elements from another counter
        >>> c['h']                      # four 'h' in which, witch, and watch
        4

        '''
        # The regular dict.update() operation makes no sense here because the
        # replace behavior results in some of the original untouched counts
        # being mixed-in with all of the other counts for a mismash that
        # doesn't have a straight-forward interpretation in most counting
        # contexts.  Instead, we implement straight-addition.  Both the inputs
        # and outputs are allowed to contain zero and negative counts.

        if iterable is not None:
            if isinstance(iterable, _collections_abc.Mapping):
                if self:
                    self_get = self.get
                    for elem, count in iterable.items():
                        self[elem] = count + self_get(elem, 0)
                else:
                    # fast path when counter is empty
                    super().update(iterable)
            else:
                _count_elements(self, iterable)
        if kwds:
            self.update(kwds)

    def subtract(self, iterable=None, /, **kwds):
        '''Like dict.update() but subtracts counts instead of replacing them.
        Counts can be reduced below zero.  Both the inputs and outputs are
        allowed to contain zero and negative counts.

        Source can be an iterable, a dictionary, or another Counter instance.

        >>> c = Counter('which')
        >>> c.subtract('witch')             # subtract elements from another iterable
        >>> c.subtract(Counter('watch'))    # subtract elements from another counter
        >>> c['h']                          # 2 in which, minus 1 in witch, minus 1 in watch
        0
        >>> c['w']                          # 1 in which, minus 1 in witch, minus 1 in watch
        -1

        '''
        if iterable is not None:
            self_get = self.get
            if isinstance(iterable, _collections_abc.Mapping):
                for elem, count in iterable.items():
                    self[elem] = self_get(elem, 0) - count
            else:
                for elem in iterable:
                    self[elem] = self_get(elem, 0) - 1
        if kwds:
            self.subtract(kwds)

    def copy(self):
        'Return a shallow copy.'
        return self.__class__(self)

    def __reduce__(self):
        return self.__class__, (dict(self),)

    def __delitem__(self, elem):
        'Like dict.__delitem__() but does not raise KeyError for missing values.'
        if elem in self:
            super().__delitem__(elem)

    def __repr__(self):
        if not self:
            return f'{self.__class__.__name__}()'
        try:
            # dict() preserves the ordering returned by most_common()
            d = dict(self.most_common())
        except TypeError:
            # handle case where values are not orderable
            d = dict(self)
        return f'{self.__class__.__name__}({d!r})'

    # Multiset-style mathematical operations discussed in:
    #       Knuth TAOCP Volume II section 4.6.3 exercise 19
    #       and at http://en.wikipedia.org/wiki/Multiset
    #
    # Outputs guaranteed to only include positive counts.
    #
    # To strip negative and zero counts, add-in an empty counter:
    #       c += Counter()
    #
    # Results are ordered according to when an element is first
    # encountered in the left operand and then by the order
    # encountered in the right operand.
    #
    # When the multiplicities are all zero or one, multiset operations
    # are guaranteed to be equivalent to the corresponding operations
    # for regular sets.
    #
    #     Given counter multisets such as:
    #         cp = Counter(a=1, b=0, c=1)
    #         cq = Counter(c=1, d=0, e=1)
    #
    #     The corresponding regular sets would be:
    #         sp = {'a', 'c'}
    #         sq = {'c', 'e'}
    #
    #     All of the following relations would hold:
    #         (cp == cq) == (sp == sq)
    #         (cp != cq) == (sp != sq)
    #         (cp <= cq) == (sp <= sq)
    #         (cp < cq) == (sp < sq)
    #         (cp >= cq) == (sp >= sq)
    #         (cp > cq) == (sp > sq)
    #         set(cp + cq) == sp | sq
    #         set(cp - cq) == sp - sq
    #         set(cp | cq) == sp | sq
    #         set(cp & cq) == sp & sq
    #         set(cp ^ cq) == sp ^ sq

    def __eq__(self, other):
        'True if all counts agree. Missing counts are treated as zero.'
        if not isinstance(other, Counter):
            return NotImplemented
        return all(self[e] == other[e] for c in (self, other) for e in c)

    def __ne__(self, other):
        'True if any counts disagree. Missing counts are treated as zero.'
        if not isinstance(other, Counter):
            return NotImplemented
        return not self == other

    def __le__(self, other):
        'True if all counts in self are a subset of those in other.'
        if not isinstance(other, Counter):
            return NotImplemented
        return all(self[e] <= other[e] for c in (self, other) for e in c)

    def __lt__(self, other):
        'True if all counts in self are a proper subset of those in other.'
        if not isinstance(other, Counter):
            return NotImplemented
        return self <= other and self != other

    def __ge__(self, other):
        'True if all counts in self are a superset of those in other.'
        if not isinstance(other, Counter):
            return NotImplemented
        return all(self[e] >= other[e] for c in (self, other) for e in c)

    def __gt__(self, other):
        'True if all counts in self are a proper superset of those in other.'
        if not isinstance(other, Counter):
            return NotImplemented
        return self >= other and self != other

    def __add__(self, other):
        '''Add counts from two counters.

        >>> Counter('abbb') + Counter('bcc')
        Counter({'b': 4, 'c': 2, 'a': 1})

        '''
        if not isinstance(other, Counter):
            return NotImplemented
        result = Counter()
        for elem, count in self.items():
            newcount = count + other[elem]
            if newcount > 0:
                result[elem] = newcount
        for elem, count in other.items():
            if elem not in self and count > 0:
                result[elem] = count
        return result

    def __sub__(self, other):
        ''' Subtract count, but keep only results with positive counts.

        >>> Counter('abbbc') - Counter('bccd')
        Counter({'b': 2, 'a': 1})

        '''
        if not isinstance(other, Counter):
            return NotImplemented
        result = Counter()
        for elem, count in self.items():
            newcount = count - other[elem]
            if newcount > 0:
                result[elem] = newcount
        for elem, count in other.items():
            if elem not in self and count < 0:
                result[elem] = 0 - count
        return result

    def __or__(self, other):
        '''Union is the maximum of value in either of the input counters.

        >>> Counter('abbb') | Counter('bcc')
        Counter({'b': 3, 'c': 2, 'a': 1})

        '''
        if not isinstance(other, Counter):
            return NotImplemented
        result = Counter()
        for elem, count in self.items():
            other_count = other[elem]
            newcount = other_count if count < other_count else count
            if newcount > 0:
                result[elem] = newcount
        for elem, count in other.items():
            if elem not in self and count > 0:
                result[elem] = count
        return result

    def __and__(self, other):
        ''' Intersection is the minimum of corresponding counts.

        >>> Counter('abbb') & Counter('bcc')
        Counter({'b': 1})

        '''
        if not isinstance(other, Counter):
            return NotImplemented
        result = Counter()
        for elem, count in self.items():
            other_count = other[elem]
            newcount = count if count < other_count else other_count
            if newcount > 0:
                result[elem] = newcount
        return result

    def __xor__(self, other):
        '''Symmetric difference. Absolute value of count differences.

        The symmetric difference p ^ q is equivalent to:

            (p - q) | (q - p).

        For each element, symmetric difference gives the same result as:

            max(p[elem], q[elem]) - min(p[elem], q[elem])

        >>> Counter(a=5, b=3, c=2, d=2) ^ Counter(a=1, b=3, c=5, e=1)
        Counter({'a': 4, 'c': 3, 'd': 2, 'e': 1})

        '''
        if not isinstance(other, Counter):
            return NotImplemented
        result = Counter()
        for elem, count in self.items():
            newcount = abs(count - other[elem])
            if newcount:
                result[elem] = newcount
        for elem, count in other.items():
            if elem not in self and count:
                result[elem] = abs(count)
        return result

    def __pos__(self):
        'Adds an empty counter, effectively stripping negative and zero counts'
        result = Counter()
        for elem, count in self.items():
            if count > 0:
                result[elem] = count
        return result

    def __neg__(self):
        '''Subtracts from an empty counter.  Strips positive and zero counts,
        and flips the sign on negative counts.

        '''
        result = Counter()
        for elem, count in self.items():
            if count < 0:
                result[elem] = 0 - count
        return result

    def _keep_positive(self):
        '''Internal method to strip elements with a negative or zero count'''
        nonpositive = [elem for elem, count in self.items() if not count > 0]
        for elem in nonpositive:
            del self[elem]
        return self

    def __iadd__(self, other):
        '''Inplace add from another counter, keeping only positive counts.

        >>> c = Counter('abbb')
        >>> c += Counter('bcc')
        >>> c
        Counter({'b': 4, 'c': 2, 'a': 1})

        '''
        for elem, count in other.items():
            self[elem] += count
        return self._keep_positive()

    def __isub__(self, other):
        '''Inplace subtract counter, but keep only results with positive counts.

        >>> c = Counter('abbbc')
        >>> c -= Counter('bccd')
        >>> c
        Counter({'b': 2, 'a': 1})

        '''
        for elem, count in other.items():
            self[elem] -= count
        return self._keep_positive()

    def __ior__(self, other):
        '''Inplace union is the maximum of value from either counter.

        >>> c = Counter('abbb')
        >>> c |= Counter('bcc')
        >>> c
        Counter({'b': 3, 'c': 2, 'a': 1})

        '''
        for elem, other_count in other.items():
            count = self[elem]
            if other_count > count:
                self[elem] = other_count
        return self._keep_positive()

    def __iand__(self, other):
        '''Inplace intersection is the minimum of corresponding counts.

        >>> c = Counter('abbb')
        >>> c &= Counter('bcc')
        >>> c
        Counter({'b': 1})

        '''
        for elem, count in self.items():
            other_count = other[elem]
            if other_count < count:
                self[elem] = other_count
        return self._keep_positive()

    def __ixor__(self, other):
        '''Inplace symmetric difference. Absolute value of count differences.

        >>> c = Counter(a=5, b=3, c=2, d=2)
        >>> c ^= Counter(a=1, b=3, c=5, e=1)
        >>> c
        Counter({'a': 4, 'c': 3, 'd': 2, 'e': 1})

        '''
        for elem, count in self.items():
            self[elem] = abs(count - other[elem])
        for elem, count in other.items():
            if elem not in self:
                self[elem] = abs(count)
        return self._keep_positive()


# The items of a deque (py_deque.py). Each of these is one step for other
# threads. A limit of -1 is none; ``front`` is 1 for the end that comes first.
_deque_new = extern("py_deque_new", (), c_obj)
_deque_push = extern("py_deque_push", (c_obj, c_obj, c_int64, c_int64), c_void)
_deque_pop = extern("py_deque_pop", (c_obj, c_int64), c_obj)
_deque_len = extern("py_deque_len", (c_obj,), c_int64)
_deque_changes = extern("py_deque_changes", (c_obj,), c_int64)
_deque_search_plain = extern(
    "py_deque_search_plain", (c_obj, c_obj, c_int64, c_int64, c_int64, c_int64), c_int64,
)
_deque_item = extern("py_deque_item", (c_obj, c_obj, c_int64), c_obj)
_deque_set = extern("py_deque_set", (c_obj, c_obj, c_obj), c_void)
_deque_delete = extern("py_deque_delete", (c_obj, c_obj), c_void)
_deque_delete_checked = extern("py_deque_delete_checked", (c_obj, c_obj, c_int64), c_void)
_deque_bound_index = extern("py_obj_index", (c_obj,), c_obj)
_deque_insert = extern("py_deque_insert", (c_obj, c_int64, c_obj, c_int64), c_void)
_deque_rotate = extern("py_deque_rotate", (c_obj, c_int64), c_void)
_deque_reverse = extern("py_deque_reverse", (c_obj,), c_void)
_deque_items = extern("py_deque_items", (c_obj,), c_obj)
_deque_extend = extern("py_deque_extend", (c_obj, c_obj, c_int64), c_void)
_deque_replace = extern("py_deque_replace", (c_obj, c_obj, c_int64), c_int64)


def _deque_index(index):
    if not hasattr(type(index), "__index__"):
        raise TypeError(f"sequence index must be integer, not '{type(index).__name__}'")
    return index.__index__()


def _whole_number(value):
    if not hasattr(type(value), "__index__"):
        raise TypeError(f"'{type(value).__name__}' object cannot be interpreted as an integer")
    return value.__index__()


def _deque_walk(core, places, changes):
    for index in places:
        yield _deque_item(core, index, changes)
    if changes != _deque_changes(core):
        raise RuntimeError("deque mutated during iteration")


def _deque_bound(value):
    if type(value) is int:
        return value
    if not hasattr(type(value), "__index__"):
        raise TypeError("slice indices must be integers or have an __index__ method")
    return _deque_bound_index(value)


def _deque_search(core, value, start, stop, count_all, remove):
    changes = _deque_changes(core)
    size = _deque_len(core)
    if start < 0:
        start = max(start + size, 0)
    if stop < 0:
        stop += size
    stop = min(stop, size)
    if start >= stop:
        return 0 if count_all else -1
    result = _deque_search_plain(core, value, start, stop, changes, count_all)
    if result == -2:
        # Equality can replace a later item without moving the ends. Hold
        # only the current item, with the list lock released, for that call.
        result = 0 if count_all else -1
        for place in range(start, stop):
            item = _deque_item(core, place, changes)
            same = item is value or bool(item == value)
            del item
            if same and not count_all:
                result = place
                break
            if same:
                result += 1
            if changes != _deque_changes(core):
                if remove:
                    raise IndexError("deque mutated during iteration")
                raise RuntimeError("deque mutated during iteration")
    if remove and result >= 0:
        # Check and delete together. The last comparison may itself have
        # changed the length, even when it reported a match.
        _deque_delete_checked(core, result, changes)
    return result


class deque:
    """A list that grows and shrinks at both ends in constant time on average.

    ``_core`` is the runtime's list of the items, ``_limit`` is ``maxlen`` or
    -1. CPython's deque is safe to share between threads without a lock of
    the program's: each method is one step. Here each is one call of the
    runtime, which drops a value that leaves the deque after that step,
    because that can run its ``__del__``.
    """

    __hash__ = None
    __class_getitem__ = classmethod(_GenericAlias)

    def __init__(self, iterable=(), maxlen=None) -> None:
        if maxlen is None:
            maxlen = -1
        elif not isinstance(maxlen, int):
            raise TypeError("an integer is required")
        elif maxlen < 0:
            raise ValueError("maxlen must be non-negative")
        self._core = _deque_new()
        self._limit = maxlen
        self._add_all(iterable, 0)

    @property
    def maxlen(self):
        return None if self._limit < 0 else self._limit

    def append(self, value) -> None:
        _deque_push(self._core, value, 0, self._limit)

    def appendleft(self, value) -> None:
        _deque_push(self._core, value, 1, self._limit)

    def extend(self, iterable) -> None:
        self._add_all(iterable, 0)

    def extendleft(self, iterable) -> None:
        self._add_all(iterable, 1)

    def _add_all(self, iterable, front) -> None:
        kind = type(iterable)
        if kind is deque:
            iterable = _deque_items(iterable._core)
        elif iterable is self:
            iterable = list(iterable)
        elif self._limit < 0 and (kind is list or kind is tuple or kind is range):
            iterable = list(iterable)
            kind = deque
        if kind is deque and self._limit < 0:
            # A list that nothing else has: the runtime takes its items.
            _deque_extend(self._core, iterable, front)
            return
        core, limit = self._core, self._limit
        for value in iterable:
            _deque_push(core, value, front, limit)

    def pop(self):
        return _deque_pop(self._core, 0)

    def popleft(self):
        return _deque_pop(self._core, 1)

    def clear(self) -> None:
        _deque_replace(self._core, [], -1)

    def __getitem__(self, index):
        return _deque_item(self._core, index if type(index) is int else _deque_index(index), -1)

    def __setitem__(self, index, value) -> None:
        _deque_set(self._core, index if type(index) is int else _deque_index(index), value)

    def __delitem__(self, index) -> None:
        _deque_delete(self._core, index if type(index) is int else _deque_index(index))

    def __iter__(self):
        core = self._core
        return _deque_walk(core, range(_deque_len(core)), _deque_changes(core))

    def __reversed__(self):
        core = self._core
        return _deque_walk(core, range(_deque_len(core) - 1, -1, -1), _deque_changes(core))

    def __len__(self) -> int:
        return _deque_len(self._core)

    def __contains__(self, value) -> bool:
        return _deque_search(self._core, value, 0, _sys.maxsize, False, False) >= 0

    def count(self, value) -> int:
        return _deque_search(self._core, value, 0, _sys.maxsize, True, False)

    def index(self, value, start=0, stop=_sys.maxsize) -> int:
        start = _deque_bound(start)
        stop = _deque_bound(stop)
        place = _deque_search(self._core, value, start, stop, False, False)
        if place >= 0:
            return place
        raise ValueError("deque.index(x): x not in deque")

    def insert(self, index, value) -> None:
        _deque_insert(self._core, _whole_number(index), value, self._limit)

    def remove(self, value) -> None:
        if _deque_search(self._core, value, 0, _sys.maxsize, False, True) < 0:
            raise ValueError("deque.remove(x): x not in deque")

    def reverse(self) -> None:
        _deque_reverse(self._core)

    def rotate(self, n=1) -> None:
        _deque_rotate(self._core, _whole_number(n))

    def copy(self):
        return self.__class__(self, self.maxlen)

    def __copy__(self):
        return self.copy()

    def __reduce__(self):
        # As CPython's: the items follow as an iterator, and only a subclass
        # instance's own attributes are state.
        state = None
        if type(self) is not deque:
            own = {name: value for name, value in self.__dict__.items()
                   if name not in ("_core", "_limit")}
            if own:
                state = own
        if self._limit < 0:
            return type(self), (), state, iter(self)
        return type(self), ((), self._limit), state, iter(self)

    def __add__(self, other):
        if not isinstance(other, deque):
            if hasattr(type(other), "__radd__"):
                return NotImplemented
            raise TypeError(f'can only concatenate deque (not "{type(other).__name__}") to deque')
        result = self.copy()
        result.extend(other)
        return result

    def __iadd__(self, other):
        self.extend(other)
        return self

    def __mul__(self, times):
        if not isinstance(times, int):
            return NotImplemented
        return self.__class__(_deque_items(self._core) * times, self.maxlen)

    __rmul__ = __mul__

    def __imul__(self, times):
        if not isinstance(times, int):
            return NotImplemented
        core, limit = self._core, self._limit
        replaced = 0
        while not replaced:
            # Another thread's change in between starts this again.
            changes = _deque_changes(core)
            items = _deque_items(core) * times
            if 0 <= limit < len(items):
                items = items[len(items) - limit:]
            replaced = _deque_replace(core, items, changes)
        return self

    def __eq__(self, other):
        return _deque_items(self._core) == _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    def __ne__(self, other):
        return _deque_items(self._core) != _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    def __lt__(self, other):
        return _deque_items(self._core) < _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    def __le__(self, other):
        return _deque_items(self._core) <= _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    def __gt__(self, other):
        return _deque_items(self._core) > _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    def __ge__(self, other):
        return _deque_items(self._core) >= _deque_items(other._core) if isinstance(other, deque) else NotImplemented

    @_recursive_repr("[...]")
    def __repr__(self) -> str:
        shown = ", ".join([repr(item) for item in self])
        limit = "" if self._limit < 0 else f", maxlen={self._limit}"
        return f"{type(self).__name__}([{shown}]{limit})"


if _sys.implementation.name == "pcc":
    _mark_pattern_kind(deque, 1)


class ChainMap(_collections_abc.MutableMapping):
    ''' A ChainMap groups multiple dicts (or other mappings) together
    to create a single, updateable view.

    The underlying mappings are stored in a list.  That list is public and can
    be accessed or updated using the *maps* attribute.  There is no other
    state.

    Lookups search the underlying mappings successively until a key is found.
    In contrast, writes, updates, and deletions only operate on the first
    mapping.

    '''

    def __init__(self, *maps):
        '''Initialize a ChainMap by setting *maps* to the given mappings.
        If no mappings are provided, a single empty dictionary is used.

        '''
        self.maps = list(maps) or [{}]          # always at least one map

    def __missing__(self, key):
        raise KeyError(key)

    def __getitem__(self, key):
        for mapping in self.maps:
            try:
                return mapping[key]             # can't use 'key in mapping' with defaultdict
            except KeyError:
                pass
        return self.__missing__(key)            # support subclasses that define __missing__

    def get(self, key, default=None):
        return self[key] if key in self else default    # needs to make use of __contains__

    def __len__(self):
        return len(set().union(*self.maps))     # reuses stored hash values if possible

    def __iter__(self):
        d = {}
        for mapping in map(dict.fromkeys, reversed(self.maps)):
            d |= mapping                        # reuses stored hash values if possible
        return iter(d)

    def __contains__(self, key):
        for mapping in self.maps:
            if key in mapping:
                return True
        return False

    def __bool__(self):
        return any(self.maps)

    @_recursive_repr()
    def __repr__(self):
        return f'{self.__class__.__name__}({", ".join(map(repr, self.maps))})'

    @classmethod
    def fromkeys(cls, iterable, value=None, /):
        'Create a new ChainMap with keys from iterable and values set to value.'
        return cls(dict.fromkeys(iterable, value))

    def copy(self):
        'New ChainMap or subclass with a new copy of maps[0] and refs to maps[1:]'
        return self.__class__(self.maps[0].copy(), *self.maps[1:])

    __copy__ = copy

    def new_child(self, m=None, **kwargs):      # like Django's Context.push()
        '''New ChainMap with a new map followed by all previous maps.
        If no map is provided, an empty dict is used.
        Keyword arguments update the map or new empty dict.
        '''
        if m is None:
            m = kwargs
        elif kwargs:
            m.update(kwargs)
        return self.__class__(m, *self.maps)

    @property
    def parents(self):                          # like Django's Context.pop()
        'New ChainMap from maps[1:].'
        return self.__class__(*self.maps[1:])

    def __setitem__(self, key, value):
        self.maps[0][key] = value

    def __delitem__(self, key):
        try:
            del self.maps[0][key]
        except KeyError:
            raise KeyError(f'Key not found in the first mapping: {key!r}')

    def popitem(self):
        'Remove and return an item pair from maps[0]. Raise KeyError is maps[0] is empty.'
        try:
            return self.maps[0].popitem()
        except KeyError:
            raise KeyError('No keys found in the first mapping.')

    def pop(self, key, *args):
        'Remove *key* from maps[0] and return its value. Raise KeyError if *key* not in maps[0].'
        try:
            return self.maps[0].pop(key, *args)
        except KeyError:
            raise KeyError(f'Key not found in the first mapping: {key!r}')

    def clear(self):
        'Clear maps[0], leaving maps[1:] intact.'
        self.maps[0].clear()

    def __ior__(self, other):
        self.maps[0].update(other)
        return self

    def __or__(self, other):
        if not isinstance(other, _collections_abc.Mapping):
            return NotImplemented
        m = self.copy()
        m.maps[0].update(other)
        return m

    def __ror__(self, other):
        if not isinstance(other, _collections_abc.Mapping):
            return NotImplemented
        m = dict(other)
        for child in reversed(self.maps):
            m.update(child)
        return self.__class__(m)


if _sys.implementation.name == "pcc":
    _mark_pattern_kind(ChainMap, 2)


class _tuplegetter:
    """The descriptor of a field of a namedtuple(), ``_collections._tuplegetter``.

    It reads the item of the tuple itself: a subclass may have a
    ``__getitem__`` of its own, and one that reads the fields.
    """

    __slots__ = ('_index', '__doc__')

    def __init__(self, index, doc, /):
        self._index = index
        self.__doc__ = doc

    def __get__(self, instance, owner=None, /):
        if instance is None:
            return self
        if not isinstance(instance, tuple):
            raise TypeError(f"descriptor for index '{self._index}' for tuple subclasses"
                            f" doesn't apply to '{type(instance).__name__}' object")
        return _tuple_field(instance, self._index)

    def __set__(self, instance, value, /):
        raise AttributeError("can't set attribute")

    def __delete__(self, instance, /):
        raise AttributeError("can't delete attribute")

    def __reduce__(self):
        return _tuplegetter, (self._index, self.__doc__)


if _sys.implementation.name == "pcc":
    _note_tuple_getter(_tuplegetter)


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
    instead of in a lambda made with ``eval``.
    """
    if module is None:
        module = _sys._getframe(1).f_globals.get('__name__', '__main__')
    typename = str(typename)
    return type(typename, (tuple,), _namedtuple_namespace(typename, field_names, rename, defaults, module))


def _namedtuple_namespace(typename, field_names, rename, defaults, module):
    """What the class of namedtuple() holds."""
    # Validate the field names.  At the user's option, either generate an error
    # message or automatically replace the field name with a valid name.
    if isinstance(field_names, str):
        field_names = field_names.replace(',', ' ').split()
    field_names = list(map(str, field_names))

    if rename:
        seen = set()
        for index, name in enumerate(field_names):
            if (not name.isidentifier()
                or _iskeyword(name)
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
        if _iskeyword(name):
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
    else:
        defaults = ()

    field_names = tuple(field_names)
    num_fields = len(field_names)
    arg_list = ', '.join(field_names)
    if num_fields == 1:
        arg_list += ','
    repr_fmt = '(' + ', '.join(f'{name}=%r' for name in field_names) + ')'

    def __new__(_cls, *args, **kwargs):
        values = _namedtuple_values(field_names, defaults, args, kwargs)
        if values is None:
            values = _namedtuple_arguments(typename, field_names, field_defaults, args, kwargs)
        result = _namedtuple_wrap(_cls, values)
        if result is not None:
            return result
        return tuple.__new__(_cls, values)

    @classmethod
    def _make(cls, iterable):
        result = _namedtuple_wrap(cls, iterable)
        if result is None:
            result = tuple.__new__(cls, iterable)
        if len(result) != num_fields:
            raise TypeError(f'Expected {num_fields} arguments, got {len(result)}')
        return result

    def _replace(self, /, **kwds):
        # Select the live descriptor once, before creating the iterator.
        # An override must still receive a lazy map, including on errors.
        make = self._make
        values = _namedtuple_changes(self, make, _make, field_names, kwds)
        if values is not None:
            return make(values)
        result = make(map(kwds.pop, field_names, self))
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
        # This mapping describes the defaults. Editing it does not rebind
        # the constructor's arguments, including on the diagnostic path.
        '_field_defaults': field_defaults.copy(),
        '__new__': __new__,
        '_make': _make,
        '__replace__': _replace,
        '_replace': _replace,
        '__repr__': __repr__,
        '_asdict': _asdict,
        '__getnewargs__': __getnewargs__,
        '__match_args__': field_names,
        '__module__': module,
    }
    for index, name in enumerate(field_names):
        class_namespace[name] = _tuplegetter(index, f'Alias for field number {index}')
    return class_namespace


# Attributes a typing.NamedTuple class body must not bind, and those that the
# namespace holds for the class statement alone.
_NAMEDTUPLE_PROHIBITED = ('__init__', '__new__', '__slots__', '__getnewargs__',
                          '_fields', '_field_defaults', '_make', '_replace', '_asdict', '_source')
_NAMEDTUPLE_SPECIAL = ('__name__', '__module__', '__annotations__', '__annotate__',
                       '__annotate_func__', '__annotations_cache__')


def _namedtuple_declared(typename, field_names, *, module):
    """The class of a ``class typename(typing.NamedTuple)`` statement that only
    declares fields, in a module that reads no annotations: a read from
    elsewhere says that they were not compiled."""
    made = namedtuple(typename, field_names, module=module)
    setattr(made, '__annotate_func__', NotImplemented)
    return made


def _namedtuple_class(typename, bases, ns, *, fields):
    """The class of a ``class typename(typing.NamedTuple)`` statement that ran
    its body in ``ns``, which annotates ``fields``: typing.NamedTupleMeta.
    ``bases`` holds tuple and Generic for a generic class."""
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
    class_namespace = _namedtuple_namespace(typename, fields, False, [ns[n] for n in default_names],
                                            ns['__module__'])
    if '__orig_bases__' in ns:
        class_namespace['__orig_bases__'] = ns['__orig_bases__']
    nm_tpl = type(typename, bases or (tuple,), class_namespace)
    annotate = ns.get('__annotate_func__')
    if annotate is not None:
        setattr(nm_tpl, '__annotate_func__', annotate)
    elif '__annotations__' in ns:
        nm_tpl.__annotations__ = ns['__annotations__']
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


class UserDict(_collections_abc.MutableMapping):

    # Start by filling-out the abstract methods
    def __init__(self, dict=None, /, **kwargs):
        self.data = {}
        if dict is not None:
            self.update(dict)
        if kwargs:
            self.update(kwargs)

    def __len__(self):
        return len(self.data)

    def __getitem__(self, key):
        if key in self.data:
            return self.data[key]
        if hasattr(self.__class__, "__missing__"):
            return self.__class__.__missing__(self, key)
        raise KeyError(key)

    def __setitem__(self, key, item):
        self.data[key] = item

    def __delitem__(self, key):
        del self.data[key]

    def __iter__(self):
        return iter(self.data)

    # Modify __contains__ and get() to work like dict
    # does when __missing__ is present.
    def __contains__(self, key):
        return key in self.data

    def get(self, key, default=None):
        if key in self:
            return self[key]
        return default


    # Now, add the methods in dicts but not in MutableMapping
    def __repr__(self):
        return repr(self.data)

    def __or__(self, other):
        if isinstance(other, UserDict):
            return self.__class__(self.data | other.data)
        if isinstance(other, (dict, frozendict)):
            return self.__class__(self.data | other)
        return NotImplemented

    def __ror__(self, other):
        if isinstance(other, UserDict):
            return self.__class__(other.data | self.data)
        if isinstance(other, (dict, frozendict)):
            return self.__class__(other | self.data)
        return NotImplemented

    def __ior__(self, other):
        if isinstance(other, UserDict):
            self.data |= other.data
        else:
            self.data |= other
        return self

    def __copy__(self):
        inst = self.__class__.__new__(self.__class__)
        inst.__dict__.update(self.__dict__)
        # Create a copy and avoid triggering descriptors
        inst.__dict__["data"] = self.__dict__["data"].copy()
        return inst

    def copy(self):
        if self.__class__ is UserDict:
            return UserDict(self.data.copy())
        from copy import copy as _copy

        data = self.data
        try:
            self.data = {}
            c = _copy(self)
        finally:
            self.data = data
        c.update(self)
        return c


    # This method has a default implementation in MutableMapping, but dict's
    # equivalent is last-in, first-out instead of first-in, first-out.
    def popitem(self):
        """Remove and return a (key, value) pair as a 2-tuple.

        Removes pairs in the same order as the wrapped mapping's popitem()
        method. For dict objects (the default), that order is last-in,
        first-out (LIFO).
        Raises KeyError if the UserDict is empty.
        """
        return self.data.popitem()


    @classmethod
    def fromkeys(cls, iterable, value=None):
        d = cls()
        for key in iterable:
            d[key] = value
        return d


################################################################################
### UserList
################################################################################

class UserList(_collections_abc.MutableSequence):
    """A more or less complete user-defined wrapper around list objects."""

    def __init__(self, initlist=None):
        self.data = []
        if initlist is not None:
            # XXX should this accept an arbitrary sequence?
            if type(initlist) == type(self.data):
                self.data[:] = initlist
            elif isinstance(initlist, UserList):
                self.data[:] = initlist.data[:]
            else:
                self.data = list(initlist)

    def __repr__(self):
        return repr(self.data)

    def __lt__(self, other):
        return self.data < self.__cast(other)

    def __le__(self, other):
        return self.data <= self.__cast(other)

    def __eq__(self, other):
        return self.data == self.__cast(other)

    def __gt__(self, other):
        return self.data > self.__cast(other)

    def __ge__(self, other):
        return self.data >= self.__cast(other)

    def __cast(self, other):
        return other.data if isinstance(other, UserList) else other

    def __contains__(self, item):
        return item in self.data

    def __len__(self):
        return len(self.data)

    def __getitem__(self, i):
        if isinstance(i, slice):
            return self.__class__(self.data[i])
        else:
            return self.data[i]

    def __setitem__(self, i, item):
        self.data[i] = item

    def __delitem__(self, i):
        del self.data[i]

    def __add__(self, other):
        if isinstance(other, UserList):
            return self.__class__(self.data + other.data)
        elif isinstance(other, type(self.data)):
            return self.__class__(self.data + other)
        return self.__class__(self.data + list(other))

    def __radd__(self, other):
        if isinstance(other, UserList):
            return self.__class__(other.data + self.data)
        elif isinstance(other, type(self.data)):
            return self.__class__(other + self.data)
        return self.__class__(list(other) + self.data)

    def __iadd__(self, other):
        if isinstance(other, UserList):
            self.data += other.data
        elif isinstance(other, type(self.data)):
            self.data += other
        else:
            self.data += list(other)
        return self

    def __mul__(self, n):
        return self.__class__(self.data * n)

    __rmul__ = __mul__

    def __imul__(self, n):
        self.data *= n
        return self

    def __copy__(self):
        inst = self.__class__.__new__(self.__class__)
        inst.__dict__.update(self.__dict__)
        # Create a copy and avoid triggering descriptors
        inst.__dict__["data"] = self.__dict__["data"][:]
        return inst

    def append(self, item):
        self.data.append(item)

    def insert(self, i, item):
        self.data.insert(i, item)

    def pop(self, i=-1):
        return self.data.pop(i)

    def remove(self, item):
        self.data.remove(item)

    def clear(self):
        self.data.clear()

    def copy(self):
        return self.__class__(self)

    def count(self, item):
        return self.data.count(item)

    def index(self, item, *args):
        return self.data.index(item, *args)

    def reverse(self):
        self.data.reverse()

    def sort(self, /, *args, **kwds):
        self.data.sort(*args, **kwds)

    def extend(self, other):
        if isinstance(other, UserList):
            self.data.extend(other.data)
        else:
            self.data.extend(other)


################################################################################
### UserString
################################################################################

class UserString(_collections_abc.Sequence):

    def __init__(self, seq):
        if isinstance(seq, str):
            self.data = seq
        elif isinstance(seq, UserString):
            self.data = seq.data[:]
        else:
            self.data = str(seq)

    def __str__(self):
        return str(self.data)

    def __repr__(self):
        return repr(self.data)

    def __int__(self):
        return int(self.data)

    def __float__(self):
        return float(self.data)

    def __complex__(self):
        return complex(self.data)

    def __hash__(self):
        return hash(self.data)

    def __getnewargs__(self):
        return (self.data[:],)

    def __eq__(self, string):
        if isinstance(string, UserString):
            return self.data == string.data
        return self.data == string

    def __lt__(self, string):
        if isinstance(string, UserString):
            return self.data < string.data
        return self.data < string

    def __le__(self, string):
        if isinstance(string, UserString):
            return self.data <= string.data
        return self.data <= string

    def __gt__(self, string):
        if isinstance(string, UserString):
            return self.data > string.data
        return self.data > string

    def __ge__(self, string):
        if isinstance(string, UserString):
            return self.data >= string.data
        return self.data >= string

    def __contains__(self, char):
        if isinstance(char, UserString):
            char = char.data
        return char in self.data

    def __len__(self):
        return len(self.data)

    def __getitem__(self, index):
        return self.__class__(self.data[index])

    def __add__(self, other):
        if isinstance(other, UserString):
            return self.__class__(self.data + other.data)
        elif isinstance(other, str):
            return self.__class__(self.data + other)
        return self.__class__(self.data + str(other))

    def __radd__(self, other):
        if isinstance(other, str):
            return self.__class__(other + self.data)
        return self.__class__(str(other) + self.data)

    def __mul__(self, n):
        return self.__class__(self.data * n)

    __rmul__ = __mul__

    def __mod__(self, args):
        return self.__class__(self.data % args)

    def __rmod__(self, template):
        return self.__class__(str(template) % self)

    # the following methods are defined in alphabetical order:
    def capitalize(self):
        return self.__class__(self.data.capitalize())

    def casefold(self):
        return self.__class__(self.data.casefold())

    def center(self, width, *args):
        return self.__class__(self.data.center(width, *args))

    def count(self, sub, start=0, end=_sys.maxsize):
        if isinstance(sub, UserString):
            sub = sub.data
        return self.data.count(sub, start, end)

    def removeprefix(self, prefix, /):
        if isinstance(prefix, UserString):
            prefix = prefix.data
        return self.__class__(self.data.removeprefix(prefix))

    def removesuffix(self, suffix, /):
        if isinstance(suffix, UserString):
            suffix = suffix.data
        return self.__class__(self.data.removesuffix(suffix))

    def encode(self, encoding='utf-8', errors='strict'):
        encoding = 'utf-8' if encoding is None else encoding
        errors = 'strict' if errors is None else errors
        return self.data.encode(encoding, errors)

    def endswith(self, suffix, start=0, end=_sys.maxsize):
        return self.data.endswith(suffix, start, end)

    def expandtabs(self, tabsize=8):
        return self.__class__(self.data.expandtabs(tabsize))

    def find(self, sub, start=0, end=_sys.maxsize):
        if isinstance(sub, UserString):
            sub = sub.data
        return self.data.find(sub, start, end)

    def format(self, /, *args, **kwds):
        return self.data.format(*args, **kwds)

    def format_map(self, mapping):
        return self.data.format_map(mapping)

    def index(self, sub, start=0, end=_sys.maxsize):
        if isinstance(sub, UserString):
            sub = sub.data
        return self.data.index(sub, start, end)

    def isalpha(self):
        return self.data.isalpha()

    def isalnum(self):
        return self.data.isalnum()

    def isascii(self):
        return self.data.isascii()

    def isdecimal(self):
        return self.data.isdecimal()

    def isdigit(self):
        return self.data.isdigit()

    def isidentifier(self):
        return self.data.isidentifier()

    def islower(self):
        return self.data.islower()

    def isnumeric(self):
        return self.data.isnumeric()

    def isprintable(self):
        return self.data.isprintable()

    def isspace(self):
        return self.data.isspace()

    def istitle(self):
        return self.data.istitle()

    def isupper(self):
        return self.data.isupper()

    def join(self, seq):
        return self.data.join(seq)

    def ljust(self, width, *args):
        return self.__class__(self.data.ljust(width, *args))

    def lower(self):
        return self.__class__(self.data.lower())

    def lstrip(self, chars=None):
        return self.__class__(self.data.lstrip(chars))

    maketrans = str.maketrans

    def partition(self, sep):
        return self.data.partition(sep)

    def replace(self, old, new, maxsplit=-1):
        if isinstance(old, UserString):
            old = old.data
        if isinstance(new, UserString):
            new = new.data
        return self.__class__(self.data.replace(old, new, maxsplit))

    def rfind(self, sub, start=0, end=_sys.maxsize):
        if isinstance(sub, UserString):
            sub = sub.data
        return self.data.rfind(sub, start, end)

    def rindex(self, sub, start=0, end=_sys.maxsize):
        if isinstance(sub, UserString):
            sub = sub.data
        return self.data.rindex(sub, start, end)

    def rjust(self, width, *args):
        return self.__class__(self.data.rjust(width, *args))

    def rpartition(self, sep):
        return self.data.rpartition(sep)

    def rstrip(self, chars=None):
        return self.__class__(self.data.rstrip(chars))

    def split(self, sep=None, maxsplit=-1):
        return self.data.split(sep, maxsplit)

    def rsplit(self, sep=None, maxsplit=-1):
        return self.data.rsplit(sep, maxsplit)

    def splitlines(self, keepends=False):
        return self.data.splitlines(keepends)

    def startswith(self, prefix, start=0, end=_sys.maxsize):
        return self.data.startswith(prefix, start, end)

    def strip(self, chars=None):
        return self.__class__(self.data.strip(chars))

    def swapcase(self):
        return self.__class__(self.data.swapcase())

    def title(self):
        return self.__class__(self.data.title())

    def translate(self, *args):
        return self.__class__(self.data.translate(*args))

    def upper(self):
        return self.__class__(self.data.upper())

    def zfill(self, width):
        return self.__class__(self.data.zfill(width))
