/* The datetime C API: the capsule datetime.datetime_CAPI, with CPython's names.
 * https://docs.python.org/3/c-api/datetime.html
 * A module that uses it runs PyDateTime_IMPORT first, as in CPython. The date
 * types are ordinary classes, so the field macros read attributes. */
#ifndef PYDATETIME_H
#define PYDATETIME_H
#include <Python.h>

typedef struct {
    PyTypeObject *DateType;
    PyTypeObject *DateTimeType;
    PyTypeObject *TimeType;
    PyTypeObject *DeltaType;
    PyTypeObject *TZInfoType;
    PyObject *TimeZone_UTC;
    PyObject *(*Date_FromDate)(int, int, int, PyTypeObject *);
    PyObject *(*DateTime_FromDateAndTime)(int, int, int, int, int, int, int,
                                          PyObject *, PyTypeObject *);
    PyObject *(*Time_FromTime)(int, int, int, int, PyObject *, PyTypeObject *);
    PyObject *(*Delta_FromDelta)(int, int, int, int, PyTypeObject *);
    PyObject *(*TimeZone_FromTimeZone)(PyObject *offset, PyObject *name);
    PyObject *(*DateTime_FromTimestamp)(PyObject *, PyObject *, PyObject *);
    PyObject *(*Date_FromTimestamp)(PyObject *, PyObject *);
    PyObject *(*DateTime_FromDateAndTimeAndFold)(int, int, int, int, int, int,
                                                 int, PyObject *, int,
                                                 PyTypeObject *);
    PyObject *(*Time_FromTimeAndFold)(int, int, int, int, PyObject *, int,
                                      PyTypeObject *);
} PyDateTime_CAPI;

#define PyDateTime_CAPSULE_NAME "datetime.datetime_CAPI"

extern PyDateTime_CAPI *PyDateTimeAPI;

#define PyDateTime_IMPORT \
    PyDateTimeAPI = (PyDateTime_CAPI *)PyCapsule_Import(PyDateTime_CAPSULE_NAME, 0)
#define PyDateTime_TimeZone_UTC (PyDateTimeAPI->TimeZone_UTC)

#define PyDate_Check(op) PyObject_TypeCheck((op), PyDateTimeAPI->DateType)
#define PyDate_CheckExact(op) Py_IS_TYPE((op), PyDateTimeAPI->DateType)
#define PyDateTime_Check(op) PyObject_TypeCheck((op), PyDateTimeAPI->DateTimeType)
#define PyDateTime_CheckExact(op) Py_IS_TYPE((op), PyDateTimeAPI->DateTimeType)
#define PyTime_Check(op) PyObject_TypeCheck((op), PyDateTimeAPI->TimeType)
#define PyTime_CheckExact(op) Py_IS_TYPE((op), PyDateTimeAPI->TimeType)
#define PyDelta_Check(op) PyObject_TypeCheck((op), PyDateTimeAPI->DeltaType)
#define PyDelta_CheckExact(op) Py_IS_TYPE((op), PyDateTimeAPI->DeltaType)
#define PyTZInfo_Check(op) PyObject_TypeCheck((op), PyDateTimeAPI->TZInfoType)
#define PyTZInfo_CheckExact(op) Py_IS_TYPE((op), PyDateTimeAPI->TZInfoType)

#define PyDate_FromDate(y, m, d) \
    PyDateTimeAPI->Date_FromDate((y), (m), (d), PyDateTimeAPI->DateType)
#define PyDateTime_FromDateAndTime(y, mo, d, h, mi, s, us)               \
    PyDateTimeAPI->DateTime_FromDateAndTime((y), (mo), (d), (h), (mi),   \
        (s), (us), Py_None, PyDateTimeAPI->DateTimeType)
#define PyDateTime_FromDateAndTimeAndFold(y, mo, d, h, mi, s, us, fold)  \
    PyDateTimeAPI->DateTime_FromDateAndTimeAndFold((y), (mo), (d), (h),  \
        (mi), (s), (us), Py_None, (fold), PyDateTimeAPI->DateTimeType)
#define PyTime_FromTime(h, mi, s, us)                                    \
    PyDateTimeAPI->Time_FromTime((h), (mi), (s), (us), Py_None,          \
        PyDateTimeAPI->TimeType)
