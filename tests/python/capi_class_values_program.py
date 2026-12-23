import capi_class_values as m


class User:
    kind = float

    def give(self):
        return float


class Holder:
    pass


holder = Holder()
holder.kind = float


def give():
    return float


def numbers():
    yield float


Box = m.Box
box = Box(float, User, kind=int)
box(float, User, kind=int)
box.other = float
box.value = float
box.value = User
box == float
float == box
box != User
box[float]
box[float] = int
del box[User]
float in box
box | float
float | box
box |= int
box ** float
float ** box
pow(box, int, float)
box.method(float, User, kind=int)
box.one(float)
box.fast(float, User, kind=int)
for line in box.seen:
    print(line)
print(box.value is float, box.one(User) is User, box.one(int) is int, m.type_of(1.5) is float, m.type_of(holder) is Holder)


class Sub(Box):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)


print(Sub(float, a=User).seen, Box.__new__(Box, float).seen)
box.seen.clear()
Box.__call__(box, float)
box.__or__(float)
box.__eq__(int)
Box.__setitem__(box, int, float)
box.__contains__(User)
setattr(box, "x", int)
print(box.seen)
pair = (float, (int,))
for name, source, key in (
    ("PyTuple_GetItem", pair, None),
    ("PyTuple_GET_ITEM", pair, None),
    ("PyList_GetItem", [float], None),
    ("PyList_GetItemRef", [float], None),
    ("PyList_GET_ITEM", [float], None),
    ("PySequence_GetItem", [float], None),
    ("PySequence_GetItem", pair, None),
    ("PySequence_Fast_GET_ITEM", [float], None),
    ("PySequence_Fast_GET_ITEM", numbers(), None),
    ("PySequence_Fast_ITEMS", [float], None),
    ("PySequence_Fast_ITEMS", pair, None),
    ("PySequence_Tuple", [float], None),
    ("PyDict_GetItem", {"a": float}, "a"),
    ("PyDict_GetItemWithError", {"a": float}, "a"),
    ("PyDict_GetItemString", {"a": float}, "a"),
    ("PyDict_GetItemRef", {"a": float}, "a"),
    ("PyDict_GetItem", {float: int}, float),
    ("PyDict_Next", {float: int}, None),
    ("PyDict_Next", {User: User}, None),
    ("PyObject_GetItem", {"a": float}, "a"),
    ("PyObject_GetItem", {User: float}, User),
    ("PyObject_GetItem", pair, 0),
    ("PyMapping_GetItemString", {"a": float}, "a"),
    ("PyObject_GetAttr", holder, "kind"),
    ("PyObject_GetAttr", User, "kind"),
    ("PyObject_GetAttrString", User(), "kind"),
    ("PyObject_GetAttrString", User(), "__class__"),
    ("PyObject_GetOptionalAttr", holder, "kind"),
    ("PyObject_CallNoArgs", give, None),
    ("PyObject_CallObject", give, None),
    ("PyObject_CallFunctionObjArgs", give, None),
    ("PyObject_CallMethod", User(), "give"),
    ("PyObject_Vectorcall", give, None),
    ("PyObject_VectorcallMethod", User(), "give"),
    ("PyIter_Next", [float], None),
    ("PyIter_Next", numbers(), None),
    ("PyObject_Type", 1.5, None),
    ("PyObject_Type", User(), None),
    ("PyObject_Type", User, None),
    ("Py_TYPE", 1.5, None),
    ("Py_TYPE", User(), None),
    ("Py_TYPE", User, None),
    ("Py_TYPE", float, None),
    ("PyArg_ParseTuple", pair, None),
):
    try:
        print(name, m.take(name, source, key))
    except Exception as error:
        print(name, type(error).__name__, error)
stored = [float, User]
print(m.is_float_type(float), m.is_float_type(stored[0]), m.is_float_type(int))


class Mistake(ValueError):
    pass


def same(value):
    return value is float, value is User


def first(value):
    return value


