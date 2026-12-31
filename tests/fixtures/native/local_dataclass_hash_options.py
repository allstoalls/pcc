"""The class that the ``__hash__`` of a dataclass in a function belongs to."""
import dataclasses
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Module:
    key: int
    note: int = field(default=0, hash=len("ab") < 1)


def make(flag, base=None):
    @dataclass(frozen=True)
    class Entry:
        key: int
        note: int = field(default=0, hash=flag)
        rest: tuple = field(default=(), hash=None)

    return Entry


def derived(flag):
    @dataclass(frozen=True)
    class Child(Module):
        more: int = field(default=1, hash=flag)

    @dataclasses.dataclass(unsafe_hash=True)
    class Plain(Module.__mro__[1] if flag is None else object):
        more: int = dataclasses.field(default=1, hash=flag)

        def doubled(self):
            return super().__hash__() == object.__hash__(self), __class__.__name__

    return Child, Plain


def same(cls, *pairs):
    return [hash(cls(*left)) == hash(cls(*right)) for left, right in pairs]


def yielding(flags):
    for flag in flags:
        @dataclass(frozen=True)
        class Step:
            key: int
            note: int = field(default=0, hash=flag)

        yield Step


class Holder:
    def build(self, flag):
        @dataclass(frozen=True)
        class Inner:
            key: int
            note: int = field(default=0, hash=flag)

        return Inner


print(same(Module, ((1, 1), (1, 2)), ((1,), (2,))))
for flag in (False, True, None, 0, 1):
    cls = make(flag is True)
    print(flag, same(cls, ((1, 1), (1, 2)), ((1,), (2,)), ((1, 1, (3,)), (1, 1, (4,)))))
    child, plain = derived(flag)
    print(flag, same(child, ((1, 1, 1), (1, 2, 1)), ((1, 1, 1), (1, 1, 2)), ((1,), (2,))))
    print(flag, same(plain, ((1,), (2,)), ((1,), (1,))))
classes = list(yielding([False, True, None]))
print([same(cls, ((1, 1), (1, 2)), ((1, 1), (2, 1))) for cls in classes])
built = [Holder().build(flag) for flag in (True, False)]
print([same(cls, ((1, 1), (1, 2)), ((1, 1), (2, 1))) for cls in built])
print(len({make(True)(1, 2), make(True)(1, 2)}), len({built[1](1, 2), built[1](1, 2)}))
print([(f.name, f.hash) for cls in built for f in dataclasses.fields(cls)])


def later(flag):
    @dataclass(frozen=True)
    class Base:
        key: int
        note: int = field(default=0, hash=flag)

    @dataclass(frozen=True)
    class Middle(Base):
        note: int = field(default=5, hash=not flag)

    return Base, Middle


for flag in (True, False):
    base, middle = later(flag)
    print(same(base, ((1, 1), (1, 2))), same(middle, ((1, 1), (1, 2))),
          base.__hash__(middle(1, 1)) == base.__hash__(middle(1, 2)), middle.__qualname__)
