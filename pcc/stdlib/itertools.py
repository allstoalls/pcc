"""Functional tools for creating and using iterators.

Infinite iterators:
count(start=0, step=1) --> start, start+step, start+2*step, ...
cycle(p) --> p0, p1, ... plast, p0, p1, ...
repeat(elem [,n]) --> elem, elem, elem, ... endlessly or up to n times

Iterators terminating on the shortest input sequence:
accumulate(p[, func]) --> p0, p0+p1, p0+p1+p2
batched(p, n) --> [p0, p1, ..., p_n-1], [p_n, p_n+1, ..., p_2n-1], ...
chain(p, q, ...) --> p0, p1, ... plast, q0, q1, ...
chain.from_iterable([p, q, ...]) --> p0, p1, ... plast, q0, q1, ...
compress(data, selectors) --> (d[0] if s[0]), (d[1] if s[1]), ...
dropwhile(predicate, seq) --> seq[n], seq[n+1], starting when predicate fails
groupby(iterable[, keyfunc]) --> sub-iterators grouped by value of keyfunc(v)
filterfalse(predicate, seq) --> elements of seq where predicate(elem) is False
islice(seq, [start,] stop [, step]) --> elements from
       seq[start:stop:step]
pairwise(s) --> (s[0],s[1]), (s[1],s[2]), (s[2], s[3]), ...
starmap(fun, seq) --> fun(*seq[0]), fun(*seq[1]), ...
tee(it, n=2) --> (it1, it2 , ... itn) splits one iterator into n
takewhile(predicate, seq) --> seq[0], seq[1], until predicate fails
zip_longest(p, q, ...) --> (p[0], q[0]), (p[1], q[1]), ...

Combinatoric generators:
product(p, q, ... [repeat=1]) --> cartesian product
permutations(p[, r])
combinations(p, r)
combinations_with_replacement(p, r)
"""

# CPython has these functions in C.
__pcc_builtin_functions__ = True

# The iterator classes of CPython's Modules/itertoolsmodule.c.

_UNSET = object()
_MAXSIZE = 0x7FFFFFFFFFFFFFFF


def _ssize(value):
    """The C API's Py_ssize_t of an argument."""
    number = range(value).stop
    if number > _MAXSIZE or number < -_MAXSIZE - 1:
        raise OverflowError("Python int too large to convert to C ssize_t")
    return number


def _generic_alias(cls, item):
    # types would link five modules more.
    from _pcc_type_alias import GenericAlias

    return GenericAlias(cls, item)


class accumulate:
    """Return series of accumulated sums (or other binary function results)."""
    __slots__ = ("_it", "_func", "_total", "_initial")

    def __new__(cls, iterable, func=None, *, initial=None):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._func = func
        self._total = _UNSET
        self._initial = initial
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._initial is not None:
            total = self._initial
            self._initial = None
        else:
            total = next(self._it)
            if self._total is not _UNSET:
                func = self._func
                total = self._total + total if func is None else func(self._total, total)
        self._total = total
        return total


class batched:
    """Batch data into tuples of length n. The last batch may be shorter than n.

    Loops over the input iterable and accumulates data into tuples
    up to size n.  The input is consumed lazily, just enough to
    fill a batch.  The result is yielded as soon as a batch is full
    or when the input iterable is exhausted.

        >>> for batch in batched('ABCDEFG', 3):
        ...     print(batch)
        ...
        ('A', 'B', 'C')
        ('D', 'E', 'F')
        ('G',)

    If "strict" is True, raises a ValueError if the final batch is shorter
    than n.
    """
    __slots__ = ("_it", "_size", "_strict")

    def __new__(cls, iterable, n, *, strict=False):
        size = _ssize(n)
        strict = True if strict else False
        if size < 1:
            raise ValueError("n must be at least one")
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._size = size
        self._strict = strict
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        it = self._it
        if it is None:
            raise StopIteration
        batch = []
        missing = self._size
        while missing > 0:
            try:
                batch.append(next(it))
            except StopIteration:
                break
            except BaseException:
                self._it = None
                raise
            missing -= 1
        if missing:
            if not batch:
                self._it = None
                raise StopIteration
            if self._strict:
                self._it = None
                raise ValueError("batched(): incomplete batch")
        return tuple(batch)


