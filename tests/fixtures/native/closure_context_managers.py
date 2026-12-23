"""Local context managers whose methods read the enclosing function's names."""


def plain(pair):
    class Ctx:
        def __enter__(self):
            return pair

        def __exit__(self, *info):
            print("exit", pair, info[0])
            return True
    with Ctx() as x:
        print(x)
    with Ctx() as (a, *b):
        raise ValueError(a, b)
    with Ctx():
        return x, a, b


def silent(log):
    class Ctx:
        def __enter__(self):
            log.append("enter")

        def __exit__(self, *info):
            log.append("exit")
    with Ctx() as x:
        log.append(x)
    return log


def gen(pair):
    class Ctx:
        def __enter__(self):
            return pair

        def __exit__(self, *info):
            return False
    with Ctx() as (a, *b):
        yield a
        yield b
    yield b


def fails(log):
    class Ctx:
        def __enter__(self):
            raise KeyError(log)

        def __exit__(self, *info):
            log.append("exit")
    try:
        with Ctx() as x:
            log.append(x)
    except KeyError as error:
        print(repr(error))
    return log


print(plain(([1], [2], [3])))
print(silent([]))
print(list(gen(([1], [2], [3]))))
print(fails([1]))
