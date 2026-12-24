"""ctypes: simple types, structures, unions, arrays, pointers, calls, callbacks, buffers, errors."""
import copy, ctypes, ctypes.util, ctypes.wintypes, gc, os, sys, threading
from ctypes import *


def r(f, *a, **k):
    try: print(repr(f(*a, **k)))
    except Exception as e: print(type(e).__name__, e)


simple = (c_bool, c_char, c_wchar, c_byte, c_ubyte, c_short, c_ushort, c_int, c_uint, c_long, c_ulong, c_longlong, c_ulonglong, c_size_t, c_ssize_t, c_float, c_double, c_longdouble, c_char_p, c_wchar_p, c_void_p, py_object, c_int8, c_uint16, c_int32, c_uint64, c_time_t)
print([(t.__name__, t._type_, t.__mro__[1].__name__) for t in simple if t is not c_longdouble], [alignment(t) == sizeof(t) for t in simple])
for t in simple[:21]: print(t.__name__ if t is not c_longdouble else "", t().value, t() if t is not c_longdouble else "", bool(t()), memoryview(t()).format[1:] if t is not c_longdouble else "")
print(c_int(1 << 40), c_uint(-1), c_byte(200), c_ubyte(-1), c_short(40000), c_ulonglong(-1), c_longlong(1 << 63), c_int(True), c_float(0.1), c_double(3), c_char(65), c_char(b"b"), c_char(bytearray(b"c")), c_wchar("é"), c_bool([]), c_bool("x"), c_void_p(-1).value == 2 ** 64 - 1, c_void_p(0), c_char_p(b"a\0b").value, c_wchar_p("aé").value, py_object([1]), c_float(1e60))
for t, v in ((c_int, "a"), (c_int, 1.5), (c_int, None), (c_float, "a"), (c_double, 10 ** 400), (c_char, b"ab"), (c_char, 256), (c_char, "a"), (c_wchar, "ab"), (c_wchar, b"a"), (c_char_p, "a"), (c_wchar_p, b"a"), (c_void_p, "a"), (c_void_p, 1.5)): r(t, v)
i = c_int(5); i.value = 7; print(i.value, i._objects, i._b_base_, i._b_needsfree_, i.__dict__); s = c_char_p(b"text"); print(s._objects, s.value); s.value = None; print(s, bool(s)); r(setattr, i, "value", "x"); r(delattr, i, "value"); r(hash, i); r(c_int, 1, 2); r(c_int.from_address, "a"); print(c_int.from_address(addressof(i)).value)


class Whole(c_int): pass


