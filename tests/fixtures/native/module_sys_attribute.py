"""``import sys`` at the top of a module binds the name in its namespace."""
import shlex
import sys


def local():
    import sys as system
    return system.byteorder


print(globals()["sys"] is sys, eval("sys.byteorder") == local())
print(shlex.sys is sys, vars(shlex)["sys"] is sys, hasattr(shlex, "sys"))
print(eval("sys.maxsize", vars(shlex)) == sys.maxsize)
