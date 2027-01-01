#ifndef PCC_FAKE_FRAMEOBJECT_H
#define PCC_FAKE_FRAMEOBJECT_H

#include <Python.h>

/* A frame can be inspected while an exception is pending. Save the exact
 * exception, including its traceback, while looking up the line number. */
static inline int _pcc_frame_number(PyObject *owner, const char *name) {
    PyObject *pending = PyErr_GetRaisedException();
    PyObject *value = PyObject_GetAttrString(owner, name);
    int number = value == NULL ? -1 : (int)PyLong_AsLong(value);
    Py_XDECREF(value);
    if (pending != NULL) PyErr_SetRaisedException(pending);
    return number;
}

static inline int PyFrame_GetLineNumber(PyFrameObject *frame) {
    return _pcc_frame_number((PyObject *)frame, "f_lineno");
}

#if defined(__PCC_CXX__) && !defined(_WIN32)
/* The traceback and code objects own these fields. C++ callers borrow them
 * for the lifetime of the owner. There is no foreign struct layout to read. */
static inline PyObject *_pcc_frame_field(PyObject *owner, const char *name) {
    PyObject *pending = PyErr_GetRaisedException();
    PyObject *value = PyObject_GetAttrString(owner, name);
    Py_XDECREF(value);
    if (pending != NULL) PyErr_SetRaisedException(pending);
    return value;
}

struct _traceback {
    PyTracebackObject *_pcc_next() {
        PyObject *next = _pcc_frame_field((PyObject *)this, "tb_next");
        return next == Py_None ? nullptr : (PyTracebackObject *)next;
    }
    PyFrameObject *_pcc_frame() {
        return (PyFrameObject *)_pcc_frame_field((PyObject *)this, "tb_frame");
    }
    __declspec(property(get=_pcc_next)) PyTracebackObject *tb_next;
    __declspec(property(get=_pcc_frame)) PyFrameObject *tb_frame;
};

struct PyCodeObject {
    PyObject *_pcc_filename() { return _pcc_frame_field((PyObject *)this, "co_filename"); }
    PyObject *_pcc_name() { return _pcc_frame_field((PyObject *)this, "co_name"); }
    int _pcc_argcount() { return _pcc_frame_number((PyObject *)this, "co_argcount"); }
    __declspec(property(get=_pcc_filename)) PyObject *co_filename;
    __declspec(property(get=_pcc_name)) PyObject *co_name;
    __declspec(property(get=_pcc_argcount)) int co_argcount;
};
#endif

#ifdef __cplusplus
extern "C" {
#endif
int PyFrame_FastToLocalsWithError(PyFrameObject *frame);
void PyFrame_FastToLocals(PyFrameObject *frame);
#ifdef __cplusplus
}
#endif

#endif /* PCC_FAKE_FRAMEOBJECT_H */
