"""A lambda whose body is a call without a result returns None."""
import functools


class A:
    def m(self):
        pass


f = lambda: print("printed")
print(f())
both = lambda: (print("a"), print("b"))
print(both())
call = lambda a: a.m()
append = lambda l: l.append(1)
update = lambda d: d.update(a=1)
store = lambda: setattr(A, "x", 1)
print(call(A()), append([]), update({}), store(), (lambda: A().m())())
print([print("y")], (print("t"),), {"a": print("d")}, print("q") or 5, print("q") is None)
print(functools.partial(print, "partial")(), list(map(lambda x: print(x), "xy")))
