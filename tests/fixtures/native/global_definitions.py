"""A function binds a class or a function to a module name with ``global``."""
def build():
    global Made
    class Made:
        tag = 1

        def me(self):
            return Made

        def nested(self):
            def inner():
                return self
            return inner.__qualname__

    def use(value):
        return isinstance(value, Made)
    return use(Made()), Made().me() is Made, Made().nested()


print(build(), Made.tag, Made.__qualname__, Made.__name__)
first = Made
build()
print(first is Made, isinstance(first(), Made))


def again():
    global Other

    class Other(Made):
        def __init__(self):
            super().__init__()
            self.n = 3
    return Other()


print(again().n, Other.__mro__[1] is Made)


def define():
    global helper

    def helper(n):
        return n + 1

    def twice(n):
        return helper(helper(n))
    return twice(1)


print(define(), helper(5))
