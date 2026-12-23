"""The builtins module as an object: its names and their identity."""
import builtins

for name in ("ArithmeticError", "BaseException", "DeprecationWarning", "Ellipsis", "ImportError", "KeyboardInterrupt",
             "ModuleNotFoundError", "NotImplemented", "UnicodeDecodeError", "UserWarning", "ValueError", "__debug__",
             "bool", "bytes", "dict", "int", "len", "list", "object", "sorted", "str", "tuple", "type"):
    value = getattr(builtins, name)
    print(name, type(value).__name__, value is vars(builtins)[name])
print(builtins.__name__, builtins.Ellipsis is Ellipsis, builtins.__debug__, builtins.ValueError is ValueError)
print(builtins.len([1, 2]), builtins.sorted([2, 1]), isinstance(builtins.ValueError("x"), Exception))