w = Whole(3); print(w.value, repr(w).startswith("<Whole object at 0x"), c_int(4).__ctypes_from_outparam__(), type(w.__ctypes_from_outparam__()).__name__)
# structures
class Point(Structure): _fields_ = [("x", c_int), ("y", c_int)]
class Named(Structure): _fields_ = [("p", Point), ("name", c_char * 6), ("wide", c_wchar * 3), ("next", POINTER(Point)), ("text", c_char_p), ("d", c_double), ("n", c_short * 3)]
class Bits(Structure): _fields_ = [("a", c_int, 3), ("b", c_uint, 5), ("c", c_int, 24), ("d", c_longlong, 40), ("e", c_ubyte, 2)]
class Mixed(Union): _fields_ = [("i", c_uint), ("f", c_float), ("b", c_ubyte * 4)]
class Holder(Structure): _anonymous_ = ["u", "p"]; _fields_ = [("kind", c_int), ("u", Mixed), ("p", Point)]
class Packed(Structure): _pack_ = 1; _layout_ = "ms"; _fields_ = [("c", c_char), ("d", c_double), ("s", c_short)]
class Aligned(Structure): _align_ = 32; _fields_ = [("c", c_char)]
class Child(Point): _fields_ = [("z", c_int)]
class Big(BigEndianStructure): _fields_ = [("a", c_int), ("b", c_short), ("c", c_float), ("d", c_double), ("e", c_ushort, 4), ("f", c_ushort, 12)]
class Little(LittleEndianStructure): _fields_ = [("a", c_int)]
class BigUnion(BigEndianUnion): _fields_ = [("a", c_uint), ("b", c_ubyte * 4)]
for t in (Point, Named, Bits, Mixed, Holder, Packed, Aligned, Child, Big, Little, BigUnion): print(t.__name__, sizeof(t), alignment(t), memoryview(t()).format, [repr(getattr(t, f[0])) for f in t._fields_])
p = Point(1, 2); print(p.x, p.y, bytes(p), Point(y=5).y, Point(1).y, p._objects); r(Point, 1, 2, 3); r(Point, 1, x=2); r(Point, "a"); r(getattr, p, "z"); p.extra = [1]; print(p.__dict__, p.x)
n = Named(p, b"abc", "é", pointer(p), b"tail", 2.5, (c_short * 3)(1, 2, 3)); print(n.p.x, n.name, n.wide, n.next.contents.y, n.text, n.d, n.n[:], n.p._b_base_ is n, n.p._b_needsfree_, sorted(n._objects)); n.p.x = 50; print(p.x, n.p.x); n.p = (7, 8); print(n.p.x, n.p.y); n.name = b"abcdef"; print(n.name); r(setattr, n, "name", b"too long!"); r(setattr, n, "name", "text"); r(setattr, n, "wide", "long"); r(setattr, n, "p", 5); r(setattr, n, "p", (1, 2, 3)); r(setattr, n, "d", "a"); r(delattr, n, "d"); n.next = None; print(bool(n.next)); r(lambda: n.next.contents); r(lambda: n.next[0])
b = Bits(3, 31, -5, 1 << 39, 7); print(b.a, b.b, b.c, b.d, b.e, bytes(b).hex()); b.a = 4; b.c = 0; print(b.a, b.b, b.c); f = Bits.b; print(f.name, f.type.__name__, f.offset, f.byte_offset, f.byte_size, f.bit_size, f.bit_offset, f.size, f.is_bitfield, f.is_anonymous, type(f).__name__, type(f).__module__)
m = Mixed(f=1.0); print(hex(m.i), list(m.b)); h = Holder(1); h.i = 0x40000000; h.x, h.y = 5, 6; print(h.f, h.u.i == h.i, h.p.x, h.p.y, Holder.x, Holder.u.is_anonymous); c = Child(1, 2, 3); print(c.x, c.y, c.z, Child(1, z=9).z, isinstance(c, Point), Child._fields_)
g = Big(1, 2, 0.5, 1.5, 3, 4); print(bytes(g).hex(), g.a, g.b, g.c, g.d, g.e, g.f, BigUnion(0x01020304).b[:], c_int.__ctype_be__(1), bytes(c_int.__ctype_be__(1)), c_int.__ctype_le__ is c_int)
class Later(Structure): pass
r(Later._fields_ if hasattr(Later, "_fields_") else str, "no fields"); Later._fields_ = [("me", POINTER(Later)), ("v", c_int)]; q = Later(None, 4); q.me = pointer(q); print(q.me.contents.me[0].v, sizeof(Later)); r(setattr, Later, "_fields_", [])
for fields in ([("a", 5)], [("a",)], [("a", c_int, 40)], [("a", c_float, 3)], [(5, c_int)], 5, [("a", c_int, 0)]): r(lambda: type(Structure)("T", (Structure,), {"_fields_": fields}))
r(lambda: type(Structure)("T", (Structure,), {"_anonymous_": ["b"], "_fields_": [("a", c_int)]})); r(lambda: type(c_int)("T", (ctypes._SimpleCData,), {})); r(lambda: type(c_int)("T", (ctypes._SimpleCData,), {"_type_": "k"})); r(lambda: type(c_int)("T", (ctypes._SimpleCData,), {"_type_": 5})); r(lambda: type(Array)("T", (Array,), {"_type_": c_int})); r(lambda: type(Array)("T", (Array,), {"_length_": -1, "_type_": c_int})); r(lambda: type(Array)("T", (Array,), {"_length_": 1, "_type_": int})); r(Structure); r(Array)
# arrays
A = c_int * 4; print(A.__name__, A._length_, A._type_, A is c_int * 4, 4 * c_int is A, sizeof(A), (c_int * 2 * 3).__name__, sizeof(c_int * 0)); a = A(1, 2, 3); print(a[0], a[-1], a[:], a[1:3], a[::-1], a[::2], len(a), list(a), 2 in a); a[-1] = 9; a[0:2] = [7, 8]; a[::3] = (1, 5); print(a[:]); r(A, 1, 2, 3, 4, 5); r(lambda: a[4]); r(lambda: a[-5]); r(lambda: a["a"]); r(lambda: a[1 << 70]); r(a.__setitem__, slice(0, 2), [1]); r(a.__setitem__, 0, "a"); r(a.__setitem__, 9, 1); r(a.__delitem__, 0); r(lambda: c_int * -1); r(lambda: c_int * "a"); r(lambda: c_int * (1 << 70))
t = (c_char * 5)(*b"ab"); print(t.value, t.raw, t[:], t[0], t[1:4], t[::2]); t.value = b"12345"; print(t.value, t.raw); r(setattr, t, "value", b"123456"); r(setattr, t, "value", "a"); t.raw = b"zz"; print(t.raw); r(setattr, t, "raw", b"123456"); u = (c_wchar * 4)("a", "é"); print(u.value, u[:2], u[::2]); u.value = "wxyz"; print(u.value); r(setattr, u, "value", "wxyzt"); r(setattr, u, "value", b"a"); d = (c_int * 2 * 2)((1, 2), (3, 4)); print([x[:] for x in d], memoryview(d).shape, memoryview(d).format, memoryview(d).itemsize, memoryview(d).nbytes); pp = (Point * 2)((1, 2), Point(3, 4)); print([(x.x, x.y) for x in pp], memoryview(pp).itemsize, memoryview(pp).ndim)
print(create_string_buffer(b"ab").raw, create_string_buffer(3).raw, create_string_buffer(b"ab", 5).raw, create_unicode_buffer("aé").value, len(create_unicode_buffer(4))); r(create_string_buffer, "a"); r(create_string_buffer, b"abc", 2); r(create_unicode_buffer, 1.5)
# pointers
x = c_int(42); k = pointer(x); print(k.contents, k[0], k.contents is k.contents, POINTER(c_int) is type(k), type(k).__name__, k._type_, bool(k), bool(POINTER(c_int)()), sorted(k._objects), c_int.__pointer_type__ is type(k)); k[0] = 43; print(x.value); k.contents = c_int(1); print(x.value, k[0]); r(setattr, k, "contents", 5); r(delattr, k, "contents"); print(POINTER(c_int)(c_long(5))[0]); r(POINTER(c_int), 1, 2); r(ctypes._Pointer)
aa = A(10, 20, 30, 40); k = cast(aa, POINTER(c_int)); print(k[2], k[1:3], k[3:0:-1], k[:2], k[1:0]); r(lambda: k[1:]); r(lambda: k[::-1]); r(lambda: k[:3:0]); r(lambda: k["a"]); r(len, k); r(k.__delitem__, 0); print(cast(b"chars", POINTER(c_char))[1:4], cast(create_unicode_buffer("wide"), POINTER(c_wchar))[:4], cast(k, c_void_p).value == addressof(aa), cast(c_char_p(b"q"), c_void_p).value is not None, cast(0, c_void_p).value, cast(None, POINTER(c_int)) is not None); r(cast, aa, c_int); r(cast, aa, 5); r(cast, 1.5, c_void_p); print(POINTER(None) is c_void_p, POINTER(POINTER(c_int)).__name__, byref(x)._obj is x, repr(byref(x)).startswith("<cparam 'P' (0x")); r(byref, 5); r(addressof, 5); r(sizeof, 5); r(alignment, 5); r(POINTER, 5); r(pointer, 5)
# parameters
for t, v in ((c_int, 5), (c_byte, 300), (c_char, b"a"), (c_char, b"'"), (c_short, -3), (c_long, 7), (c_ulonglong, 9), (c_float, 1.5), (c_double, 2.5), (c_char_p, None), (c_int, "x"), (c_char_p, 5), (c_wchar_p, 5), (c_void_p, 1.5), (POINTER(c_int), None), (POINTER(c_int), 5), (POINTER(c_int), c_long(3)), (Point, 5), (A, 5), (POINTER(c_int), byref(c_double()))): r(t.from_param, v)
class Carries:
    def __init__(self, v): self._as_parameter_ = v
