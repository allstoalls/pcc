"""``super()`` without arguments in a method whose first parameter another function uses, too."""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

PROGRAM = '''\
import asyncio
import functools
import gc


class Base:
    made = 0

    def __new__(cls, *args):
        Base.made += 1
        return object.__new__(cls)

    def __init__(self, name="base"):
        self.name = name

    def wraps(self, function):
        return (type(self).__name__, self.name, function)

    @classmethod
    def kind(cls, *args):
        return ("kind", cls.__name__) + args

    @staticmethod
    def plain(*args):
        return ("plain",) + args

    @property
    def title(self):
        return "title of " + self.name

    async def later(self, value):
        return (self.name, value)

    def each(self):
        yield self.name

    def __enter__(self):
        return self

    def __repr__(self):
        return "<" + self.name + ">"

    def __del__(self):
        print("gone", self.name)


class Sub(Base):
    def __new__(cls, *args):
        made = super().__new__(cls, *args)
        made.maker = lambda: cls.__name__
        return made

    def __init__(self, name):
        super().__init__(name + "!")
        self.show = None
        del self.show

        def show():
            return self.name

        print("init", show())

    def wraps(self, function):
        wrapped = super().wraps(function)

        @functools.wraps(function)
        def inner(*args, **kwargs):
            return self.name, function(*args, **kwargs)

        return inner(4), wrapped[:2]

    def keywords(self, function):
        def inner():
            return self

        return super().wraps(function=function)[:2], super().wraps(*[function])[:2], inner() is self

    @classmethod
    def kind(cls, *args):
        return super().kind(*args), (lambda: cls.__name__)()

    def plain(self, *args):
        return super().plain(*args), (lambda: self.name)()

    @property
    def title(self):
        def inner():
            return self.name

        return super().title + "/" + inner()

    async def later(self, value):
        async def inner():
            return self.name

        first = await super().later(value)
        return first, await inner()

    def each(self):
        def inner():
            return self.name

        yield from super().each()
        yield inner()
        yield super().title

    def value(self):
        parent = super()
        reader = lambda: self
        return parent.wraps(3), parent.__self__ is reader(), parent.__thisclass__.__name__

    def entered(self):
        def inner():
            return self

        with super().__enter__() as same:
            return same is inner()

    def __exit__(self, *args):
        return False

    def __repr__(self):
        return super().__repr__() + "".join(str(self.name) for _ in range(2))


def length(value):
    return value + 1


class Assigned(Base):
    def other(self, another):
        def change():
            nonlocal self
            self = another

        before = super().wraps(1)
        change()
        return before, super().wraps(2), super().title

    def during(self, another):
        def change():
            nonlocal self
            self = another
            return "changed"

        return super().wraps(change()), super().wraps(0)

    def wrong(self, value):
        def change():
            nonlocal self
            self = value

        change()
        try:
            super().wraps(1)
        except TypeError as error:
            return type(error).__name__

    def deleted(self):
        def inner():
            return self

        del self
        answers = []
        try:
            super().wraps(1)
        except NameError as error:
            answers.append(str(error))
        try:
            super().title
        except NameError as error:
            answers.append(str(error))
        try:
            super()
        except RuntimeError as error:
            answers.append(str(error))
        try:
            inner()
        except NameError as error:
            answers.append(str(error))
        return answers


def local(extra):
    class Inner(Sub):
        def wraps(self, function):
            def inner():
                return self.name, extra

            return super().wraps(function), inner()

        def many(self):
            def inner():
                return self

            return [super(Inner, self).title for _ in range(2)], inner().name

    return Inner("inner")


class Left(Base):
    def wraps(self, function):
        reader = lambda: self.name
        return ("left", reader()) + super().wraps(function)


class Right(Base):
    def wraps(self, function):
        def reader():
            return self.name

        return ("right", reader()) + super().wraps(function)


class Both(Left, Right):
    pass


def main():
    one = Sub("one")
    print(one.maker(), Base.made)
    print(one.wraps(length))
    print(one.keywords(1))
    print(Sub.kind(1, 2), one.kind())
    print(one.plain(5))
    print(one.title)
    print(asyncio.run(one.later(6)))
    print(list(one.each()))
    print(one.value())
    print(one.entered(), one)
    a, b = Assigned("a"), Assigned("b")
    print(a.other(b))
    print(a.during(b))
    print(a.wrong(7))
    print(a.deleted())
    del a, b
    inner = local("extra")
    print(inner.wraps(length))
    print(inner.many())
    del inner
    print(Both("both").wraps(9))
    for _ in range(200):
        one.wraps(length), one.title, one.keywords(2)
    del one


main()
gc.collect()
print("end")
'''


@pytest.mark.integration
def test_super_reads_the_receiver_from_its_cell(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)
