#ifndef PCC_PY_TRACEBACK_H
#define PCC_PY_TRACEBACK_H

#include <Python.h>

/* The runtime owns the traceback class and creates it on demand. */
#ifdef __cplusplus
extern "C" {
#endif
int64_t py_exc_is_traceback(PyObject *value);
#ifdef __cplusplus
}
#endif
#define PyTraceBack_Check(value) ((int)py_exc_is_traceback((PyObject *)(value)))

#endif
