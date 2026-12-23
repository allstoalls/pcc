/* Where a class crosses into C code it must be its type object: C code
 * compares it with &PyFloat_Type and reads its slots. */
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <stddef.h>

static const char *
kind(PyObject *value)
{
    if (value == NULL) {
        PyErr_Clear();
        return "NULL";
    }
    if (value == (PyObject *)&PyFloat_Type) {
        return "float";
    }
    if (value == (PyObject *)&PyLong_Type) {
        return "int";
    }
    if (PyType_Check(value)) {
        return ((PyTypeObject *)value)->tp_name;
    }
    return Py_TYPE(value)->tp_name;
}

static PyObject *
text(PyObject *owned)
{
    PyObject *result = PyUnicode_FromString(kind(owned));
    Py_XDECREF(owned);
    return result;
}

typedef struct {
    PyObject_HEAD
    PyObject *seen;
} Box;

static PyTypeObject Box_Type;

static int
see(Box *self, const char *what, PyObject *value)
{
    PyObject *line = PyUnicode_FromFormat("%s=%s", what, kind(value));
    if (line == NULL) {
        return -1;
    }
    int status = PyList_Append(self->seen, line);
    Py_DECREF(line);
    return status;
}

static int
see_call(Box *self, const char *what, PyObject *args, PyObject *kwargs)
{
    Py_ssize_t i, pos = 0;
    PyObject *key, *value;
    for (i = 0; i < PyTuple_GET_SIZE(args); i++) {
        if (see(self, what, PyTuple_GET_ITEM(args, i)) < 0) {
            return -1;
        }
    }
    while (kwargs != NULL && PyDict_Next(kwargs, &pos, &key, &value)) {
        if (see(self, what, value) < 0) {
            return -1;
        }
    }
    return 0;
}

static PyObject *
box_new(PyTypeObject *type, PyObject *args, PyObject *kwargs)
{
    Box *self = (Box *)type->tp_alloc(type, 0);
    if (self == NULL) {
        return NULL;
    }
    self->seen = PyList_New(0);
    if (self->seen == NULL || see_call(self, "new", args, kwargs) < 0) {
        Py_DECREF(self);
        return NULL;
    }
    return (PyObject *)self;
}

static int
box_init(PyObject *self, PyObject *args, PyObject *kwargs)
{
    return see_call((Box *)self, "init", args, kwargs);
}

static void
box_dealloc(PyObject *self)
{
    Py_XDECREF(((Box *)self)->seen);
    Py_TYPE(self)->tp_free(self);
}