class chain:
    """Return a chain object whose .__next__() method returns elements from the
    first iterable until it is exhausted, then elements from the next
    iterable, until all of the iterables are exhausted.
    """
    __slots__ = ("_source", "_active")

    def __new__(cls, *iterables):
        self = object.__new__(cls)
        self._source = iter(iterables)
        self._active = None
        return self

    @classmethod
    def from_iterable(cls, iterable, /):
        """Alternative chain() constructor taking a single iterable argument that evaluates lazily."""
        source = iter(iterable)
        self = object.__new__(cls)
        self._source = source
        self._active = None
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        while True:
            active = self._active
            if active is None:
                source = self._source
                if source is None:
                    raise StopIteration
                self._source = None
                active = iter(next(source))
                self._source = source
                self._active = active
            try:
                return next(active)
            except StopIteration:
                self._active = None

    __class_getitem__ = classmethod(_generic_alias)


class combinations:
    """Return successive r-length combinations of elements in the iterable.

    combinations(range(4), 3) --> (0,1,2), (0,1,3), (0,2,3), (1,2,3)
    """
    __slots__ = ("_pool", "_indices", "_size", "_stopped")

    def __new__(cls, iterable, r):
        size = _ssize(r)
        pool = tuple(iterable)
        if size < 0:
            raise ValueError("r cannot be negative")
        self = object.__new__(cls)
        self._pool = pool
        self._size = size
        self._stopped = size > len(pool)
        self._indices = None
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._stopped:
            raise StopIteration
        pool = self._pool
        size = self._size
        indices = self._indices
        if indices is None:
            self._indices = indices = list(range(size))
        else:
            # The rightmost index that is not at its last value moves on.
            last = len(pool) - size
            i = size - 1
            while i >= 0 and indices[i] == i + last:
                i -= 1
            if i < 0:
                self._stopped = True
                raise StopIteration
            index = indices[i] + 1
            while i < size:
                indices[i] = index
                index += 1
                i += 1
        return tuple([pool[i] for i in indices])


class combinations_with_replacement:
    """Return successive r-length combinations of elements in the iterable allowing individual elements to have successive repeats.

    combinations_with_replacement('ABC', 2) --> ('A','A'), ('A','B'), ('A','C'), ('B','B'), ('B','C'), ('C','C')
    """
    __slots__ = ("_pool", "_indices", "_size", "_stopped")

    def __new__(cls, iterable, r):
        size = _ssize(r)
        pool = tuple(iterable)
        if size < 0:
            raise ValueError("r cannot be negative")
        self = object.__new__(cls)
        self._pool = pool
        self._size = size
        self._stopped = not pool and size > 0
        self._indices = None
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._stopped:
            raise StopIteration
        pool = self._pool
        size = self._size
        indices = self._indices
        if indices is None:
            self._indices = indices = [0] * size
        else:
            last = len(pool) - 1
            i = size - 1
            while i >= 0 and indices[i] == last:
                i -= 1
            if i < 0:
                self._stopped = True
                raise StopIteration
            index = indices[i] + 1
            while i < size:
                indices[i] = index
                i += 1
        return tuple([pool[i] for i in indices])


class compress:
    """Return data elements corresponding to true selector elements.

    Forms a shorter iterator from selected data elements using the selectors
    to choose the data elements.
    """
    __slots__ = ("_data", "_selectors")

    def __new__(cls, data, selectors):
        self = object.__new__(cls)
        self._data = iter(data)
        self._selectors = iter(selectors)
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        data = self._data
        selectors = self._selectors
        while True:
            item = next(data)
            if next(selectors):
                return item


