"""Empty dicts, which share their tables in pcc: what is done to one shows in no other."""

import copy
import gc


def names(**given):
    return given


def grown(count):
    made = {}
    for number in range(count):
        made[number] = str(number)
    return made


def refused(action, *arguments):
    try:
        action(*arguments)
    except (KeyError, RuntimeError, TypeError) as error:
        return repr(error)
    return "nothing"


def asked():
    empty = {}
    print(empty, len(empty), bool(empty), "a" in empty, empty.get("a"), empty.get("a", 3), list(empty), list(empty.items()))
    print(refused(lambda: empty["a"]), refused(empty.popitem), refused(empty.pop, "a"), refused(empty.__delitem__, "a"), empty.pop("a", 4))
    empty.clear()
    empty.update({})
    empty.update()
    print(empty, {} == empty, empty == {}, {} | empty, {**empty}, dict(empty), dict(**empty), empty.copy(), sorted(empty), repr(empty))
    print({}.keys() & {1}, {}.items() == {}.items(), {}.keys() == set(), [key for key in {}], list(reversed({})))


def changed():
    made = [{} for _ in range(12)]
    made[0]["a"] = 1
    made[1][(1, 2)] = 3
    made[2].setdefault("k", []).append(1)
    made[3].update(x=1)
    made[4].update([("y", 2)])
    made[5] |= {"z": 3}
    made[6][1.5] = made[6]
    made[7]["gone"] = 1
    del made[7]["gone"]
    made[8]["gone"] = 1
    made[8].popitem()
    made[9]["gone"] = 1
    made[9].clear()
    print(made, {})
    for one in made[7:]:
        one["again"] = len(one)
    print(made[7:], {})
    print(refused(made[11].__setitem__, [], 1), made[11], {})


def while_walked():
    walked = {}
    place = iter(walked)
    walked[1] = 1
    print(refused(next, place))
    place = iter({})
    print(next(place, "end"), next(place, "end"))


def copied():
    for count in (0, 1, 5, 6, 7, 10, 11, 12, 90, 3000):
        made = grown(count)
        other, third = made.copy(), {}
        third.update(made)
        keys = dict.fromkeys(made)
        print(count, len(made), other == made, third == made, list(made)[-2:], keys == dict.fromkeys(range(count)))
        made.clear()
        made["x"] = count
        for key in list(other):
            del other[key]
        print(made, other, len(third), {**third, **made} == {**third, "x": count})
    print(copy.deepcopy({"a": {}, "b": {"c": {}}}), copy.copy({}))


def called():
    print(names(), names(a=1), names(**{}), names(**{"x": 1}), names(**grown(0)))
    first, second = names(), names()
    first["mine"] = 1
    print(first, second, names())


class Registry(dict):
    pass


class Plain:
    pass


def owned():
    registry = Registry()
    print(registry, len(registry), Registry({}), Registry(**{}))
    registry["a"] = 1
    print(registry, Registry(), Registry({"b": 2}))
    plain = Plain()
    print(plain.__dict__, vars(Plain()))
    plain.__dict__["y"] = 3
    print(plain.y, vars(plain), vars(Plain()))


def in_cycles():
    ring = [{} for _ in range(300)]
    for index, one in enumerate(ring):
        one["next"] = ring[(index + 1) % 300]
        one["own"] = {}
    plain = Plain()
    plain.self, plain.empty = plain, {}
    del ring, one, plain
    print(gc.collect() > 0, {})


asked()
changed()
while_walked()
copied()
called()
owned()
in_cycles()