static PyObject *
box_call(PyObject *self, PyObject *args, PyObject *kwargs)
{
    if (see_call((Box *)self, "call", args, kwargs) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *
box_getattro(PyObject *self, PyObject *name)
{
    return PyObject_GenericGetAttr(self, name);
}

static int
box_setattro(PyObject *self, PyObject *name, PyObject *value)
{
    if (PyUnicode_CompareWithASCIIString(name, "value") == 0) {
        return PyObject_GenericSetAttr(self, name, value);
    }
    return see((Box *)self, "setattr", value);
}

static PyObject *
box_richcompare(PyObject *self, PyObject *other, int op)
{
    if (see((Box *)self, "compare", other) < 0) {
        return NULL;
    }
    return PyBool_FromLong(op == Py_EQ);
}

static PyObject *
box_subscript(PyObject *self, PyObject *key)
{
    if (see((Box *)self, "subscript", key) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

static int
box_ass_subscript(PyObject *self, PyObject *key, PyObject *value)
{
    if (see((Box *)self, "store", key) < 0) {
        return -1;
    }
    return value == NULL ? 0 : see((Box *)self, "stored", value);
}

static int
box_contains(PyObject *self, PyObject *value)
{
    return see((Box *)self, "contains", value) < 0 ? -1 : 1;
}

static PyObject *
box_or(PyObject *left, PyObject *right)
{
    Box *self = (Box *)(PyObject_TypeCheck(left, &Box_Type) ? left : right);
    if (see(self, "left", left) < 0 || see(self, "right", right) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *
box_ior(PyObject *left, PyObject *right)
{
    if (see((Box *)left, "inplace", right) < 0) {
        return NULL;
    }
    return Py_NewRef(left);
}

static PyObject *
box_power(PyObject *left, PyObject *right, PyObject *modulus)
{
    Box *self = (Box *)(PyObject_TypeCheck(left, &Box_Type) ? left : right);
    if (see(self, "base", left) < 0 || see(self, "exponent", right) < 0
        || see(self, "modulus", modulus) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *
box_get_value(PyObject *self, void *closure)
{
    return Py_NewRef((PyObject *)&PyFloat_Type);
}

static int
box_set_value(PyObject *self, PyObject *value, void *closure)
{
    return see((Box *)self, "setter", value);
}

static PyObject *
box_method(PyObject *self, PyObject *args, PyObject *kwargs)
{
    if (see_call((Box *)self, "method", args, kwargs) < 0) {
        return NULL;
    }
    Py_RETURN_NONE;
}

static PyObject *
box_one(PyObject *self, PyObject *value)
{
    return see((Box *)self, "one", value) < 0 ? NULL : Py_NewRef(value);
}

static PyObject *
box_fast(PyObject *self, PyObject *const *args, Py_ssize_t nargs, PyObject *names)
{
    Py_ssize_t i, total = nargs + (names == NULL ? 0 : PyTuple_GET_SIZE(names));
    for (i = 0; i < total; i++) {
        if (see((Box *)self, "fast", args[i]) < 0) {
            return NULL;
        }
    }
    Py_RETURN_NONE;
}

static PyMethodDef box_methods[] = {
    {"method", (PyCFunction)box_method, METH_VARARGS | METH_KEYWORDS, NULL},
    {"one", box_one, METH_O, NULL},
    {"fast", (PyCFunction)box_fast, METH_FASTCALL | METH_KEYWORDS, NULL},
    {NULL, NULL, 0, NULL},
};

static PyMemberDef box_members[] = {
    {"seen", Py_T_OBJECT_EX, offsetof(Box, seen), Py_READONLY, NULL},
    {NULL, 0, 0, 0, NULL},
};

static PyGetSetDef box_getset[] = {
    {"value", box_get_value, box_set_value, NULL, NULL},
    {NULL, NULL, NULL, NULL, NULL},
};

static PyNumberMethods box_number = {
    .nb_or = box_or,
    .nb_inplace_or = box_ior,
    .nb_power = box_power,
};

static PySequenceMethods box_sequence = {
    .sq_contains = box_contains,
};

static PyMappingMethods box_mapping = {
    .mp_subscript = box_subscript,
    .mp_ass_subscript = box_ass_subscript,
};

static PyTypeObject Box_Type = {
    PyVarObject_HEAD_INIT(NULL, 0)
    .tp_name = "capi_class_values.Box",
    .tp_basicsize = sizeof(Box),
    .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_BASETYPE,
    .tp_new = box_new,
    .tp_init = box_init,
    .tp_dealloc = box_dealloc,
    .tp_call = box_call,
    .tp_getattro = box_getattro,
    .tp_setattro = box_setattro,
    .tp_richcompare = box_richcompare,
    .tp_as_number = &box_number,
    .tp_as_sequence = &box_sequence,
    .tp_as_mapping = &box_mapping,
    .tp_methods = box_methods,
    .tp_members = box_members,
    .tp_getset = box_getset,
};

/* take(name, container, key): read one value through the named function. */
static PyObject *
take(PyObject *module, PyObject *args)
{
    const char *name;
    PyObject *from, *key;
    if (!PyArg_ParseTuple(args, "sOO", &name, &from, &key)) {
        return NULL;
    }
    if (strcmp(name, "PyTuple_GetItem") == 0) {
        return text(Py_XNewRef(PyTuple_GetItem(from, 0)));
    }
    if (strcmp(name, "PyTuple_GET_ITEM") == 0) {
        return text(Py_XNewRef(PyTuple_GET_ITEM(from, 0)));
    }
    if (strcmp(name, "PyList_GetItem") == 0) {
        return text(Py_XNewRef(PyList_GetItem(from, 0)));
    }
    if (strcmp(name, "PyList_GetItemRef") == 0) {
        return text(PyList_GetItemRef(from, 0));
    }
    if (strcmp(name, "PyList_GET_ITEM") == 0) {
        return text(Py_XNewRef(PyList_GET_ITEM(from, 0)));
    }
    if (strcmp(name, "PySequence_GetItem") == 0) {
        return text(PySequence_GetItem(from, 0));
    }
    if (strcmp(name, "PySequence_Fast_GET_ITEM") == 0) {
        PyObject *fast = PySequence_Fast(from, "not a sequence");
        PyObject *item = fast == NULL ? NULL : Py_XNewRef(PySequence_Fast_GET_ITEM(fast, 0));
        Py_XDECREF(fast);
        return text(item);
    }
    if (strcmp(name, "PySequence_Fast_ITEMS") == 0) {
        PyObject *fast = PySequence_Fast(from, "not a sequence");
        PyObject *item = fast == NULL ? NULL : Py_XNewRef(PySequence_Fast_ITEMS(fast)[0]);
        Py_XDECREF(fast);
        return text(item);
    }
    if (strcmp(name, "PySequence_Tuple") == 0) {
        PyObject *copy = PySequence_Tuple(from);
        PyObject *item = copy == NULL ? NULL : Py_XNewRef(PyTuple_GetItem(copy, 0));
        Py_XDECREF(copy);
        return text(item);
    }
    if (strcmp(name, "PyDict_GetItem") == 0) {
        return text(Py_XNewRef(PyDict_GetItem(from, key)));
    }
    if (strcmp(name, "PyDict_GetItemWithError") == 0) {
        return text(Py_XNewRef(PyDict_GetItemWithError(from, key)));
    }
    if (strcmp(name, "PyDict_GetItemString") == 0) {
        return text(Py_XNewRef(PyDict_GetItemString(from, PyUnicode_AsUTF8(key))));
    }
    if (strcmp(name, "PyDict_GetItemRef") == 0) {
        PyObject *item = NULL;
        if (PyDict_GetItemRef(from, key, &item) < 0) {
            return NULL;
        }
        return text(item);
    }
    if (strcmp(name, "PyDict_Next") == 0) {
        Py_ssize_t pos = 0;
        PyObject *entry_key = NULL, *value = NULL;
        PyDict_Next(from, &pos, &entry_key, &value);
        return PyUnicode_FromFormat("%s:%s", kind(entry_key), kind(value));
    }
    if (strcmp(name, "PyObject_GetItem") == 0) {
        return text(PyObject_GetItem(from, key));
    }
    if (strcmp(name, "PyMapping_GetItemString") == 0) {
        return text(PyMapping_GetItemString(from, PyUnicode_AsUTF8(key)));
    }
    if (strcmp(name, "PyObject_GetAttr") == 0) {
        return text(PyObject_GetAttr(from, key));
    }
    if (strcmp(name, "PyObject_GetAttrString") == 0) {
        return text(PyObject_GetAttrString(from, PyUnicode_AsUTF8(key)));
    }
    if (strcmp(name, "PyObject_GetOptionalAttr") == 0) {
        PyObject *item = NULL;
        if (PyObject_GetOptionalAttr(from, key, &item) < 0) {
            return NULL;
        }
        return text(item);
    }
    if (strcmp(name, "PyObject_CallNoArgs") == 0) {
        return text(PyObject_CallNoArgs(from));
    }
    if (strcmp(name, "PyObject_CallObject") == 0) {
        return text(PyObject_CallObject(from, NULL));
    }
    if (strcmp(name, "PyObject_CallFunctionObjArgs") == 0) {
        return text(PyObject_CallFunctionObjArgs(from, NULL));
    }
    if (strcmp(name, "PyObject_CallMethod") == 0) {
        return text(PyObject_CallMethod(from, PyUnicode_AsUTF8(key), NULL));
    }
    if (strcmp(name, "PyObject_Vectorcall") == 0) {
        return text(PyObject_Vectorcall(from, NULL, 0, NULL));
    }
    if (strcmp(name, "PyObject_VectorcallMethod") == 0) {
        PyObject *stack[1] = {from};
        return text(PyObject_VectorcallMethod(key, stack, 1, NULL));
    }
    if (strcmp(name, "PyIter_Next") == 0) {
        PyObject *iterator = PyObject_GetIter(from);
        PyObject *item = iterator == NULL ? NULL : PyIter_Next(iterator);
        Py_XDECREF(iterator);
        return text(item);
    }
    if (strcmp(name, "PyObject_Type") == 0) {
        return text(PyObject_Type(from));
    }
    if (strcmp(name, "Py_TYPE") == 0) {
        return PyUnicode_FromString(Py_TYPE(from)->tp_name);
    }
    if (strcmp(name, "PyArg_ParseTuple") == 0) {
        PyObject *first, *second;
        if (!PyArg_ParseTuple(from, "O(O)", &first, &second)) {
            return NULL;
        }
        return PyUnicode_FromFormat("%s:%s", kind(first), kind(second));
    }
    PyErr_SetString(PyExc_ValueError, name);
    return NULL;
}

/* give(name, value, target): hand a type object to the named function; what
 * Python then finds must be the class itself. */
static PyObject *
give(PyObject *module, PyObject *args)
{
    const char *name;
    PyObject *value, *target, *result = NULL;
    if (!PyArg_ParseTuple(args, "sOO", &name, &value, &target)) {
        return NULL;
    }
    if (strcmp(name, "PyTuple_SetItem") == 0) {
        result = PyTuple_New(1);
        if (result != NULL) {
            PyTuple_SetItem(result, 0, Py_NewRef(value));
        }
        return result;
    }
    if (strcmp(name, "PyTuple_SET_ITEM") == 0) {
        result = PyTuple_New(1);
        if (result != NULL) {
            PyTuple_SET_ITEM(result, 0, Py_NewRef(value));
        }
        return result;
    }
    if (strcmp(name, "PyTuple_Pack") == 0) {
        return PyTuple_Pack(1, value);
    }
    if (strcmp(name, "Py_BuildValue") == 0) {
        return Py_BuildValue("(O)", value);
    }
    if (strcmp(name, "Py_BuildValue N") == 0) {
        return Py_BuildValue("[N]", Py_NewRef(value));
    }
    if (strcmp(name, "PyList_SET_ITEM") == 0) {
        result = PyList_New(1);
        if (result != NULL) {
            PyList_SET_ITEM(result, 0, Py_NewRef(value));
        }
        return result;
    }
    if (strcmp(name, "PyList_SetItem") == 0) {
        result = PyList_New(1);
        if (result != NULL && PyList_SetItem(result, 0, Py_NewRef(value)) < 0) {
            Py_CLEAR(result);
        }
        return result;
    }
    if (strcmp(name, "PyList_Append") == 0) {
        result = PyList_New(0);
        if (result != NULL && PyList_Append(result, value) < 0) {
            Py_CLEAR(result);
        }
        return result;
    }
    if (strcmp(name, "PyDict_SetItem") == 0) {
        result = PyDict_New();
        if (result != NULL && PyDict_SetItem(result, value, value) < 0) {
            Py_CLEAR(result);
        }
        return result;
    }
    if (strcmp(name, "PyDict_SetItemString") == 0) {
        result = PyDict_New();
        if (result != NULL && PyDict_SetItemString(result, "k", value) < 0) {
            Py_CLEAR(result);
        }
        return result;
    }
    if (strcmp(name, "PyDict_Contains") == 0) {
        int found = PyDict_Contains(target, value);
        return found < 0 ? NULL : PyBool_FromLong(found);
    }
    if (strcmp(name, "PyDict_GetItem") == 0) {
        result = PyDict_GetItemWithError(target, value);
        return Py_XNewRef(result == NULL ? Py_None : result);
    }
    if (strcmp(name, "PyDict_DelItem") == 0) {
        return PyDict_DelItem(target, value) < 0 ? NULL : Py_NewRef(target);
    }
    if (strcmp(name, "PySet_Add") == 0) {
        result = PySet_New(NULL);
        if (result != NULL && PySet_Add(result, value) < 0) {
            Py_CLEAR(result);
        }
        return result;
    }
    if (strcmp(name, "PySet_Contains") == 0) {
        int found = PySet_Contains(target, value);
        return found < 0 ? NULL : PyBool_FromLong(found);
    }
    if (strcmp(name, "PySequence_Contains") == 0) {
        int found = PySequence_Contains(target, value);
        return found < 0 ? NULL : PyBool_FromLong(found);
    }
    if (strcmp(name, "PyObject_SetAttrString") == 0) {
        return PyObject_SetAttrString(target, "kind", value) < 0 ? NULL : Py_NewRef(target);
    }
    if (strcmp(name, "PyObject_SetAttr") == 0) {
        PyObject *attribute = PyUnicode_FromString("kind");
        int status = attribute == NULL ? -1 : PyObject_SetAttr(target, attribute, value);
        Py_XDECREF(attribute);
        return status < 0 ? NULL : Py_NewRef(target);
    }
    if (strcmp(name, "PyObject_SetItem") == 0) {
        return PyObject_SetItem(target, value, value) < 0 ? NULL : Py_NewRef(target);
    }
    if (strcmp(name, "PyModule_AddObjectRef") == 0) {
        return PyModule_AddObjectRef(module, "added", value) < 0 ? NULL
                                                                 : PyObject_GetAttrString(module, "added");
    }
    if (strcmp(name, "PyObject_CallOneArg") == 0) {
        return PyObject_CallOneArg(target, value);
    }
    if (strcmp(name, "PyObject_CallFunctionObjArgs") == 0) {
        return PyObject_CallFunctionObjArgs(target, value, NULL);
    }
    if (strcmp(name, "PyObject_CallFunction") == 0) {
        return PyObject_CallFunction(target, "O", value);
    }
    if (strcmp(name, "PyObject_Vectorcall") == 0) {
        PyObject *stack[1] = {value};
        return PyObject_Vectorcall(target, stack, 1, NULL);
    }
    if (strcmp(name, "PyObject_VectorcallDict") == 0) {
        PyObject *stack[1] = {value};
        return PyObject_VectorcallDict(target, stack, 1, NULL);
    }
    if (strcmp(name, "PyObject_Call") == 0) {
        PyObject *pack = PyTuple_Pack(1, value);
        result = pack == NULL ? NULL : PyObject_Call(target, pack, NULL);
        Py_XDECREF(pack);
        return result;
    }
    if (strcmp(name, "PyObject_CallMethodOneArg") == 0) {
        PyObject *attribute = PyUnicode_FromString("append");
        result = attribute == NULL ? NULL : PyObject_CallMethodOneArg(target, attribute, value);
        Py_XDECREF(attribute);
        Py_XDECREF(result);
        return result == NULL ? NULL : Py_NewRef(target);
    }
    if (strcmp(name, "PyObject_RichCompareBool") == 0) {
        int same = PyObject_RichCompareBool(value, target, Py_EQ);
        return same < 0 ? NULL : PyBool_FromLong(same);
    }
    if (strcmp(name, "PyObject_Hash") == 0) {
        Py_hash_t hash = PyObject_Hash(value);
        return hash == -1 && PyErr_Occurred() ? NULL : PyLong_FromSsize_t(hash);
    }
    if (strcmp(name, "PyObject_Str") == 0) {
        return PyObject_Str(value);
    }
    if (strcmp(name, "PyObject_Repr") == 0) {
        return PyObject_Repr(value);
    }
    if (strcmp(name, "PyUnicode_FromFormat") == 0) {
        return PyUnicode_FromFormat("%R %S", value, value);
    }
    if (strcmp(name, "PyObject_IsInstance") == 0) {
        int same = PyObject_IsInstance(target, value);
        return same < 0 ? NULL : PyBool_FromLong(same);
    }
    if (strcmp(name, "PyObject_IsSubclass") == 0) {
        int same = PyObject_IsSubclass(value, target);
        return same < 0 ? NULL : PyBool_FromLong(same);
    }
    if (strcmp(name, "PyCallable_Check") == 0) {
        return PyBool_FromLong(PyCallable_Check(value));
    }
    if (strcmp(name, "PyObject_GetAttrString") == 0) {
        return PyObject_GetAttrString(value, "__name__");
    }
    if (strcmp(name, "PyErr_SetString") == 0) {
        PyErr_SetString(value, "raised");
        return NULL;
    }
    if (strcmp(name, "PyErr_SetObject") == 0) {
        PyErr_SetObject(value, target);
        return NULL;
    }
    if (strcmp(name, "PyErr_SetNone") == 0) {
        PyErr_SetNone(value);
        return NULL;
    }
    if (strcmp(name, "PyErr_Format") == 0) {
        PyErr_Format(value, "raised %S", target);
        return NULL;
    }
    if (strcmp(name, "PyErr_ExceptionMatches") == 0) {
        int same;
        PyErr_SetString(target, "pending");
        same = PyErr_ExceptionMatches(value);
        PyErr_Clear();
        return PyBool_FromLong(same);
    }
    if (strcmp(name, "PyErr_GivenExceptionMatches") == 0) {
        return PyBool_FromLong(PyErr_GivenExceptionMatches(target, value));
    }
    if (strcmp(name, "PyErr_NewException") == 0) {
        return PyErr_NewException("capi_class_values.Derived", value, NULL);
    }
    if (strcmp(name, "PyExceptionClass_Check") == 0) {
        return PyBool_FromLong(PyExceptionClass_Check(value));
    }
    if (strcmp(name, "PyErr_WarnEx") == 0) {
        return PyErr_WarnEx(value, "warned", 1) < 0 ? NULL : Py_NewRef(Py_None);
    }
    if (strcmp(name, "is ValueError") == 0) {
        return PyBool_FromLong(value == PyExc_ValueError);
    }
    if (strcmp(name, "PyType_IsSubtype") == 0) {
        return PyBool_FromLong(PyType_IsSubtype((PyTypeObject *)value, (PyTypeObject *)target));
    }
    if (strcmp(name, "PyType_GetName") == 0) {
        return PyType_GetName((PyTypeObject *)value);
    }
    PyErr_SetString(PyExc_ValueError, name);
    return NULL;
}

static PyObject *
is_float_type(PyObject *module, PyObject *value)
{
    return PyBool_FromLong(value == (PyObject *)&PyFloat_Type);
}

static PyObject *
type_of(PyObject *module, PyObject *value)
{
    return Py_NewRef((PyObject *)Py_TYPE(value));
}

static PyMethodDef methods[] = {
    {"take", take, METH_VARARGS, NULL},
    {"give", give, METH_VARARGS, NULL},
    {"is_float_type", is_float_type, METH_O, NULL},
    {"type_of", type_of, METH_O, NULL},
    {NULL, NULL, 0, NULL},
};

static struct PyModuleDef definition = {
    PyModuleDef_HEAD_INIT, "capi_class_values", NULL, -1, methods, NULL, NULL, NULL, NULL,
};

PyMODINIT_FUNC
PyInit_capi_class_values(void)
{
    PyObject *module;
    if (PyType_Ready(&Box_Type) < 0) {
        return NULL;
    }
    module = PyModule_Create(&definition);
    if (module != NULL && PyModule_AddObjectRef(module, "Box", (PyObject *)&Box_Type) < 0) {
        Py_DECREF(module);
        return NULL;
    }
    return module;
}