print(c_int.from_param(Carries(4)), c_char_p.from_param(Carries(None)), Point.from_param(Carries(p)) is p)
# functions
libc = CDLL(None); print(libc.abs(-7), libc.strlen(b"four"), libc["strlen"](c_char_p(b"five5")), libc.strlen is libc.strlen, libc["strlen"] is libc["strlen"], libc.strlen.__name__, libc.strlen.restype, libc.strlen.argtypes, libc.strlen.errcheck, repr(libc).startswith("<CDLL 'None', handle ")); r(lambda: libc.no_such_function_here); r(CDLL, "/no/such/library.so"); r(lambda: libc.abs("a", 1.5)); r(lambda: libc.abs(object())); r(lambda: libc.abs(1 << 70))
libc.strtod.restype = c_double; libc.strtod.argtypes = [c_char_p, POINTER(c_char_p)]; end = c_char_p(); print(libc.strtod(b"2.5 rest", byref(end)), end.value, libc.strtod(b"1e3", None)); r(libc.strtod, b"1"); r(libc.strtod, 5, None); r(libc.strtod, b"1", 5); r(setattr, libc.strtod, "argtypes", 5); r(setattr, libc.strtod, "argtypes", [int]); r(setattr, libc.strtod, "restype", 5); r(setattr, libc.strtod, "errcheck", 5); print(libc.strtod.argtypes)
for name, kinds in (("fabs", (c_double, c_double)), ("fabsf", (c_float, c_float)), ("llabs", (c_longlong, c_longlong)), ("toupper", (c_char, c_int))): f = libc[name]; f.restype, f.argtypes = kinds[0], kinds[1:]; print(name, f(-65 if name != "toupper" else 97))
text = create_string_buffer(64); libc.snprintf.argtypes = [c_char_p, c_size_t, c_char_p]; print(libc.snprintf(text, 64, b"%d %s %.2f %c %lld", 5, b"str", c_double(1.25), 65, c_longlong(1 << 40)), text.value); libc.strchr.restype = c_char_p; print(libc.strchr(b"abcdef", ord("d")), libc.strchr(b"abc", ord("z"))); libc.strchr.restype = lambda v: ("called", type(v).__name__); print(libc.strchr(b"a", 98)); libc.getpid.restype = None; print(libc.getpid()); del libc.getpid.restype; print(libc.getpid() == os.getpid())
class Div(Structure): _fields_ = [("quot", c_int), ("rem", c_int)]
class LDiv(Structure): _fields_ = [("quot", c_long), ("rem", c_long)]
libc.div.restype = Div; v = libc.div(17, 5); print(v.quot, v.rem); libc.ldiv.restype = LDiv; libc.ldiv.argtypes = c_long, c_long; v = libc.ldiv(-17, 5); print(v.quot, v.rem)
def check(result, function, args): return result, function.__name__, args
libc.labs.errcheck = check; print(libc.labs(-3)); libc.labs.errcheck = lambda result, function, args: args; print(libc.labs(-3)); del libc.labs.errcheck
proto = CFUNCTYPE(c_int, c_char_p); fn = proto(("strlen", libc), ((1, "text", b"default"),)); print(fn(), fn(b"ab"), fn(text=b"abc")); r(fn, b"a", b"b"); r(lambda: type(proto(("strlen", libc), ((9,),))).__name__); r(proto, ("strlen", libc), ()); r(proto, ("no_function", libc)); out = CFUNCTYPE(c_double, c_char_p, POINTER(c_char_p))(("strtod", libc), ((1, "s"), (2, "end"))); print(out(b"7.5z")); r(out)
# errno
errno_lib = CDLL(None, use_errno=True); set_errno(5); print(get_errno(), errno_lib.close(-1), get_errno(), set_errno(0), get_errno()); r(set_errno, "a"); r(set_errno, 1 << 40); print([None for i in range(3)])
# callbacks
compare = CFUNCTYPE(c_int, POINTER(c_int), POINTER(c_int)); order = compare(lambda a, b: a[0] - b[0]); v = (c_int * 6)(5, 2, 9, -1, 7, 0); libc.qsort(v, len(v), sizeof(c_int), order); print(v[:], order(pointer(c_int(5)), pointer(c_int(3))), bool(order), compare is CFUNCTYPE(c_int, POINTER(c_int), POINTER(c_int)))
for res, args, function, given in ((c_double, (c_double, c_int), lambda a, b: a * b, (1.5, 4)), (c_byte, (c_byte,), lambda a: a, (-5,)), (c_ulonglong, (c_ulonglong,), lambda a: a, ((1 << 64) - 1,)), (c_float, (c_float, c_float), lambda a, b: a / b, (1.0, 4.0)), (py_object, (py_object,), lambda a: (a, 1), (["x"],)), (None, (c_int,), lambda a: print("in", a), (3,)), (c_char_p, (c_char_p,), lambda a: None, (b"z",)), (c_int, (Point,), lambda p: p.x + p.y, (Point(3, 4),)), (c_bool, (c_wchar_p,), lambda a: a == "é", ("é",)), (c_int, tuple([c_int] * 12), lambda *a: sum(a), tuple(range(12))), (c_double, tuple([c_double] * 10), lambda *a: sum(a), tuple(range(10)))): print(CFUNCTYPE(res, *args)(function)(*given))
hook, sys.unraisablehook = sys.unraisablehook, lambda u: print("unraisable", type(u.exc_value).__name__, u.exc_value, u.err_msg[:u.err_msg.index("<")], u.object)
print(CFUNCTYPE(c_int)(lambda: 1 / 0)(), CFUNCTYPE(c_int)(lambda: "text")()); sys.unraisablehook = hook; r(CFUNCTYPE(c_int), 1.5); r(CFUNCTYPE(Point), lambda: 1); r(lambda: CFUNCTYPE(c_int, int)); r(CFUNCTYPE, c_int, nothing=1); r(ctypes._CFuncPtr)
def deep(n): return n if not n else 1 + again(n - 1)
again = CFUNCTYPE(c_int, c_int)(deep); print(again(20)); gathered = []