#define PyTime_FromTimeAndFold(h, mi, s, us, fold)                       \
    PyDateTimeAPI->Time_FromTimeAndFold((h), (mi), (s), (us), Py_None,   \
        (fold), PyDateTimeAPI->TimeType)
#define PyDelta_FromDSU(d, s, us)                                        \
    PyDateTimeAPI->Delta_FromDelta((d), (s), (us), 1, PyDateTimeAPI->DeltaType)
#define PyTimeZone_FromOffset(offset) \
    PyDateTimeAPI->TimeZone_FromTimeZone((offset), NULL)
#define PyTimeZone_FromOffsetAndName(offset, name) \
    PyDateTimeAPI->TimeZone_FromTimeZone((offset), (name))
#define PyDateTime_FromTimestamp(args)                                   \
    PyDateTimeAPI->DateTime_FromTimestamp(                               \
        (PyObject *)(PyDateTimeAPI->DateTimeType), (args), NULL)
#define PyDate_FromTimestamp(args)                                       \
    PyDateTimeAPI->Date_FromTimestamp(                                   \
        (PyObject *)(PyDateTimeAPI->DateType), (args))

/* Objects of the date types: the class, then a word for each __slots__ name in
 * stdlib/datetime.py. Read them with the macros below. */
typedef struct { PyObject_HEAD void *__class; void *__slots[4]; } PyDateTime_Delta;
typedef struct { PyObject_HEAD void *__class; } PyDateTime_TZInfo;
typedef struct { PyObject_HEAD void *__class; void *__slots[4]; } PyDateTime_Date;
typedef struct { PyObject_HEAD void *__class; void *__slots[7]; } PyDateTime_Time;
typedef struct { PyObject_HEAD void *__class; void *__slots[10]; } PyDateTime_DateTime;

int pcc_capi_datetime_field(PyObject *value, const char *name);
PyObject *pcc_capi_datetime_tzinfo(PyObject *value);
#define PyDateTime_DATE_GET_TZINFO(o) pcc_capi_datetime_tzinfo((PyObject *)(o))
#define PyDateTime_TIME_GET_TZINFO(o) pcc_capi_datetime_tzinfo((PyObject *)(o))
#define _PCC_DATE_FIELD(o, name) pcc_capi_datetime_field((PyObject *)(o), (name))
#define PyDateTime_GET_YEAR(o) _PCC_DATE_FIELD((o), "year")
#define PyDateTime_GET_MONTH(o) _PCC_DATE_FIELD((o), "month")
#define PyDateTime_GET_DAY(o) _PCC_DATE_FIELD((o), "day")
#define PyDateTime_DATE_GET_HOUR(o) _PCC_DATE_FIELD((o), "hour")
#define PyDateTime_DATE_GET_MINUTE(o) _PCC_DATE_FIELD((o), "minute")
#define PyDateTime_DATE_GET_SECOND(o) _PCC_DATE_FIELD((o), "second")
#define PyDateTime_DATE_GET_MICROSECOND(o) _PCC_DATE_FIELD((o), "microsecond")
#define PyDateTime_DATE_GET_FOLD(o) _PCC_DATE_FIELD((o), "fold")
#define PyDateTime_TIME_GET_HOUR(o) _PCC_DATE_FIELD((o), "hour")
#define PyDateTime_TIME_GET_MINUTE(o) _PCC_DATE_FIELD((o), "minute")
#define PyDateTime_TIME_GET_SECOND(o) _PCC_DATE_FIELD((o), "second")
#define PyDateTime_TIME_GET_MICROSECOND(o) _PCC_DATE_FIELD((o), "microsecond")
#define PyDateTime_TIME_GET_FOLD(o) _PCC_DATE_FIELD((o), "fold")
#define PyDateTime_DELTA_GET_DAYS(o) _PCC_DATE_FIELD((o), "days")
#define PyDateTime_DELTA_GET_SECONDS(o) _PCC_DATE_FIELD((o), "seconds")
#define PyDateTime_DELTA_GET_MICROSECONDS(o) _PCC_DATE_FIELD((o), "microseconds")

#endif /* PYDATETIME_H */