def _is_number(value):
    if isinstance(value, (int, float, complex)):
        return True
    kind = type(value)
    return hasattr(kind, "__index__") or hasattr(kind, "__int__") or hasattr(kind, "__float__")


class count:
    """Return a count object whose .__next__() method returns consecutive values.

    Equivalent to:
        def count(firstval=0, step=1):
            x = firstval
            while 1:
                yield x
                x += step
    """
    __slots__ = ("_count", "_step")

    def __new__(cls, start=0, step=1):
        if not _is_number(start) or not _is_number(step):
            raise TypeError("a number is required")
        if isinstance(start, int) and isinstance(step, int) and step == 1 and start <= _MAXSIZE:
            # A C counter keeps the plain value of a bool.
            start = int(start)
        self = object.__new__(cls)
        self._count = start
        self._step = step
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        value = self._count
        self._count = value + self._step
        return value

    def __repr__(self):
        """Return repr(self)."""
        step = self._step
        name = type(self).__name__
        if isinstance(step, int) and step == 1:
            return f"{name}({self._count!r})"
        return f"{name}({self._count!r}, {step!r})"


class cycle:
    """Return elements from the iterable until it is exhausted. Then repeat the sequence indefinitely."""
    __slots__ = ("_it", "_saved", "_index")

    def __new__(cls, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._saved = []
        self._index = 0
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        saved = self._saved
        it = self._it
        if it is not None:
            try:
                item = next(it)
            except StopIteration:
                self._it = None
            else:
                saved.append(item)
                return item
        if not saved:
            raise StopIteration
        index = self._index
        item = saved[index]
        index += 1
        self._index = 0 if index >= len(saved) else index
        return item


class dropwhile:
    """Drop items from the iterable while predicate(item) is true.

    Afterwards, return every element until the iterable is exhausted.
    """
    __slots__ = ("_func", "_it", "_started")

    def __new__(cls, predicate, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._func = predicate
        self._started = False
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        it = self._it
        if self._started:
            return next(it)
        func = self._func
        while True:
            item = next(it)
            if not func(item):
                self._started = True
                return item


class filterfalse:
    """Return those items of iterable for which function(item) is false.

    If function is None, return the items that are false.
    """
    __slots__ = ("_func", "_it")

    def __new__(cls, function, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._func = None if function is bool else function
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        it = self._it
        func = self._func
        if func is None:
            while True:
                item = next(it)
                if not item:
                    return item
        while True:
            item = next(it)
            if not func(item):
                return item


class groupby:
    """make an iterator that returns consecutive keys and groups from the iterable

      iterable
        Elements to divide into groups according to the key function.
      key
        A function for computing the group category for each element.
        If the key function is not specified or is None, the element itself
        is used for grouping.
    """
    __slots__ = ("_it", "_key", "_target", "_current", "_value", "_group")

    def __new__(cls, iterable, key=None):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._key = key
        self._target = self._current = self._value = _UNSET
        self._group = None
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        self._group = None
        # Skip to the next group.
        while True:
            current = self._current
            if current is not _UNSET:
                target = self._target
                if target is _UNSET or not (target is current or target == current):
                    break
            self._step()
        self._target = self._current
        group = _grouper(self, self._target)
        return (self._current, group)

    def _step(self):
        value = next(self._it)
        key = self._key
        current = value if key is None else key(value)
        self._value = value
        self._current = current


class _grouper:
    __slots__ = ("_parent", "_target")

    def __new__(cls, parent, tgtkey, /):
        if not isinstance(parent, groupby):
            raise TypeError(f"_grouper() argument 1 must be itertools.groupby, not {type(parent).__name__}")
        self = object.__new__(cls)
        self._parent = parent
        self._target = tgtkey
        # The latest group of a groupby reads from it.
        parent._group = id(self)
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        parent = self._parent
        if parent._group != id(self):
            raise StopIteration
        if parent._value is _UNSET:
            parent._step()
        target = self._target
        current = parent._current
        if not (target is current or target == current):
            raise StopIteration
        value = parent._value
        parent._value = _UNSET
        parent._current = _UNSET
        return value


def _slice_index(value, default):
    """The index of an islice argument, or -1 for one that cannot be used."""
    if value is None:
        return default
    try:
        return _ssize(value)
    except (TypeError, OverflowError):
        return -1


class islice:
    """islice(iterable, stop) --> islice object
    islice(iterable, start, stop[, step]) --> islice object

    Return an iterator whose next() method returns selected values from an
    iterable.  If start is specified, will skip all preceding elements;
    otherwise, start defaults to zero.  Step defaults to one.  If
    specified as another value, step determines how many values are
    skipped between successive calls.  Works like a slice() on a list
    but returns an iterator.
    """
    __slots__ = ("_it", "_next", "_stop", "_step", "_count")

    def __new__(cls, /, *args, **kwargs):
        if kwargs and cls.__init__ is object.__init__:
            raise TypeError("islice() takes no keyword arguments")
        given = len(args)
        if given < 2:
            raise TypeError(f"islice expected at least 2 arguments, got {given}")
        if given > 4:
            raise TypeError(f"islice expected at most 4 arguments, got {given}")
        limit = args[1 if given == 2 else 2]
        stop = _slice_index(limit, -1)
        if stop == -1 and limit is not None:
            raise ValueError("Stop argument for islice() must be None or an integer: 0 <= x <= sys.maxsize.")
        start = 0 if given == 2 else _slice_index(args[1], 0)
        if start < 0 or stop < -1:
            raise ValueError("Indices for islice() must be None or an integer: 0 <= x <= sys.maxsize.")
        step = 1 if given < 4 else _slice_index(args[3], 1)
        if step < 1:
            raise ValueError("Step for islice() must be a positive integer or None.")
        self = object.__new__(cls)
        self._it = iter(args[0])
        self._next = start
        self._stop = stop
        self._step = step
        self._count = 0
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        it = self._it
        if it is None:
            raise StopIteration
        stop = self._stop
        wanted = self._next
        try:
            while self._count < wanted:
                next(it)
                self._count += 1
            if stop != -1 and self._count >= stop:
                self._it = None
                raise StopIteration
            item = next(it)
        except BaseException:
            self._it = None
            raise
        self._count += 1
        wanted += self._step
        if stop != -1 and wanted > stop:
            wanted = stop
        self._next = wanted
        return item


class pairwise:
    """Return an iterator of overlapping pairs taken from the input iterator.

        s -> (s0,s1), (s1,s2), (s2, s3), ...
    """
    __slots__ = ("_it", "_old")

    def __new__(cls, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._old = _UNSET
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        it = self._it
        if it is None:
            raise StopIteration
        try:
            old = self._old
            if old is _UNSET:
                self._old = old = next(it)
                it = self._it
                if it is None:
                    self._old = _UNSET
                    raise StopIteration
            new = next(it)
        except BaseException:
            self._it = None
            self._old = _UNSET
            raise
        self._old = new
        return (old, new)


class permutations:
    """Return successive r-length permutations of elements in the iterable.

    permutations(range(3), 2) --> (0,1), (0,2), (1,0), (1,2), (2,0), (2,1)
    """
    __slots__ = ("_pool", "_indices", "_cycles", "_size", "_stopped")

    def __new__(cls, iterable, r=None):
        pool = tuple(iterable)
        size = len(pool)
        if r is not None:
            if not isinstance(r, int):
                raise TypeError("Expected int as r")
            size = _ssize(r)
            if size < 0:
                raise ValueError("r must be non-negative")
        self = object.__new__(cls)
        self._pool = pool
        self._size = size
        self._stopped = size > len(pool)
        self._indices = self._cycles = None
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._stopped:
            raise StopIteration
        pool = self._pool
        size = self._size
        n = len(pool)
        indices = self._indices
        if indices is None:
            self._indices = indices = list(range(n))
            self._cycles = list(range(n, n - size, -1))
        else:
            cycles = self._cycles
            i = size - 1
            while i >= 0:
                cycles[i] -= 1
                if cycles[i] == 0:
                    # Rotate the rest to the left.
                    index = indices[i]
                    j = i
                    while j < n - 1:
                        indices[j] = indices[j + 1]
                        j += 1
                    indices[n - 1] = index
                    cycles[i] = n - i
                    i -= 1
                else:
                    j = n - cycles[i]
                    index = indices[i]
                    indices[i] = indices[j]
                    indices[j] = index
                    break
            else:
                self._stopped = True
                raise StopIteration
        return tuple([pool[indices[i]] for i in range(size)])


class product:
    """Cartesian product of input iterables.  Equivalent to nested for-loops.

    For example, product(A, B) returns the same as:  ((x,y) for x in A for y in B).
    The leftmost iterators are in the outermost for-loop, so the output tuples
    cycle in a manner similar to an odometer (with the rightmost element changing
    on every iteration).

    To compute the product of an iterable with itself, specify the number
    of repetitions with the optional repeat keyword argument. For example,
    product(A, repeat=4) means the same as product(A, A, A, A).

    product('ab', range(3)) --> ('a',0) ('a',1) ('a',2) ('b',0) ('b',1) ('b',2)
    product((0,1), (0,1), (0,1)) --> (0,0,0) (0,0,1) (0,1,0) (0,1,1) (1,0,0) ...
    """
    __slots__ = ("_pools", "_indices", "_result", "_stopped")

    def __new__(cls, *iterables, repeat=1):
        times = _ssize(repeat)
        if times < 0:
            raise ValueError("repeat argument cannot be negative")
        if times == 0:
            pools = []
        elif len(iterables) > (_MAXSIZE // 8) // times:
            raise OverflowError("repeat argument too large")
        else:
            pools = [tuple(iterable) for iterable in iterables] * times
        self = object.__new__(cls)
        self._pools = pools
        self._indices = [0] * len(pools)
        self._result = None
        self._stopped = False
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._stopped:
            raise StopIteration
        pools = self._pools
        result = self._result
        if result is None:
            for pool in pools:
                if not pool:
                    self._stopped = True
                    raise StopIteration
            self._result = result = [pool[0] for pool in pools]
        else:
            # Advance like an odometer.
            indices = self._indices
            i = len(pools) - 1
            while i >= 0:
                pool = pools[i]
                index = indices[i] + 1
                if index < len(pool):
                    indices[i] = index
                    result[i] = pool[index]
                    break
                indices[i] = 0
                result[i] = pool[0]
                i -= 1
            if i < 0:
                self._stopped = True
                raise StopIteration
        return tuple(result)


class repeat:
    """repeat(object [,times]) -> create an iterator which returns the object
    for the specified number of times.  If not specified, returns the object
    endlessly.
    """
    __slots__ = ("_element", "_times")

    def __new__(cls, object, times=_UNSET):
        if times is _UNSET:
            left = -1
        else:
            left = _ssize(times)
            if left < 0:
                left = 0
        self = super().__new__(cls)
        self._element = object
        self._times = left
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        left = self._times
        if left == 0:
            raise StopIteration
        if left > 0:
            self._times = left - 1
        return self._element

    def __length_hint__(self):
        """Private method returning an estimate of len(list(it))."""
        if self._times == -1:
            raise TypeError("len() of unsized object")
        return self._times

    def __repr__(self):
        """Return repr(self)."""
        name = type(self).__name__
        if self._times == -1:
            return f"{name}({self._element!r})"
        return f"{name}({self._element!r}, {self._times})"


class starmap:
    """Return an iterator whose values are returned from the function evaluated with an argument tuple taken from the given sequence."""
    __slots__ = ("_func", "_it")

    def __new__(cls, function, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._func = function
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        arguments = tuple(next(self._it))
        return self._func(*arguments)


class takewhile:
    """Return successive entries from an iterable as long as the predicate evaluates to true for each entry."""
    __slots__ = ("_func", "_it", "_stopped")

    def __new__(cls, predicate, iterable, /):
        self = object.__new__(cls)
        self._it = iter(iterable)
        self._func = predicate
        self._stopped = False
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._stopped:
            raise StopIteration
        item = next(self._it)
        if self._func(item):
            return item
        self._stopped = True
        raise StopIteration


class _tee_dataobject:
    """teedataobject(iterable, values, next, /)
    --

    Data container common to multiple tee objects.
    """
    # Up to _LINK_CELLS values that a branch has read, then the next block.
    # The branches that have passed a block no longer hold it.
    __slots__ = ("_it", "_values", "_link", "_running")

    def __new__(cls, iterable, values, next, /):
        if not isinstance(values, list):
            raise TypeError(f"teedataobject() argument 2 must be list, not {type(values).__name__}")
        if (len(values) > _LINK_CELLS or len(values) < _LINK_CELLS and next is not None
                or next is not None and type(next) is not _tee_dataobject):
            raise ValueError("Invalid arguments")
        return _tee_block(iterable, list(values), next)


_LINK_CELLS = 57


def _tee_block(iterator, values, link):
    block = object.__new__(_tee_dataobject)
    block._it = iterator
    block._values = values
    block._link = link
    block._running = False
    return block


class _tee:
    """Iterator wrapped to make it copyable."""
    __slots__ = ("_block", "_index", "__weakref__")

    def __new__(cls, iterable, /):
        return _tee_branch(iter(iterable))

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        index = self._index
        block = self._block
        if index >= _LINK_CELLS:
            link = block._link
            if link is None:
                block._link = link = _tee_block(block._it, [], None)
            self._block = block = link
            self._index = index = 0
        values = block._values
        if index < len(values):
            value = values[index]
        else:
            if block._running:
                raise RuntimeError("cannot re-enter the tee iterator")
            block._running = True
            try:
                value = next(block._it)
            finally:
                block._running = False
            values.append(value)
        self._index = index + 1
        return value

    def __copy__(self):
        """Returns an independent iterator."""
        copied = object.__new__(type(self))
        copied._block = self._block
        copied._index = self._index
        return copied


def _tee_branch(iterator):
    if isinstance(iterator, _tee):
        return iterator.__copy__()
    branch = object.__new__(_tee)
    branch._block = _tee_block(iterator, [], None)
    branch._index = 0
    return branch


def tee(iterable, n=2, /):
    """Returns a tuple of n independent iterators."""
    size = _ssize(n)
    if size < 0:
        raise ValueError("n cannot be negative")
    if size == 0:
        return ()
    branch = _tee_branch(iter(iterable))
    branches = [branch]
    while len(branches) < size:
        branches.append(branch.__copy__())
    return tuple(branches)


class zip_longest:
    """Return a zip_longest object whose .__next__() method returns a tuple where
    the i-th element comes from the i-th iterable argument.  The .__next__()
    method continues until the longest iterable in the argument sequence
    is exhausted and then it raises StopIteration.  When the shorter iterables
    are exhausted, the fillvalue is substituted in their place.  The fillvalue
    defaults to None or can be specified by a keyword argument.

    """
    __slots__ = ("_iterators", "_active", "_fillvalue")

    def __new__(cls, *iterables, fillvalue=None):
        self = object.__new__(cls)
        self._iterators = [iter(iterable) for iterable in iterables]
        self._active = len(self._iterators)
        self._fillvalue = fillvalue
        return self

    def __iter__(self):
        """Implement iter(self)."""
        return self

    def __next__(self):
        """Implement next(self)."""
        if self._active == 0:
            raise StopIteration
        iterators = self._iterators
        row = []
        index = 0
        for iterator in iterators:
            if iterator is None:
                item = self._fillvalue
            else:
                try:
                    item = next(iterator)
                except StopIteration:
                    self._active -= 1
                    if self._active == 0:
                        raise
                    item = self._fillvalue
                    iterators[index] = None
                except BaseException:
                    self._active = 0
                    raise
            row.append(item)
            index += 1
        return tuple(row)