def work():
    for i in range(200): v = (c_int * 5)(4, 2, 5, 1, 3); libc.qsort(v, 5, 4, order); gathered.append(v[:] == [1, 2, 3, 4, 5]); [bytes(50) for j in range(5)]


threads = [threading.Thread(target=work) for i in range(3)]; [t.start() for t in threads]; [gc.collect() for i in range(3)]; [t.join() for t in threads]; print(len(gathered), all(gathered))
# memory
buf = create_string_buffer(b"0123456789"); print(memmove(byref(buf, 2), b"ab", 2) == addressof(buf) + 2, buf.value, memset(buf, 65, 3) == addressof(buf), buf.value, string_at(buf), string_at(buf, 4), string_at(addressof(buf) + 3), wstring_at("wide text", 4), wstring_at("wide")); view = memoryview_at(buf, 4); view[0] = 66; print(buf.raw[:5], view.readonly, memoryview_at(buf, 3, readonly=True).readonly, bytes(view)); r(memoryview_at, buf, -1); resize(buf, 20); print(sizeof(buf), len(buf), buf.raw); r(resize, buf, 5); r(resize, 5, 5); r(resize, n.p, 100)
data = bytearray(b"\1\0\0\0\2\0\0\0"); o = Point.from_buffer(data); print(o.x, o.y); o.x = 7; print(data, type(o._objects).__name__, len(o._objects)); r(data.append, 1); del o; gc.collect(); print(Point.from_buffer_copy(b"\3\0\0\0\4\0\0\0").y, c_int.from_buffer(bytearray(8), 4).value, c_int.from_buffer_copy(b"\0" * 4 + b"\5\0\0\0", 4)); r(Point.from_buffer, b"12345678"); r(Point.from_buffer, bytearray(4)); r(Point.from_buffer_copy, b"123"); r(Point.from_buffer, bytearray(8), -1); r(Point.from_buffer_copy, 5); mv = memoryview(aa); mv[1] if mv.format in "i" else r(lambda: mv[1]); print(mv.cast("B").cast("i")[1], mv.shape, mv.strides, mv.readonly, mv.tobytes() == bytes(aa), mv == memoryview(A(10, 20, 30, 40)), mv == memoryview(A())); print(bytes(c_int(258)), bytearray(Point(1, 2)))
print(c_int.in_dll(libc, "optind").value); r(c_int.in_dll, libc, "no_such_symbol"); r(c_int.in_dll, 5, "a")
print(ctypes._ctypes.buffer_info(A) if hasattr(ctypes, "_ctypes") else None, copy.copy(Point(5, 6)).y, copy.deepcopy(aa)[:], copy.copy(c_int(8))); r(copy.copy, c_char_p(b"a")); r(copy.copy, pointer(x))
print(util.find_library("c") is not None, util.find_library("no such library"), wintypes.DWORD.__name__, sizeof(wintypes.MSG), wintypes.RECT(1, 2, 3, 4).bottom, wintypes.VARIANT_BOOL(True), wintypes.VARIANT_BOOL()); print(ARRAY(c_int, 3) is c_int * 3, c_voidp is c_void_p, c_buffer is create_string_buffer, Structure.__doc__, Array[int], isinstance(cdll, LibraryLoader), cdll.LoadLibrary(None).abs(-2), DEFAULT_MODE == RTLD_LOCAL, SIZEOF_TIME_T)
