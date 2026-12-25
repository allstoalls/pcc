"""Which values ``__bases__`` takes, and the errors for the others."""


def tell(label, f):
    try:
        r = f()
    except BaseException as e:
        print(label, type(e).__name__, e)
    else:
        print(label, "ok", r)

def assign(c, b):
    c.__bases__ = b
    return [k.__name__ for k in c.__mro__], c.__base__.__name__

class A: pass
class B: pass
class C(A): pass
class Plain: pass
class S1: __slots__ = ("x",)
class S2: __slots__ = ("x",)
class S3: __slots__ = ("y",)
class S0: __slots__ = ()
class S12: __slots__ = ("x", "y")
class S21: __slots__ = ("y", "x")
class T1(S1): pass
class T2(S1): __slots__ = ()
class T3(S1): __slots__ = ("z",)
class T4(S0): __slots__ = ()
class T12(S12): __slots__ = ()
class DS: __slots__ = ("__dict__",)
class WS: __slots__ = ("__weakref__",)
class DWS: __slots__ = ("__dict__", "__weakref__")
class I(int): pass
class I2(int): pass
class J(I): pass
class L(list): pass
class L2(list): pass
class M(L): pass
class E1(Exception): pass
class E2(ValueError): pass
class E3(OSError): pass
class F(E1): pass
class D1(dict): pass
class D2(dict): pass
class DD(D1): pass
class TT(tuple): pass
class TU(TT): pass
class TV(tuple): pass
class Sub(C): pass
class Meta(type): pass
class Mt(metaclass=Meta): pass
class Final(A):
    pass

tell("object", lambda: assign(C, (object,)))
tell("plain", lambda: assign(Plain, (A,)))
tell("plain-object", lambda: assign(Plain, (object,)))
tell("s0-A", lambda: assign(S0, (A,)))
tell("t4-A", lambda: assign(T4, (A,)))
tell("t4-S0", lambda: assign(T4, (S0,)))
tell("t4-object", lambda: assign(T4, (object,)))
tell("B", lambda: assign(C, (B,)))
tell("Sub", lambda: ([k.__name__ for k in Sub.__mro__]))
tell("AB", lambda: assign(C, (A, B)))
tell("BA", lambda: assign(C, (B, A)))
tell("dup", lambda: assign(C, (A, A)))
tell("empty", lambda: assign(C, ()))
tell("list", lambda: assign(C, [A]))
tell("None", lambda: assign(C, None))
tell("class", lambda: assign(C, A))
tell("item", lambda: assign(C, (A, 3)))
tell("itemstr", lambda: assign(C, ("x",)))
tell("cycle self", lambda: assign(C, (C,)))
tell("cycle sub", lambda: assign(C, (Sub,)))
tell("cycle A", lambda: assign(A, (C,)))
tell("del", lambda: delattr(C, "__bases__"))
tell("int", lambda: assign(int, (A,)))
tell("int2", lambda: assign(int, 3))
tell("delint", lambda: delattr(int, "__bases__"))
tell("C int", lambda: assign(C, (int,)))
tell("C bool", lambda: assign(C, (bool,)))
tell("C list", lambda: assign(C, (list,)))
tell("C dict", lambda: assign(C, (dict,)))
tell("C str", lambda: assign(C, (str,)))
tell("C type", lambda: assign(C, (type,)))
tell("C Exc", lambda: assign(C, (Exception,)))
tell("C I", lambda: assign(C, (I,)))
tell("C L", lambda: assign(C, (L,)))
tell("C (A,int)", lambda: assign(C, (A, int)))
tell("C (int,str)", lambda: assign(C, (int, str)))
tell("C mro", lambda: assign(C, (object, A)))
tell("C func", lambda: assign(C, (type(tell),)))
tell("C S1", lambda: assign(C, (S1,)))
tell("C S0", lambda: assign(C, (S0,)))
tell("C S0,A", lambda: assign(C, (S0, A)))
tell("C S1,A", lambda: assign(C, (S1, A)))
tell("C DS", lambda: assign(C, (DS,)))
tell("C DWS", lambda: assign(C, (DWS,)))
tell("C WS", lambda: assign(C, (WS,)))
tell("back", lambda: assign(C, (A,)))
tell("T1 S2", lambda: assign(T1, (S2,)))
tell("T1 S3", lambda: assign(T1, (S3,)))
tell("T1 A", lambda: assign(T1, (A,)))
tell("T1 object", lambda: assign(T1, (object,)))
tell("T2 S2", lambda: assign(T2, (S2,)))
tell("T2 S3", lambda: assign(T2, (S3,)))
tell("T3 S2", lambda: assign(T3, (S2,)))
tell("T3 S0", lambda: assign(T3, (S0,)))
tell("T12 S21", lambda: assign(T12, (S21,)))
tell("J I2", lambda: assign(J, (I2,)))
tell("J int", lambda: assign(J, (int,)))
tell("J A", lambda: assign(J, (A,)))
tell("I bool", lambda: assign(I, (bool,)))
tell("M L2", lambda: assign(M, (L2,)))
tell("M list", lambda: assign(M, (list,)))
tell("F E2", lambda: assign(F, (E2,)))
tell("F E3", lambda: assign(F, (E3,)))
tell("F Exc", lambda: assign(F, (Exception,)))
tell("E1 VE", lambda: assign(E1, (ValueError,)))
tell("E1 OSE", lambda: assign(E1, (OSError,)))
tell("DD D2", lambda: assign(DD, (D2,)))
tell("DD dict", lambda: assign(DD, (dict,)))
tell("TU TV", lambda: assign(TU, (TV,)))
tell("C Mt", lambda: (assign(C, (Mt,)), type(C).__name__))
tell("subs", lambda: ([k.__name__ for k in A.__subclasses__()], [k.__name__ for k in B.__subclasses__()], [k.__name__ for k in Mt.__subclasses__()]))
tell("type.__dict__", lambda: type.__dict__["__bases__"])
tell("setattr", lambda: (setattr(C, "__bases__", (A,)), C.__bases__))
tell("type.__setattr__", lambda: (type.__setattr__(C, "__bases__", (B,)), C.__bases__))
tell("desc set", lambda: (type.__dict__["__bases__"].__set__(C, (A,)), C.__bases__))
tell("ann", lambda: "__bases__" in C.__dict__)
tell("base", lambda: setattr(C, "__base__", A))
tell("mro", lambda: setattr(C, "__mro__", (A,)))
tell("sub dup", lambda: assign(C, (A, B, A)))


# The attributes of a class that nobody sets or deletes.
for name in ("__base__", "__basicsize__", "__dictoffset__", "__flags__", "__itemsize__", "__weakrefoffset__", "__dict__",
             "__mro__", "__text_signature__"):
    tell("set " + name, lambda: setattr(C, name, 1))
    tell("delete " + name, lambda: delattr(C, name))
for name in ("__bases__", "__doc__", "__module__", "__name__", "__qualname__", "__type_params__"):
    tell("delete " + name, lambda: delattr(C, name))
tell("missing", lambda: delattr(C, "__missing__"))


# Bases that no order suits: the error names what is left to order.
class X(A, B): pass
class Y(B, A): pass
class Z(X): pass
class Last(Z): pass
tell("order", lambda: type("Both", (X, Y), {}))
tell("order", lambda: type("Both", (A, Z, Y), {}))
tell("order", lambda: assign(Last, (X, Y)))
tell("order", lambda: assign(Last, (object, Z)))
tell("order", lambda: Last.__mro__)
