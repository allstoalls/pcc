"""A function's bound signature is compared with it once; later bindings of
the same function give the same object to the program (pcc/proof/compared_once.py)."""

import subprocess
import sys

PROGRAM = '''
import inspect


class Base:
    def plain(self):
        return "plain"

    def mixed(self, first, /, second=2, *rest, third=3, **named):
        """The doc."""
        return first, second, rest, third, sorted(named.items())

    @classmethod
    def made(cls, value=5, *, twice=False):
        return cls.__name__, value * (2 if twice else 1)

    @staticmethod
    def apart(value, *, twice=False):
        return value * (2 if twice else 1)

    def __call__(self, value, *, up=1):
        return value + up


class Child(Base):
    def mixed(self, first, second="other", **named):
        return "child", super().mixed(first, second, **named)


class Slots:
    __slots__ = ("held",)

    def keep(self, held, *, back=False):
        self.held = held
        return held if back else None


def called(owner, name, *values, **named):
    method = getattr(owner, name)
    try:
        return method(*values, **named)
    except TypeError as error:
        return str(error)


def by_keyword(owner, value, table):
    return owner.mixed(value, second=1, extra=2), owner.mixed(value, **table)


for round in range(3):
    for owner in (Base(), Child()):
        method = owner.mixed
        print(method.__name__, method.__doc__, method.__self__ is owner, method.__func__ is type(owner).mixed)
        print(method == owner.mixed, method != type(owner)().mixed, hash(method) == hash(owner.mixed))
        print(inspect.signature(method), inspect.signature(owner.plain), inspect.signature(owner.made))
        print(method(1), method(1, 4), method(1, 4, six=6), called(owner, "mixed"))
        print(called(owner, "mixed", 1, 2, 3, 4, third=9), called(owner, "mixed", first=1), called(owner, "plain", 1))
        print(owner.made(), owner.made(3, twice=True), called(owner, "made", other=1), type(owner).made(value=7))
        print(owner.apart(2, twice=True), owner(4, up=6), called(owner, "__call__", 4, 5))
        print(by_keyword(owner, 8, {"third": 1}), by_keyword(owner, 8, {}))
    kept = Slots()
    print(kept.keep([1], back=True), kept.keep(held=[2]), kept.held)

methods = [Base().mixed for _ in range(200)]
print(len({method.__self__ for method in methods}), methods[7](0), methods[199](0, third=1))
Base.mixed = lambda self, value, **named: ("replaced", value, named)
print(Base().mixed(1, more=2), methods[7](0))
'''


def test_methods_bound_again_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "bound_again.py"
    source.write_text(PROGRAM)
    output = tmp_path / "bound_again"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    results = [subprocess.run(command, capture_output=True, text=True, timeout=60)
               for command in ([sys.executable, str(source)], [str(output)])]
    expected, actual = [(result.returncode, result.stdout, result.stderr) for result in results]
    assert expected[0] == 0, expected[2]
    assert actual == expected
