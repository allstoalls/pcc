"""The datetime C API gives the same objects and answers as CPython.

https://docs.python.org/3/c-api/datetime.html
"""
import os

import pytest

from tests.python.capi_extension_probe import NO_SHARED_LINKER, run_native, run_reference


EXTENSION = r"""
#include <Python.h>
#include <datetime.h>

static PyObject *make(PyObject *self, PyObject *args) {
    PyObject *zone = PyTimeZone_FromOffset(PyDelta_FromDSU(0, 3600, 0));
    PyObject *named = PyTimeZone_FromOffsetAndName(PyDelta_FromDSU(-1, 82800, 0), PyUnicode_FromString("WEST"));
    PyObject *stamp = Py_BuildValue("(iO)", 86400, PyDateTime_TimeZone_UTC);
    PyObject *day = Py_BuildValue("(i)", 5 * 86400 + 43200);
    if (!zone || !named || !stamp || !day) return NULL;
    return Py_BuildValue("[NNNNNNNNNNNN]", PyDate_FromDate(2024, 2, 29),
        PyDateTime_FromDateAndTime(2024, 12, 31, 23, 59, 58, 999999),
        PyDateTime_FromDateAndTimeAndFold(2024, 12, 31, 1, 2, 3, 4, 1),
        PyDateTimeAPI->DateTime_FromDateAndTime(2020, 1, 2, 3, 4, 5, 6, PyDateTime_TimeZone_UTC, PyDateTimeAPI->DateTimeType),
        PyDateTimeAPI->DateTime_FromDateAndTimeAndFold(2020, 1, 2, 3, 4, 5, 6, zone, 1, PyDateTimeAPI->DateTimeType),
        PyTime_FromTime(1, 2, 3, 4), PyTime_FromTimeAndFold(5, 6, 7, 8, 1),
        PyDelta_FromDSU(-1, 90000, -5), zone, named, PyDateTime_FromTimestamp(stamp), PyDate_FromTimestamp(day));
}

static PyObject *checks(PyObject *self, PyObject *o) {
    return Py_BuildValue("(iiiiiiiiii)", !!PyDate_Check(o), !!PyDate_CheckExact(o), !!PyDateTime_Check(o),
        !!PyDateTime_CheckExact(o), !!PyTime_Check(o), !!PyTime_CheckExact(o), !!PyDelta_Check(o),
        !!PyDelta_CheckExact(o), !!PyTZInfo_Check(o), !!PyTZInfo_CheckExact(o));
}

static PyObject *fields(PyObject *self, PyObject *o) {
    if (PyDateTime_Check(o))
        return Py_BuildValue("(iiiiiiii)", PyDateTime_GET_YEAR(o), PyDateTime_GET_MONTH(o), PyDateTime_GET_DAY(o),
            PyDateTime_DATE_GET_HOUR(o), PyDateTime_DATE_GET_MINUTE(o), PyDateTime_DATE_GET_SECOND(o),
            PyDateTime_DATE_GET_MICROSECOND(o), PyDateTime_DATE_GET_FOLD(o));
    if (PyDate_Check(o))
        return Py_BuildValue("(iii)", PyDateTime_GET_YEAR(o), PyDateTime_GET_MONTH(o), PyDateTime_GET_DAY(o));
    if (PyTime_Check(o))
        return Py_BuildValue("(iiiii)", PyDateTime_TIME_GET_HOUR(o), PyDateTime_TIME_GET_MINUTE(o),
            PyDateTime_TIME_GET_SECOND(o), PyDateTime_TIME_GET_MICROSECOND(o), PyDateTime_TIME_GET_FOLD(o));
    return Py_BuildValue("(iii)", PyDateTime_DELTA_GET_DAYS(o), PyDateTime_DELTA_GET_SECONDS(o),
        PyDateTime_DELTA_GET_MICROSECONDS(o));
}

static PyObject *zone(PyObject *self, PyObject *o) {
    /* Borrowed, and cast to the types that <datetime.h> names. */
    return Py_NewRef(PyDateTime_Check(o) ? PyDateTime_DATE_GET_TZINFO((PyDateTime_DateTime *)o)
                                         : PyDateTime_TIME_GET_TZINFO((PyDateTime_Time *)o));
}

static PyObject *bad(PyObject *self, PyObject *args) { return PyDate_FromDate(2023, 2, 29); }

static PyObject *kinds(PyObject *self, PyObject *args) {
    return Py_BuildValue("(OOOOOO)", PyDateTimeAPI->DateType, PyDateTimeAPI->DateTimeType, PyDateTimeAPI->TimeType,
        PyDateTimeAPI->DeltaType, PyDateTimeAPI->TZInfoType, PyDateTime_TimeZone_UTC);
}

#define SAME_SIZE(name, type) \
    (sizeof(name) == (size_t)PyLong_AsLong(PyObject_GetAttrString((PyObject *)PyDateTimeAPI->type, "__basicsize__")))

/* Cython compares these when it imports the types. */
static PyObject *sizes(PyObject *self, PyObject *args) {
    return Py_BuildValue("(iiiii)", SAME_SIZE(PyDateTime_Date, DateType), SAME_SIZE(PyDateTime_DateTime, DateTimeType),
        SAME_SIZE(PyDateTime_Time, TimeType), SAME_SIZE(PyDateTime_Delta, DeltaType),
        SAME_SIZE(PyDateTime_TZInfo, TZInfoType));
}

static PyMethodDef methods[] = {
    {"make", make, METH_NOARGS, NULL}, {"checks", checks, METH_O, NULL}, {"fields", fields, METH_O, NULL},
    {"bad", bad, METH_NOARGS, NULL}, {"zone", zone, METH_O, NULL}, {"sizes", sizes, METH_NOARGS, NULL},
    {"kinds", kinds, METH_NOARGS, NULL}, {NULL, NULL, 0, NULL}};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "dateprobe", NULL, -1, methods};
PyMODINIT_FUNC PyInit_dateprobe(void) {
    PyDateTime_IMPORT;
    return PyDateTimeAPI ? PyModule_Create(&module) : NULL;
}
"""
# The program does not import datetime before the extension does.
PROGRAM = """
import dateprobe

made = dateprobe.make()
for value in made:
    print(repr(value), dateprobe.checks(value))
for value in made[:8]:
    print(dateprobe.fields(value), getattr(value, 'tzinfo', None))
try:
    dateprobe.bad()
except ValueError as error:
    print(type(error).__name__)

import datetime

kinds = dateprobe.kinds()
print([a is b for a, b in zip(kinds, (datetime.date, datetime.datetime, datetime.time,
                                      datetime.timedelta, datetime.tzinfo, datetime.timezone.utc))])


class Mine(datetime.datetime):
    pass


print(dateprobe.checks(Mine(2024, 1, 1)), dateprobe.checks(3), dateprobe.checks('x'))
print([dateprobe.zone(value) is value.tzinfo for value in made[1:7]], dateprobe.zone(made[4]))
print(dateprobe.sizes())
print(made[0] == datetime.date(2024, 2, 29), hash(made[7]) == hash(datetime.timedelta(0, 3600, -5)))
"""
OUTPUT = """\
datetime.date(2024, 2, 29) (1, 1, 0, 0, 0, 0, 0, 0, 0, 0)
datetime.datetime(2024, 12, 31, 23, 59, 58, 999999) (1, 0, 1, 1, 0, 0, 0, 0, 0, 0)
datetime.datetime(2024, 12, 31, 1, 2, 3, 4, fold=1) (1, 0, 1, 1, 0, 0, 0, 0, 0, 0)
datetime.datetime(2020, 1, 2, 3, 4, 5, 6, tzinfo=datetime.timezone.utc) (1, 0, 1, 1, 0, 0, 0, 0, 0, 0)
datetime.datetime(2020, 1, 2, 3, 4, 5, 6, fold=1, tzinfo=datetime.timezone(datetime.timedelta(seconds=3600))) (1, 0, 1, 1, 0, 0, 0, 0, 0, 0)
datetime.time(1, 2, 3, 4) (0, 0, 0, 0, 1, 1, 0, 0, 0, 0)
datetime.time(5, 6, 7, 8, fold=1) (0, 0, 0, 0, 1, 1, 0, 0, 0, 0)
datetime.timedelta(seconds=3599, microseconds=999995) (0, 0, 0, 0, 0, 0, 1, 1, 0, 0)
datetime.timezone(datetime.timedelta(seconds=3600)) (0, 0, 0, 0, 0, 0, 0, 0, 1, 0)
datetime.timezone(datetime.timedelta(days=-1, seconds=82800), 'WEST') (0, 0, 0, 0, 0, 0, 0, 0, 1, 0)
datetime.datetime(1970, 1, 2, 0, 0, tzinfo=datetime.timezone.utc) (1, 0, 1, 1, 0, 0, 0, 0, 0, 0)
datetime.date(1970, 1, 6) (1, 1, 0, 0, 0, 0, 0, 0, 0, 0)
(2024, 2, 29) None
(2024, 12, 31, 23, 59, 58, 999999, 0) None
(2024, 12, 31, 1, 2, 3, 4, 1) None
(2020, 1, 2, 3, 4, 5, 6, 0) UTC
(2020, 1, 2, 3, 4, 5, 6, 1) UTC+01:00
(1, 2, 3, 4, 0) None
(5, 6, 7, 8, 1) None
(0, 3599, 999995) None
ValueError
[True, True, True, True, True, True]
(1, 0, 1, 0, 0, 0, 0, 0, 0, 0) (0, 0, 0, 0, 0, 0, 0, 0, 0, 0) (0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
[True, True, True, True, True, True] UTC+01:00
(1, 1, 1, 1, 1)
True True
"""


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires a C compiler driver")
def test_cpython_reference(tmp_path):
    run_reference(tmp_path, "dateprobe", EXTENSION, PROGRAM, OUTPUT)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=NO_SHARED_LINKER)
def test_owned_extension(tmp_path, pcc_runtime_archive, monkeypatch):
    run_native(tmp_path, "dateprobe", EXTENSION, PROGRAM, OUTPUT, {"_PyCapsule_Import"}, pcc_runtime_archive, monkeypatch)
