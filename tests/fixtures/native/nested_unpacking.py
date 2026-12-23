"""Nested unpacking: values, error messages and order, from every binding form."""


def show(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


def loop(rows):
    out = []
    for x, (y, z) in rows:
        out.append((x, y, z))
    return out


def typed_loop():
    out = []
    for x, (y, z) in [(1, (2, 3)), (4, (5, 6))]:
        out.append(x + y + z)
    return out


def enum_loop(rows):
    out = []
    for i, (y, z) in enumerate(rows):
        out.append((i, y, z))
    return out


def items_loop(mapping):
    out = []
    for key, (y, z) in mapping.items():
        out.append((key, y, z))
    return out


def comp(rows):
    return [(x, y, z) for x, (y, z) in rows]


def dict_comp(mapping):
    return {key: y for key, (y, z) in mapping.items()}


def gen(rows):
    for x, (y, z) in rows:
        yield x, y, z


class Manager:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *info):
        return False


def managed(value):
    with Manager(value) as (x, (y, z)):
        return x, y, z


def listed(rows):
    return list(gen(rows))


for tail in [(2, 3), [2, 3], "ab", {5: 0, 6: 0}, {5}, iter([2, 3]), (2,), (2, 3, 4), 5, None, zip([1], [2])]:
    for function in (loop, comp, listed):
        if hasattr(tail, "__next__"):
            tail = iter([2, 3])
        show("rows", lambda: function([(1, tail)]))
    if not hasattr(tail, "__next__"):
        show("enumerate", lambda: enum_loop([tail]))
        show("items", lambda: items_loop({"k": tail}))
        show("dict comp", lambda: dict_comp({"k": tail}))
        show("with", lambda: managed((1, tail)))
print(typed_loop())
