"""Lists, dicts and tuples that come and go: what they hold ends when it should, and cycles are found.

The only thread of a process makes, tracks and frees them on short ways in
pcc. The end repeats the same with a second thread, where there are none.
"""

import gc
import threading
import weakref


ended = []


class Named:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        ended.append(self.name)


class Kept:
    saved = []

    def __del__(self):
        Kept.saved.append(self)


class Maker:
    """Makes and drops containers while another one ends."""

    def __del__(self):
        made = [[number, {number: [number]}] for number in range(20)]
        ended.append(sum(len(inner) for inner in made))


def over():
    told = list(ended)
    ended.clear()
    return told


def temporary(count):
    total = 0
    for number in range(count):
        empty, pairs, three, two = [], {}, [number, number, number], (number, count)
        named = {"a": number}
        total += len(empty) + len(pairs) + len(three) + len(two) + named["a"]
        empty.append(number)
        pairs[number] = three
        total += empty[0] + len(pairs[number])
    return total


def held_values():
    group = [Named("a"), {"b": Named("b"), "c": [Named("c"), (Named("d"), 1)]}, (Named("e"),)]
    print(over(), end=" ")
    group[1].pop("b")
    print(over(), end=" ")
    del group[2]
    print(over(), end=" ")
    group = None
    print(over())
    table = {Named("key"): Named("value"), "plain": 1, "last": Named("last")}
    print(len(table), over(), end=" ")
    del table
    print(over())
    shared = Named("shared")
    first, second = {"x": shared, "y": [shared]}, {"z": (shared,)}
    del shared, first
    print(over(), end=" ")
    second.clear()
    print(over(), second)


def removed_entries():
    table = {number: Named(number) for number in range(6)}
    for number in (1, 4, 0):
        del table[number]
    print(over(), end=" ")
    table[9] = Named(9)
    del table
    print(over())


def nested(depth):
    inner = Named("deep")
    for level in range(depth):
        inner = [inner] if level % 3 == 0 else {"down": inner} if level % 3 == 1 else (inner, level)
    print(over(), end=" ")
    del inner
    print(over())


def cycles():
    alone = []
    alone.append(alone)
    table = {"self": None, "named": Named("in a cycle")}
    table["self"] = table
    pair = ([], Named("through a tuple"))
    pair[0].append(pair)
    print(over(), end=" ")
    del alone, table, pair
    print(over(), end=" ")
    found = gc.collect()
    print(found > 2, sorted(over()))


def cycle_among_temporaries():
    for number in range(3000):
        made = [number]
        if number % 500 == 0:
            made.append(made)
            made.append(Named(number))
        other = {number: made}
    del made, other
    gc.collect()
    print(sorted(over()))


def saved_by_its_end():
    table = {"kept": Kept(), "list": [1, 2]}
    table["kept"].other = [table["list"]]
    del table
    print(len(Kept.saved), Kept.saved[0].other)
    Kept.saved.clear()


def made_while_ending():
    holder = {"maker": Maker(), "after": Named("after")}
    del holder
    print(over())


class Listed(list):
    pass


class Table(dict):
    pass


def watched():
    told = []
    first, second = Listed([1, Named("listed")]), Table(a=[2], b=Named("table"))
    seen = [weakref.ref(first, lambda _: told.append("list")), weakref.ref(second, lambda _: told.append("dict"))]
    print([one() is not None for one in seen], end=" ")
    del first
    print([one() is None for one in seen], over(), end=" ")
    del second
    print([one() is None for one in seen], over(), told)


def tracked():
    inside = [[], {}, [[]]]
    print([gc.is_tracked(one) for one in (inside, inside[0], inside[2], {"a": []})], end=" ")
    known = gc.get_objects()
    print([sum(one is asked for one in known) for asked in (inside, inside[0], inside[2])])


def reused():
    """A cell that a container leaves is empty for the next one."""
    for size in (0, 1, 3, 4, 5, 9, 40):
        made = [size] * size
        table = {number: size for number in range(size)}
        pair = tuple(made)
        del made, table, pair
        made, table = [], {}
        print(made, table, len(made), len(table), end=" ")
        made.extend(range(size))
        table.update((number, number) for number in range(size))
        print(sum(made) == sum(table), end=" ")
    print()


def many_at_once():
    groups = [[{"n": number}, [number], (number, [number])] for number in range(5000)]
    print(sum(one[0]["n"] + one[1][0] + one[2][1][0] for one in groups), end=" ")
    for start in (0, 1, 2):
        del groups[start::3]
    print(len(groups), sum(one[0]["n"] for one in groups) > 0, end=" ")
    groups.clear()
    print(len(groups))


def no_collection():
    gc.disable()
    made = [[number] for number in range(4000)]
    made.append(made)
    made.append(Named("waits"))
    del made
    print(over(), end=" ")
    gc.enable()
    gc.collect()
    print(over())


def everything():
    print(temporary(2000))
    held_values()
    removed_entries()
    nested(40)
    cycles()
    cycle_among_temporaries()
    saved_by_its_end()
    made_while_ending()
    watched()
    tracked()
    reused()
    many_at_once()
    no_collection()


everything()
ready, goes_on = threading.Event(), threading.Event()
sums = []


def beside():
    ready.set()
    sums.append(temporary(3000))
    goes_on.wait()


other = threading.Thread(target=beside)
other.start()
ready.wait()
everything()
goes_on.set()
other.join()
print(sums)
everything()
