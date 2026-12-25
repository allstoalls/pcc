import sys
module = type(sys)
print(module("a.b"), module("a.b", "text").__doc__)
for arguments in ((), (3,), (None,), ("a", "b", "c")):
    try:
        print(module(*arguments))
    except TypeError as error:
        print(error)
print(sorted(vars(module("x"))))
