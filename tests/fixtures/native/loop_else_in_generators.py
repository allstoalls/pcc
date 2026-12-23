"""A loop's else clause in a generator whose body suspends."""


def whiles(stop):
    i = 0
    while i < 3:
        yield i
        if i == stop:
            break
        i += 1
    else:
        yield "else"
    yield "end"


def fors(stop):
    for i in range(3):
        yield i
        if i == stop:
            break
    else:
        yield "else"
    yield "end"


def for_list(items, stop):
    for i in items:
        yield i
        if i == stop:
            break
    else:
        yield "else"
    yield "end"


def nested(stop):
    n = 0
    while n < 2:
        for i in range(2):
            yield n, i
            if i == stop:
                break
        else:
            yield "inner else"
        n += 1
    else:
        yield "outer else"


def in_try(stop):
    i = 0
    while i < 3:
        try:
            yield i
            if i == stop:
                break
            i += 1
        finally:
            yield "finally"
    else:
        yield "else"


for stop in (1, 9):
    for function in (whiles, fors, nested, in_try):
        print(function.__name__, stop, list(function(stop)))
    print("for_list", list(for_list([0, 1, 2], stop)))
