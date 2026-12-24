"""A module that deletes classes it made."""
__all__ = ["Kept", "Child", "make"]


class Gone:
    """Copied into Kept."""
    limit = 3

    def __init__(self, n): self.n = n
    def copy(self): return type(self)(self.n)


def helper(): return "helper"


class Base:
    def hello(self): return "hello " + type(self).__name__


class Child(Base): pass


Kept = Gone
number = 5
early = Base()


def make(): return Child().hello(), helper_name()


def helper_name(): return "Base" in globals(), "Gone" in globals()


del Gone, helper, number, Base
