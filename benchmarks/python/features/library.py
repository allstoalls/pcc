"""Deterministic operations for Python library and binding features."""
from array import array
import bisect
import copy
import copyreg
from copyreg import dispatch_table
from contextlib import closing, contextmanager
from functools import _CacheInfo, _make_key
from io import BytesIO, StringIO
import math
import string

import library_support


class _Ticks:
    def __init__(self, ticks):
        self.ticks = ticks

    def __index__(self):
        return self.ticks


class _Quarters(_Ticks):
    def __float__(self):
        return self.ticks / 4.0

    def __floor__(self):
        return self.ticks // 4

    def __ceil__(self):
        return (self.ticks + 3) // 4

    def __trunc__(self):
        return int(self.ticks / 4.0)


def math_protocols(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        distance = math.hypot(_Quarters(12 * n), _Ticks(4 * n))
        value = _Quarters(4 * n + 1)
        total += int(distance) + math.floor(value) + math.ceil(value) + math.trunc(value)
        total += int(math.fsum((1e16, n, -1e16))) + math.sumprod((n, n + 1), (2, 3))
        total += math.gcd(n, 12) + math.isqrt(n * n)
    return total


def utility_templates(count: int) -> int:
    total = 0
    for i in range(count):
        value = i % 8 + 1
        with closing(StringIO("$label:${value} $$")) as stream:
            template = string.Template(stream.read())
            line = template.substitute(label="item", value=value)
            partial = template.safe_substitute(value=value)
        total += int(line[5]) + (line == "item:%d $" % value)
        total += stream.closed + (partial == "$label:%d $" % value)
    return total


class _Journal:
    def __init__(self):
        self.closed = 0
        self.handled = 0

    def entry(self, *, value):
        try:
            yield value
        except KeyError:
            self.handled += value
        finally:
            self.closed += 1


def bound_context(count: int) -> int:
    total = 0
    for i in range(count):
        journal = _Journal()
        method = journal.entry
        scope = contextmanager(method)
        try:
            with scope(value=i % 8 + 1) as value:
                total += value
                if i % 3 == 1:
                    raise KeyError(value)
                if i % 3 == 2:
                    raise ValueError(value)
        except ValueError as error:
            total += error.args[0]
        total += journal.handled + journal.closed
        total += (scope.__wrapped__ is method) + (scope.__name__ == "entry")
    return total


def _imported_phase(n):
    from library_support import phase as open_phase
    from library_support import plain

    events = []
    with library_support.phase(events) as first:
        events.append(first)
    with open_phase(events, value=n) as second:
        events.append(second)
        raise KeyError(second)
    return sum(events) + next(plain(n))


def imported_context(count: int) -> int:
    total = 0
    for i in range(count):
        total += _imported_phase(i % 8 + 1)
    return total


_module_scope = locals()


class _Snapshot:
    def read(self, value):
        def recall():
            return value

        if value % 2:
            marker = self
        first = locals()
        first["value"] = 0
        marker = self
        second = locals()
        del marker
        result = int("%(value)d" % second) + second["recall"]()
        result += (first is not second) + (second["marker"] is self)
        result += (("marker" in first) == bool(value % 2)) + ("marker" not in locals())
        return result + (_module_scope is globals())


def locals_snapshot(count: int) -> int:
    view = _Snapshot()
    total = 0
    for i in range(count):
        total += view.read(i % 8 + 1)
    return total


class _Buffer:
    def __init__(self):
        self.items = None


def _receive(buffer):
    buffer.items.extend((yield 1))


def optional_receiver(count: int) -> int:
    total = 0
    for i in range(count):
        buffer = _Buffer()
        original = []
        buffer.items = original
        pending = _receive(buffer)
        total += next(pending)
        buffer.items = []
        try:
            pending.send([i % 8 + 1])
        except StopIteration:
            total += original[0] + (not buffer.items)
    return total


class _Node:
    def __init__(self):
        self.edges = []

    def __deepcopy__(self, memo):
        clone = _Node()
        memo[id(self)] = clone
        clone.edges = copy.deepcopy(self.edges, memo)
        return clone


def deepcopy_memo(count: int) -> int:
    total = 0
    for i in range(count):
        node = _Node()
        shared = [i % 8 + 1]
        seed = []
        node.edges = [node, shared, (shared, seed)]
        replacement = [3]
        memo = {id(seed): replacement}
        clone = copy.deepcopy(node, memo=memo)
        back, leaf, pair = clone.edges
        total += leaf[0] + pair[1][0] + (pair[1] is replacement)
        total += (leaf is pair[0]) + (leaf is not shared)
        total += (back is clone) + (memo[id(node)] is clone)
        node.edges.clear()
        clone.edges.clear()
    return total


class Template:
    def __init__(self, value):
        self.value = value


def describe(template):
    return template.value


def _cached_template(cache, key, text):
    if key not in cache:
        from library_support import Template
        cache[key] = Template(text)
    from library_support import describe
    return describe(cache[key])


def local_shadow(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        cache = {}
        total += _cached_template(cache, n, "x" * n)
        total += _cached_template(cache, n, "ignored")
        total += describe(Template(n))
    return total


class _Parcel:
    def __init__(self, number):
        self.number = number


def _parcel_args(item):
    return _Parcel, (item.number,)


def _next_parcel_args(item):
    return _Parcel, (item.number + 1,)


def copy_registration(count: int) -> int:
    total = 0
    previous = dispatch_table.get(_Parcel)
    try:
        for i in range(count):
            item = _Parcel(i % 8 + 1)
            copyreg.pickle(_Parcel, _parcel_args, _Parcel)
            total += dispatch_table[_Parcel](item)[1][0]
            try:
                copyreg.pickle(_Parcel, None)
            except TypeError:
                total += dispatch_table[_Parcel] is _parcel_args
            copyreg.pickle(_Parcel, _next_parcel_args)
            total += copyreg.dispatch_table[_Parcel](item)[1][0]
            code = 17000000 + item.number
            copyreg.add_extension(__name__, "_Parcel", code)
            try:
                copyreg.add_extension(__name__, "_Other", code)
            except ValueError:
                total += 1
            finally:
                copyreg.remove_extension(__name__, "_Parcel", code)
            try:
                copyreg.add_extension(__name__, "_Parcel", 0)
            except ValueError:
                total += 1
    finally:
        if previous is None:
            dispatch_table.pop(_Parcel, None)
        else:
            dispatch_table[_Parcel] = previous
    return total


def _score(row):
    return row[0]


def keyed_bisect(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8
        rows = [(2 * k, "row") for k in range(8)]
        new = (2 * n, "new")
        bisect.insort_left(rows, new, key=_score)
        total += bisect.bisect_right(rows, 2 * n, key=_score) + bisect.bisect_left(rows, 2 * n + 1, key=_score)
        total += rows[n] is new
    return total


def cache_parts(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8
        key = _make_key((n, "x"), {"b": n}, n % 2 == 1)
        again = _make_key((n, "x"), {"b": n}, n % 2 == 1)
        info = _CacheInfo(hits=n, misses=1, maxsize=None, currsize=2)
        total += (key == again) + (hash(key) == hash(again)) + len(key)
        total += info.hits + info._replace(misses=3).misses + len(info)
    return total


def numeric_functions(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        total += round(math.sqrt(n * n)) + round(math.log2(math.exp2(n)))
        total += round(math.sin(n) ** 2 + math.cos(n) ** 2) + round(4 * math.atan2(n, n) / math.pi)
        total += int(math.fmod(17.0, n)) + int(math.ldexp(n, 2))
    return total


_WORDS = tuple("ab" * n + "cd" for n in range(1, 9))
_BYTES = tuple(text.encode() for text in _WORDS)


def text_search(count: int) -> int:
    total = 0
    for i in range(count):
        text, data = _WORDS[i % 8], _BYTES[i % 8]
        total += text.find("cd") + text.rfind("ab") + text.count("ab")
        total += data.find(b"cd") + data.rfind(b"ab") + data.count(b"ab")
    return total


def buffer_growth(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        stream = BytesIO(b"ab" * n)
        whole = stream.getbuffer()
        part = whole[1:]
        whole.release()
        try:
            stream.write(b"x" * 64)
        except BufferError:
            total += 1  # the part still pins the stream
        part.release()
        total += stream.write(b"x" * 64)
        joined = bytearray(b",").join([bytearray(b"a,b"), b"c" * n])
        total += len(joined) + len(joined.split(b",")) + len(joined.replace(b"c", b"dd"))
        total += type(joined * 2) is bytearray
    return total


def shared_buffers(count: int) -> int:
    total = 0
    for i in range(count):
        n = i % 8 + 1
        numbers = array("i", range(n, n + 6))
        view = memoryview(numbers)
        back = view[::-2]
        total += back[0] + len(back)
        numbers.reverse()
        total += view[0] + sum(numbers[1::2])
        numbers.byteswap()
        total += view[0] != n + 5
        stream = BytesIO(bytes(range(16)))
        data = stream.getbuffer()
        stream.seek(1)
        total += stream.readinto(data[8:12]) + data[11]
    return total


CASES = {
    "python.stdlib.math": (math_protocols, 4752),
    "python.stdlib.utility-templates": (utility_templates, 480),
    "python.stdlib.bound-generator-context": (bound_context, 669),
    "python.stdlib.imported-generator-context": (imported_context, 1184),
    "python.builtins.locals-snapshot": (locals_snapshot, 896),
    "python.generators.optional-receiver": (optional_receiver, 416),
    "python.copy.deepcopy-memo": (deepcopy_memo, 800),
    "python.imports.local-shadow": (local_shadow, 864),
    "python.stdlib.copyreg": (copy_registration, 832),
    "python.stdlib.bisect.keys": (keyed_bisect, 768),
    "python.stdlib.functools-cache-parts": (cache_parts, 1216),
    "python.stdlib.shared-numeric": (numeric_functions, 1976),
    "python.stdlib.shared-text-words": (text_search, 2624),
    "python.stdlib.buffer-growth": (buffer_growth, 5792),
    "python.stdlib.shared-buffers": (shared_buffers, 3232),
}