def look(result, value):
    if isinstance(result, (tuple, list)):
        return type(result).__name__, len(result), result[0] is value, result[0] == value
    if isinstance(result, dict):
        return sorted(str(k is value or k == "k") for k in result), [v is value for v in result.values()], value in result
    if isinstance(result, (set, frozenset)):
        return "set", [v is value for v in result], value in result
    if result is value:
        return "same"
    if isinstance(result, Holder):
        return "attribute", result.kind is value
    return result


for name, target in (
    ("PyTuple_SetItem", None), ("PyTuple_SET_ITEM", None), ("PyTuple_Pack", None), ("Py_BuildValue", None),
    ("Py_BuildValue N", None), ("PyList_SET_ITEM", None), ("PyList_SetItem", None), ("PyList_Append", None),
    ("PyDict_SetItem", None), ("PyDict_SetItemString", None), 
    ("PyDict_Contains", {float: 1, User: 2}), ("PyDict_GetItem", {float: 1, User: 2}),
    ("PyDict_DelItem", {float: 1, User: 2, int: 3}), ("PySet_Add", None), ("PySet_Contains", {float, User}),
    ("PySequence_Contains", [float, User]), ("PySequence_Contains", (int,)), ("PyObject_SetAttrString", holder),
    ("PyObject_SetAttr", holder), ("PyObject_SetItem", {}), ("PyModule_AddObjectRef", None),
    ("PyObject_CallOneArg", same), ("PyObject_CallOneArg", first), ("PyObject_CallFunctionObjArgs", same),
    ("PyObject_CallFunction", same), ("PyObject_Vectorcall", same), ("PyObject_VectorcallDict", same),
    ("PyObject_Call", same), ("PyObject_CallMethodOneArg", []), ("PyObject_RichCompareBool", float),
    ("PyObject_RichCompareBool", User), ("PyObject_Str", None), ("PyObject_IsInstance", 1.5),
    ("PyObject_IsInstance", User()), ("PyObject_IsSubclass", object), ("PyObject_IsSubclass", float),
    ("PyCallable_Check", None), ("PyObject_GetAttrString", None), ("PyExceptionClass_Check", None),
    ("PyType_IsSubtype", float), ("PyType_IsSubtype", object), ("PyType_IsSubtype", User),
    ("PyType_GetName", None),
):
    for value in (float, User):
        try:
            print(name, value.__name__, look(m.give(name, value, target.copy() if isinstance(target, (dict, list)) else target), value))
        except Exception as error:
            print(name, value.__name__, type(error).__name__, error)
print(m.give("PyObject_Hash", float, None) == hash(float), m.give("PyObject_Hash", User, None) == hash(User))
print(m.give("PyObject_Repr", float, None), m.give("PyUnicode_FromFormat", int, None))
for name, target in (
    ("PyErr_SetString", None), ("PyErr_SetObject", 5), ("PyErr_SetObject", ("a", "b")), ("PyErr_SetNone", None),
    ("PyErr_Format", 7), ("PyErr_ExceptionMatches", ValueError), ("PyErr_ExceptionMatches", Mistake),
    ("PyErr_ExceptionMatches", KeyError), ("PyErr_GivenExceptionMatches", ValueError("x")),
    ("PyErr_GivenExceptionMatches", Mistake), ("PyExceptionClass_Check", None), ("is ValueError", None),
    ("PyErr_NewException", None), ("PyObject_IsSubclass", Exception), ("PyObject_IsInstance", Mistake("y")),
    ("PyObject_CallOneArg", first), ("PyTuple_Pack", None), ("PyDict_GetItem", {ValueError: 1, Mistake: 2}),
):
    for value in (ValueError, Mistake):
        try:
            result = m.give(name, value, target)
            if name == "PyErr_NewException":
                result = result.__name__, issubclass(result, value), result.__bases__ == (value,)
            print(name, value.__name__, look(result, value))
        except Exception as error:
            print(name, value.__name__, type(error).__name__, error.args)
import warnings
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    m.give("PyErr_WarnEx", UserWarning, None)
    m.give("PyErr_WarnEx", RuntimeWarning, None)
print([(w.category.__name__, str(w.message)) for w in caught])
