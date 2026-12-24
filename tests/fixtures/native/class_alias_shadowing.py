"""An alias of a class beside a local variable of the class's own name."""


class code:
    def __init__(self):
        self.n = 1


class pair(tuple):
    pass


class trouble(Exception):
    pass


Code = code
Pair = pair
Trouble = trouble


def f():
    code = Code()
    code.n += 1
    return code


def g(code, pair):
    other = Code()
    made = Pair((code, pair))
    return other.n, type(other) is Code, made, type(made) is Pair


def h():
    try:
        raise Trouble(1)
    except Trouble as trouble:
        return trouble.args, isinstance(trouble, Trouble), Trouble(2).args


def local():
    class code:
        n = 5

    made = code()
    return made.n, Code().n, type(made) is Code


print(f().n, g(3, 4), h(), local())
