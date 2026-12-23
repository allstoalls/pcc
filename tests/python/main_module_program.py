"""The running program is sys.modules["__main__"] under every spelling."""
import dataclasses
import inspect
import sys

FIRST = sys.modules["__main__"]


class Point:
    pass


@dataclasses.dataclass
class Row:
    name: "str"
    count: "int" = 3


VALUE = 1


def main():
    module = sys.modules.get("__main__")
    print(module is FIRST, "__main__" in sys.modules, [name for name in sys.modules if name == "__main__"])
    print(module.__name__, module.__doc__, module.Point is Point, module.VALUE, vars(module)["VALUE"])
    print(__import__("__main__") is module, __import__("__main__", fromlist=["Point"]).Point is Point)
    import __main__
    import __main__ as other
    from __main__ import Point as imported, VALUE as value
    print(__main__ is module, other is module, imported is Point, value)
    print(sys.modules[__name__] is module, sys.modules[Point.__module__].Point is Point)
    print(inspect.getmodule(Point) is module, inspect.getmodule(main) is module)
    print([field.name for field in dataclasses.fields(Row)])
    module.added = 7
    print(__main__.added, hasattr(module, "missing"))
    try:
        from __main__ import missing
    except ImportError as error:
        print(type(error).__name__, str(error).split(" (")[0])
    for name in ("main_missing", "__main__.child"):
        try:
            __import__(name, level=0)
        except ImportError as error:
            print(type(error).__name__, error, error.name)


main()
