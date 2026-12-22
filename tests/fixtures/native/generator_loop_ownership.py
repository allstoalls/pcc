"""Values unpacked by a loop stay alive across the generator's suspensions."""


def plain(rows):
    for x, (y, z) in rows:
        yield x
        yield y, z


def flat(rows):
    for y, z in rows:
        yield y
        yield y, z


def flat_star(rows):
    for y, *z in rows:
        yield y
        yield y, z


def now(rows):
    for y, *z in rows:
        yield y, z


def assigned(rows):
    for row in rows:
        y, *z = row
        yield y
        yield y, z


def nested_star(rows):
    for x, (y, *z) in rows:
        yield y, z


def make(*items):
    return [list(items)]


print(list(plain([(1, (make(1), make(2)))])))
print(list(flat([(make(1), make(2))])))
print(list(flat_star([(make(1), make(2))])))
print(list(now([(make(1), make(2))])))
print(list(assigned([(make(1), make(2))])))
print(list(nested_star([(1, (make(1), make(2)))])))
