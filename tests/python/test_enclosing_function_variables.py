"""Classes and lambdas inside a function read its variables, compared with CPython.

A name is looked up in the scope that binds it when it is read: a class body
two functions deep reaches the outer function, a lambda in a nested scope sees
a later assignment, and what a class binds is hidden from the scopes in it.
"""

from __future__ import annotations

import pytest

from tests.python.test_class_body_name_lookup import _run_both, _write

PROGRAMS = {
    "classes_two_functions_deep": r'''
# a class two functions deep reads variables of the outer one
def reads(word):
    def run():
        class Inner:
            text = word
            size = len(word)

            def get(self):
                return word

            def again(self, value=word):
                return value + self.text
        return Inner
    return run()


def rebound(word):
    def run():
        class Inner:
            text = word
            later = lambda self: word
        return Inner
    first = run()
    word = word + "!"
    second = run()
    return first.text, second.text, first().later()


def written():
    count = 0

    def run():
        nonlocal count
        count += 1

        class Inner:
            seen = count
        return Inner
    return run().seen, run().seen, count


def deep(word):
    def middle():
        def run():
            class Outer:
                own = "own"

                class Inner:
                    text = word

                    def get(self):
                        return word
                names = [word + str(i) for i in range(2)]
            return Outer
        return run()
    return middle()


def header(base, mark):
    def run():
        class Inner(base):
            pass

        @mark
        class Marked:
            pass
        return Inner, Marked
    return run()


Inner = reads("hi")
print(Inner.text, Inner.size, Inner().get(), Inner().again())
print(rebound("a"))
print(written())
Outer = deep("d")
print(Outer.Inner.text, Outer.Inner().get(), Outer.names, Outer.own)
print([c.__name__ for c in header(dict, lambda cls: cls)[0].__mro__])
''',
    "names_the_class_binds": r'''
# a name the class binds too is the class's only in the class scope
x = "module"


def outer(x):
    def run():
        class C:
            x = "class"
            seen = x
            in_lambda = lambda self: x
            in_list = [x for _ in range(1)]

            def method(self):
                return x
        return C
    return run()


def outer2(x):
    def run():
        class C:
            before = x
            if before:
                x = before + "2"
            after = x
        return C
    return run()


C = outer("function")
print(C.seen, C().in_lambda(), C.in_list, C().method())
try:
    print(outer2("function").after)
except Exception as error:
    print(type(error).__name__, error)


class Method:
    def make(self, word):
        def run():
            class Local:
                owner = self
                text = word

                def get(self):
                    return word, self.owner.name
            return Local
        return run()

    name = "method"


L = Method().make("w")
print(L.text, L().get())
''',
    "nested_lambdas": r'''
# a lambda reads the variable itself, also from inside a class or a function
def one(word):
    class Inner:
        later = lambda self: word
    word = word + "!"
    return Inner().later()


def two(word):
    def run():
        return lambda: word
    f = run()
    word = word + "!"
    return f()


def three(word):
    def run():
        def again():
            return [lambda: word]
        return again()
    f = run()
    word = word + "!"
    return f[0]()


def four(word):
    def run():
        class Inner:
            def later(self):
                return word
            names = [word for _ in range(1)]
        return Inner
    f = run()
    word = word + "!"
    return f().later(), f.names


def loops():
    out = []

    def make():
        return lambda: item
    for item in range(3):
        out.append(make())
    return [f() for f in out]


def hidden(x):
    class C:
        x = "class"
        seen = x
        in_lambda = lambda self, y=x: (x, y)
        in_list = [(x, y) for y in (x, x)]
        in_gen = tuple(x + str(i) for i in range(2))
        nested = [[x for _ in range(1)] for _ in range(1)]

        def method(self):
            return x
    x = x + "!"
    return C


print(one("a"), two("a"), three("a"), four("a"), loops())
C = hidden("f")
print(C.seen, C().in_lambda(), C.in_list, C.in_gen, C.nested, C().method())
''',
    "compound_class_body": r'''
def build(word):
    class Inner:
        text = word
        if word:
            other = word * 2
    return Inner


class Plain:
    pass


def outer(flag, word):
    def run(cls):
        class Inner:
            text = word

            def get(self):
                return word
        return Inner
    return run(Plain)


print(build("hi").text, build("hi").other)
print(outer(True, "hi").text, outer(True, "hi")().get())
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_enclosing_variables_match_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    _run_both(tmp_path, _write(tmp_path, "same", PROGRAMS[name], ""), threaded_pcc_runtime_archive)
