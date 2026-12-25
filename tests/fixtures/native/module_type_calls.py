import sys
module = type(sys)
print(module("a.b"), module("a.b", "text").__doc__)
for arguments in ((), ("a",), (3,), (None,), ("a", "b"), ("a", "b", "c")):
    for named in ({}, {"name": "x"}, {"doc": "d"}, {"name": "x", "doc": "d"}, {"other": 1}, {"name": 4}):
        try:
            made = module(*arguments, **named)
            print(made.__name__, made.__doc__)
        except TypeError as error:
            print(error)
print(sorted(vars(module("x"))))
import types, inspect
print(inspect.signature(types.ModuleType), types.ModuleType("a", doc="b").__doc__)
