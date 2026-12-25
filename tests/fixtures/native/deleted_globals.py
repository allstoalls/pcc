"""``del`` of a module global, also one that no statement binds."""
import os as q
class K: pass
def f(): return 1
def show(call):
    try: print(call())
    except NameError as e: print(type(e).__name__, e, e.name)
del K
show(lambda: K)
try: del K
except NameError as e: print(e, e.name)
del f
show(lambda: f)
try: del f
except NameError as e: print(e, e.name)
del q
show(lambda: q)
try: del q
except NameError as e: print(e, e.name)
try: del never
except NameError as e: print(e, e.name)
def g():
    global never2
    del never2
show(g)
def h():
    global never3
    globals()["never3"] = 5
    print(never3)
    del never3
    print("never3" in globals())
show(h)
class L: pass
def drop():
    global L
    del L
drop()
show(lambda: L)
show(drop)
try:
    del len
except NameError as e: print(e, e.name)
def gg():
    global len
    del len
show(gg)
print(len([1]))


# An import of sys that the module deletes.
import sys
import sys as system


def platform_of_deleted():
    return sys.platform


print(platform_of_deleted() == system.platform)
del sys
for action in (platform_of_deleted, lambda: exec("del sys", globals())):
    try:
        action()
    except NameError as error:
        print(error)
print("sys" in globals(), "system" in globals(), system.platform != "")
