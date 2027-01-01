#ifndef PCC_PY_TRACEBACK_H
#define PCC_PY_TRACEBACK_H

#include <Python.h>

#ifndef PyFrameObject_DEFINED
#define PyFrameObject_DEFINED
typedef struct _frame PyFrameObject;
#endif

/* The runtime owns the traceback class and creates it on demand. */
typedef struct _traceback PyTracebackObject;
#ifdef __cplusplus
extern "C" {
#endif
int PyTraceBack_Here(PyFrameObject *frame);
int64_t py_exc_is_traceback(PyObject *value);
#ifdef __cplusplus
}
#endif
#define PyTraceBack_Check(value) ((int)py_exc_is_traceback((PyObject *)(value)))

#endif
