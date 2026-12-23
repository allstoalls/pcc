"""A module that cannot be found is named by its ModuleNotFoundError."""
import json


def show(action):
    try:
        action()
    except ImportError as error:
        print(type(error).__name__, error, error.name, error.path, error.args)


def statement():
    import pcc_test_missing


def from_statement():
    from pcc_test_missing.child import value


def literal():
    __import__("pcc_test_missing")


def literal_child():
    __import__("pcc_test_missing.child")


def dynamic(name, fromlist=()):
    return lambda: __import__(name, None, None, fromlist, 0)


show(statement)
show(from_statement)
show(literal)
show(literal_child)
for missing in ("pcc_test_missing", "pcc_test_missing.child", "__main__.child", "__main__.child.leaf"):
    show(dynamic(missing))
    show(dynamic(missing, ("value",)))
print(dynamic("json")() is json)
