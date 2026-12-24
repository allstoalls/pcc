# A special method that is None says that the type has no such operation.
class Refuses:
    __iter__ = None
    __contains__ = None
    __reversed__ = None

    def __getitem__(self, index):
        return index


class Broken:
    def __iter__(self):
        return missing()


def missing():
    return None()


def unpack(value):
    first, second = value


def loop(value):
    for item in value:
        print(item)


for call in (
    lambda: iter(Refuses()), lambda: 3 in Refuses(), lambda: reversed(Refuses()), lambda: list(Refuses()),
    lambda: [item for item in Refuses()], lambda: print(*Refuses()), lambda: unpack(Refuses()),
    lambda: loop(Refuses()), lambda: iter(Broken()), lambda: unpack(Broken()),
):
    try:
        print(call())
    except TypeError as error:
        print(error)
