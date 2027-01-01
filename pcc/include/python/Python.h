#ifndef PCC_FAKE_PYTHON_H
#define PCC_FAKE_PYTHON_H

#include <stdarg.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <math.h>     /* numpy npy_math uses log2/atan2/hypot/... */
#include <complex.h>  /* numpy uses C99 creal/cimag/... */
#include <assert.h>   /* numpy npy_atomic.h / many sources use assert() */
#include <stdlib.h>   /* numpy uses getenv/malloc/... (CPython Python.h pulls this) */
#include <string.h>
#include <errno.h>    /* numpy uses ERANGE etc. */
#include <limits.h>
#include <ctype.h>    /* numpy uses isspace/isdigit/tolower (CPython pulls this) */

/* CPython gives every C-API symbol C linkage; numpy's C++ TUs (umath dispatch)
 * include this header and must see/link the same unmangled names, and numpy's
 * vendored pythoncapi_compat re-declares some symbols with C linkage. Wrap the
 * runtime header + all declarations below in extern "C" for C++. (System headers
 * above are already included, so py_runtime.h's guarded re-includes are no-ops
 * and are not parsed inside the block.) */
#ifdef __cplusplus
extern "C" {
#endif
#include "py_runtime.h"
#include "compile.h"
#include "traceback.h"

#ifndef PY_SSIZE_T_CLEAN
#define PY_SSIZE_T_CLEAN 1
#endif

#ifndef PyDoc_STR
#define PyDoc_STR(str) str
#endif
#ifndef PyDoc_STRVAR
#define PyDoc_STRVAR(name, str) static const char name[] = PyDoc_STR(str)
#endif

/* CPython's master include guard. numpy headers gate on it
 * (`#ifndef Py_PYTHON_H #error "Python headers needed..."`). */
#ifndef Py_PYTHON_H
#define Py_PYTHON_H
#endif

/* Complete the opaque `struct PyObject` from py_runtime.h with pcc's object
 * header so `sizeof(PyObject)` (numpy uses it for tp_basicsize) is concrete and
 * equals pcc's real 16-byte header. Only affects extension compiles (Python.h
 * consumers); the runtime keeps its own definition in py_obj.c. Field access
 * still goes through the Py_REFCNT/Py_TYPE shims (pcc names differ from CPython
 * ob_refcnt/ob_type). */
struct PyObject {
    PyObjectHeader _pcc_ob_base;
    struct _typeobject *ob_type;  /* CPython-compat slot; set by PyType_GenericAlloc */
};

/* numpy (npy_common.h) hard-#errors without this; pcc's unicode surface is
 * UCS4-backed, so unicode is "enabled" for C-extension build purposes. */
#ifndef Py_USING_UNICODE
#define Py_USING_UNICODE 1
#endif

/* Match Py_Version, Py_GetVersion() and the target in driver/python_target.py.
 * Py_LIMITED_API independently selects the minimum version for a stable ABI. */
#ifndef PY_MAJOR_VERSION
#define PY_MAJOR_VERSION 3
#define PY_MINOR_VERSION 15
#define PY_MICRO_VERSION 3
#define PY_VERSION "3.15.3"
#define PY_RELEASE_LEVEL 0xF
#define PY_RELEASE_SERIAL 0
#endif
#ifndef PY_VERSION_HEX
#define PY_VERSION_HEX ((PY_MAJOR_VERSION << 24) | (PY_MINOR_VERSION << 16) | \
                        (PY_MICRO_VERSION << 8) | (PY_RELEASE_LEVEL << 4) | \
                        PY_RELEASE_SERIAL)
#endif

/* CPython export-decoration macros. numpy and its bundled pythoncapi-compat
 * shim wrap every prototype in PyAPI_FUNC()/PyAPI_DATA(); when these are not
 * defined as macros the prototype `PyAPI_FUNC(void) _Py_SetImmortal(...)` parses
 * as a call to a function named PyAPI_FUNC, so the real symbol never gets
 * declared. Plain pass-through is the no-DLL-export host form. */
#ifndef PyAPI_FUNC
#define PyAPI_FUNC(RTYPE) RTYPE
#endif

/* CPython's narrowing cast (release form): cast VALUE to NARROW; WIDE is only
 * used by the debug-mode range assert. numpy's string_fastsearch.h uses it. */
#ifndef Py_SAFE_DOWNCAST
#define Py_SAFE_DOWNCAST(VALUE, WIDE, NARROW) ((NARROW)(VALUE))
#endif
#ifndef Py_IS_FINITE
#define Py_IS_FINITE(X) isfinite(X)
#endif
#ifndef PyAPI_DATA
#define PyAPI_DATA(RTYPE) extern RTYPE
#endif
PyAPI_DATA(const unsigned long) Py_Version;
#define PY_INT64_T int64_t
#define PY_UINT64_T uint64_t

/* GCC/clang attribute wrapper. numpy's compat shim trails prototypes with
 * Py_GCC_ATTRIBUTE((format(printf,...))); undefined it leaves stray tokens
 * after the declarator ("expected function body"). clang accepts __attribute__. */
#ifndef Py_GCC_ATTRIBUTE
#if defined(__GNUC__) || defined(__clang__)
#define Py_GCC_ATTRIBUTE(x) __attribute__(x)
#else
#define Py_GCC_ATTRIBUTE(x)
#endif
#endif

/* Eight bytes everywhere; a Windows long has four. */
#ifdef _WIN64
typedef long long Py_ssize_t;
typedef long long Py_hash_t;
#else
typedef long Py_ssize_t;
typedef long Py_hash_t;
#endif

typedef intptr_t Py_intptr_t;
typedef uintptr_t Py_uintptr_t;
#ifndef PY_LONG_LONG
#define PY_LONG_LONG long long
#endif
#ifndef PY_LLONG_MAX
#define PY_LLONG_MAX 0x7fffffffffffffffLL
#define PY_LLONG_MIN (-PY_LLONG_MAX - 1)
#define PY_ULLONG_MAX 0xffffffffffffffffULL
#endif
/* numpy's unicode scalar embeds PyUnicodeObject BY VALUE, so it needs a
 * complete type. A minimal header-prefixed struct suffices for the compile;
 * the real unicode layout is a runtime concern. */
typedef struct {
    PyObjectHeader ob_base;
    Py_ssize_t length;
    Py_hash_t hash;
    void *data;
} PyUnicodeObject;
typedef uint8_t Py_UCS1;
typedef uint16_t Py_UCS2;
typedef uint32_t Py_UCS4;
typedef PyObject *(*PyCFunction)(PyObject *, PyObject *);
typedef PyObject *(*PyCFunctionWithKeywords)(PyObject *, PyObject *, PyObject *);
typedef PyObject *(*PyCFunctionFast)(PyObject *, PyObject *const *, Py_ssize_t);
typedef PyObject *(*PyCFunctionFastWithKeywords)(PyObject *, PyObject *const *,
                                               Py_ssize_t, PyObject *);
typedef enum {
    PYGEN_ERROR = -1, PYGEN_RETURN = 0, PYGEN_NEXT = 1
} PySendResult;
typedef void (*PyCapsule_Destructor)(PyObject *);
typedef int PyGILState_STATE;

typedef struct {
    double real;
    double imag;
} Py_complex;

#ifndef Py_UNUSED
#  if defined(__GNUC__)
#    define Py_UNUSED(name) _unused_ ## name __attribute__((unused))
#  else
#    define Py_UNUSED(name) _unused_ ## name
#  endif
#endif

typedef struct bufferinfo {
    void *buf;
    PyObject *obj;
    Py_ssize_t len;
    Py_ssize_t itemsize;
    int readonly;
    int ndim;
    char *format;
    Py_ssize_t *shape;
    Py_ssize_t *strides;
    Py_ssize_t *suboffsets;
    void *internal;
} Py_buffer;

/* PyObject_HEAD embeds the 16-byte PCC header and the ob_type slot.
 * PyObject_HEAD_INIT declares a static object. Set the immortal flag at
 * construction, including before the first Py_TYPE. An immortal does not
 * count references. Its first word initially points to itself, so only
 * the declared object can publish its address. On publication the word
 * becomes one. Py_REFCNT reports the same immortal count throughout. */
#ifndef PyObject_HEAD
#define PyObject_HEAD PyObject ob_base;
#endif
typedef struct {
    PyObject ob_base;
    Py_ssize_t ob_size;
} PyVarObject;
#ifndef PyObject_VAR_HEAD
#define PyObject_VAR_HEAD PyVarObject ob_base;
#endif
#ifndef PyObject_HEAD_INIT
#if __has_builtin(__builtin_pcc_initializer_address)
#define PyObject_HEAD_INIT(type) { { __builtin_pcc_initializer_address(), 0, 1 }, (type) },
#else
#define PyObject_HEAD_INIT(type) { { 1, 0, 1 }, (type) },
#endif
#endif
#ifndef PyVarObject_HEAD_INIT
#define PyVarObject_HEAD_INIT(type, size) { PyObject_HEAD_INIT(type) (size) },
#endif

typedef struct PyMethodDef {
    const char *ml_name;
    PyCFunction ml_meth;
    int ml_flags;
    const char *ml_doc;
} PyMethodDef;

typedef struct PyModuleDef_Base {
    PyObject *ob_base;
    PyObject *m_init;
    Py_ssize_t m_index;
    PyObject *m_copy;
} PyModuleDef_Base;

#define PyModuleDef_HEAD_INIT {0, 0, 0, 0}

/* Slots (PEP 820) describe a type for PyType_FromSlots or a module for
 * PyModule_FromSlotsAndSpec. */
typedef void (*_Py_funcptr_t)(void);
typedef struct PySlot {
    uint16_t sl_id;
    uint16_t sl_flags;
    union {
        uint32_t sl_reserved; /* must be 0 */
    };
    union {
        void *sl_ptr;
        _Py_funcptr_t sl_func;
        Py_ssize_t sl_size;
        int64_t sl_int64;
        uint64_t sl_uint64;
    };
} PySlot;

#define PySlot_OPTIONAL 0x0001
#define PySlot_STATIC 0x0002
#define PySlot_INTPTR 0x0004

#define PySlot_DATA(NAME, VALUE) {.sl_id = (NAME), .sl_flags = PySlot_INTPTR, .sl_ptr = (void *)(VALUE)}
#define PySlot_FUNC(NAME, VALUE) {.sl_id = (NAME), .sl_func = (_Py_funcptr_t)(VALUE)}
#define PySlot_SIZE(NAME, VALUE) {.sl_id = (NAME), .sl_size = (Py_ssize_t)(VALUE)}
#define PySlot_INT64(NAME, VALUE) {.sl_id = (NAME), .sl_int64 = (int64_t)(VALUE)}
#define PySlot_UINT64(NAME, VALUE) {.sl_id = (NAME), .sl_uint64 = (uint64_t)(VALUE)}
#define PySlot_STATIC_DATA(NAME, VALUE) {.sl_id = (NAME), .sl_flags = PySlot_STATIC, .sl_ptr = (VALUE)}
#define PySlot_END {0, 0, {0}, {0}}
/* For C++ before designated initializers. */
#define PySlot_PTR(NAME, VALUE) {(NAME), PySlot_INTPTR, {0}, {(void *)(VALUE)}}
#define PySlot_PTR_STATIC(NAME, VALUE) {(NAME), PySlot_INTPTR | PySlot_STATIC, {0}, {(void *)(VALUE)}}

/* The slots of modules, and four of types, had other numbers before 3.15,
 * which PyModuleDef_Slot and PyType_Slot arrays may still use. */
#if !defined(Py_LIMITED_API) || Py_LIMITED_API + 0 >= 0x030f0000
#define _Py_SLOT_COMPAT_VALUE(OLD, NEW) NEW
#else
#define _Py_SLOT_COMPAT_VALUE(OLD, NEW) OLD
#endif
#define Py_mod_create _Py_SLOT_COMPAT_VALUE(1, 84)
#define Py_mod_exec _Py_SLOT_COMPAT_VALUE(2, 85)
#define Py_mod_multiple_interpreters _Py_SLOT_COMPAT_VALUE(3, 86)
#define Py_mod_gil _Py_SLOT_COMPAT_VALUE(4, 87)
#define Py_slot_subslots 92
#define Py_tp_slots 93
#define Py_mod_slots 94
#define Py_tp_name 95
#define Py_tp_basicsize 96
#define Py_tp_extra_basicsize 97
#define Py_tp_itemsize 98
#define Py_tp_flags 99
#define Py_mod_name 100
#define Py_mod_doc 101
#define Py_mod_state_size 102
#define Py_mod_methods 103
#define Py_mod_state_traverse 104
#define Py_mod_state_clear 105
#define Py_mod_state_free 106
#define Py_tp_metaclass 107
#define Py_tp_module 108
#define Py_mod_abi 109
#define Py_mod_token 110
#define Py_slot_invalid 0xffff

/* What an extension was compiled for (Py_mod_abi). */
typedef struct PyABIInfo {
    uint8_t abiinfo_major_version;
    uint8_t abiinfo_minor_version;
    uint16_t flags;
    uint32_t build_version;
    uint32_t abi_version;
} PyABIInfo;
#define PyABIInfo_STABLE 0x0001
#define PyABIInfo_GIL 0x0002
#define PyABIInfo_FREETHREADED 0x0004
#define PyABIInfo_INTERNAL 0x0008
#define PyABIInfo_FREETHREADING_AGNOSTIC (PyABIInfo_GIL | PyABIInfo_FREETHREADED)
#ifdef Py_LIMITED_API
#define _PyABIInfo_DEFAULT_FLAG_STABLE PyABIInfo_STABLE
#if Py_LIMITED_API == 3
#define PyABIInfo_DEFAULT_ABI_VERSION 0x03020000
#else
#define PyABIInfo_DEFAULT_ABI_VERSION Py_LIMITED_API
#endif
#else
#define _PyABIInfo_DEFAULT_FLAG_STABLE 0
#define PyABIInfo_DEFAULT_ABI_VERSION PY_VERSION_HEX
#endif
#if defined(Py_LIMITED_API) && defined(_Py_OPAQUE_PYOBJECT)
#define _PyABIInfo_DEFAULT_FLAG_FT PyABIInfo_FREETHREADING_AGNOSTIC
#elif defined(Py_GIL_DISABLED)
#define _PyABIInfo_DEFAULT_FLAG_FT PyABIInfo_FREETHREADED
#else
#define _PyABIInfo_DEFAULT_FLAG_FT PyABIInfo_GIL
#endif
#define PyABIInfo_DEFAULT_FLAGS (_PyABIInfo_DEFAULT_FLAG_STABLE | _PyABIInfo_DEFAULT_FLAG_FT)
#define _PyABIInfo_DEFAULT {1, 0, PyABIInfo_DEFAULT_FLAGS, PY_VERSION_HEX, PyABIInfo_DEFAULT_ABI_VERSION}
#define PyABIInfo_VAR(NAME) static PyABIInfo NAME = _PyABIInfo_DEFAULT

typedef struct PyModuleDef_Slot {
    int slot;
    void *value;
} PyModuleDef_Slot;

typedef struct PyModuleDef {
    PyModuleDef_Base m_base;
    const char *m_name;
    const char *m_doc;
    Py_ssize_t m_size;
    PyMethodDef *m_methods;
    PyModuleDef_Slot *m_slots;
    void *m_traverse;
    void *m_clear;
    void *m_free;
} PyModuleDef;

/* ---- Type-object subsystem (compile-level surface) -------------------------
 * Standard CPython type-object layout, expressed over pcc's PyObject/
 * PyVarObject. This is the HEADER part of the type-object milestone; the
 * runtime side (PyType_Ready, tp_* slot dispatch, and linkage of these static
 * PyTypeObjects to pcc's type_tag type system) is a separate runtime task.
 * numpy declares PyArray_Type, all scalar types, and dtype types through this
 * surface, so it must parse before numpy's C core can compile. */
typedef struct _typeobject PyTypeObject;
typedef PyObject *(*PyCMethod)(PyObject *, PyTypeObject *, PyObject *const *,
                               Py_ssize_t, PyObject *);

typedef PyObject *(*unaryfunc)(PyObject *);
typedef PyObject *(*binaryfunc)(PyObject *, PyObject *);
typedef PyObject *(*ternaryfunc)(PyObject *, PyObject *, PyObject *);
typedef int (*inquiry)(PyObject *);
typedef Py_ssize_t (*lenfunc)(PyObject *);
typedef PyObject *(*ssizeargfunc)(PyObject *, Py_ssize_t);
typedef PyObject *(*ssizessizeargfunc)(PyObject *, Py_ssize_t, Py_ssize_t);
typedef int (*ssizeobjargproc)(PyObject *, Py_ssize_t, PyObject *);
typedef int (*ssizessizeobjargproc)(PyObject *, Py_ssize_t, Py_ssize_t, PyObject *);
typedef int (*objobjargproc)(PyObject *, PyObject *, PyObject *);
typedef int (*objobjproc)(PyObject *, PyObject *);
typedef int (*visitproc)(PyObject *, void *);
typedef int (*traverseproc)(PyObject *, visitproc, void *);
typedef void (*freefunc)(void *);
typedef void (*destructor)(PyObject *);
typedef PyObject *(*getattrfunc)(PyObject *, char *);
typedef PyObject *(*getattrofunc)(PyObject *, PyObject *);
typedef int (*setattrfunc)(PyObject *, char *, PyObject *);
typedef int (*setattrofunc)(PyObject *, PyObject *, PyObject *);
typedef PyObject *(*reprfunc)(PyObject *);
typedef Py_hash_t (*hashfunc)(PyObject *);
typedef PyObject *(*richcmpfunc)(PyObject *, PyObject *, int);
typedef PyObject *(*getiterfunc)(PyObject *);
typedef PyObject *(*iternextfunc)(PyObject *);
typedef PyObject *(*descrgetfunc)(PyObject *, PyObject *, PyObject *);
typedef int (*descrsetfunc)(PyObject *, PyObject *, PyObject *);
typedef int (*initproc)(PyObject *, PyObject *, PyObject *);
typedef PyObject *(*newfunc)(PyTypeObject *, PyObject *, PyObject *);
typedef PyObject *(*allocfunc)(PyTypeObject *, Py_ssize_t);
typedef PyObject *(*getter)(PyObject *, void *);
typedef int (*setter)(PyObject *, PyObject *, void *);
typedef PyObject *(*vectorcallfunc)(PyObject *, PyObject *const *, size_t, PyObject *);

/* The C-function object (numpy's compiled_base.c casts to it as
 * `PyCFunctionObject *new = (PyCFunctionObject *)obj` and reads new->m_ml->...;
 * leaving it undeclared cascades into "undeclared identifier 'new'"). Layout
 * matches CPython's prefix through m_ml/m_self so field reads resolve. */
typedef struct {
    PyObjectHeader ob_base;
    PyMethodDef *m_ml;
    PyObject *m_self;
    PyObject *m_module;
    PyObject *m_weakreflist; /* no reference in a function compiled by pcc */
    vectorcallfunc vectorcall;
} PyCFunctionObject;

typedef int (*getbufferproc)(PyObject *, Py_buffer *, int);
typedef void (*releasebufferproc)(PyObject *, Py_buffer *);
typedef PySendResult (*sendfunc)(PyObject *, PyObject *, PyObject **);

typedef struct PyMemberDef {
    const char *name;
    int type;
    Py_ssize_t offset;
    int flags;
    const char *doc;
} PyMemberDef;

/* Member type codes and flags; <structmember.h> has the older names. */
#define Py_T_SHORT 0
#define Py_T_INT 1
#define Py_T_LONG 2
#define Py_T_FLOAT 3
#define Py_T_DOUBLE 4
#define Py_T_STRING 5
#define Py_T_CHAR 7
#define Py_T_BYTE 8
#define Py_T_UBYTE 9
#define Py_T_USHORT 10
#define Py_T_UINT 11
#define Py_T_ULONG 12
#define Py_T_STRING_INPLACE 13
#define Py_T_BOOL 14
#define Py_T_OBJECT_EX 16
#define Py_T_LONGLONG 17
#define Py_T_ULONGLONG 18
#define Py_T_PYSSIZET 19
#define Py_READONLY 1
#define Py_AUDIT_READ 2
#define Py_RELATIVE_OFFSET 8

typedef struct PyGetSetDef {
    const char *name;
    getter get;
    setter set;
    const char *doc;
    void *closure;
} PyGetSetDef;

typedef struct PyNumberMethods {
    binaryfunc nb_add, nb_subtract, nb_multiply, nb_remainder, nb_divmod;
    ternaryfunc nb_power;
    unaryfunc nb_negative, nb_positive, nb_absolute;
    inquiry nb_bool;
    unaryfunc nb_invert;
    binaryfunc nb_lshift, nb_rshift, nb_and, nb_xor, nb_or;
    unaryfunc nb_int, nb_reserved, nb_float;
    binaryfunc nb_inplace_add, nb_inplace_subtract, nb_inplace_multiply,
        nb_inplace_remainder;
    ternaryfunc nb_inplace_power;
    binaryfunc nb_inplace_lshift, nb_inplace_rshift, nb_inplace_and,
        nb_inplace_xor, nb_inplace_or;
    binaryfunc nb_floor_divide, nb_true_divide,
        nb_inplace_floor_divide, nb_inplace_true_divide;
    unaryfunc nb_index;
    binaryfunc nb_matrix_multiply, nb_inplace_matrix_multiply;
} PyNumberMethods;

typedef struct PySequenceMethods {
    lenfunc sq_length;
    binaryfunc sq_concat;
    ssizeargfunc sq_repeat, sq_item;
    void *was_sq_slice;
    ssizeobjargproc sq_ass_item;
    void *was_sq_ass_slice;
    objobjproc sq_contains;
    binaryfunc sq_inplace_concat;
    ssizeargfunc sq_inplace_repeat;
} PySequenceMethods;

typedef struct PyMappingMethods {
    lenfunc mp_length;
    binaryfunc mp_subscript;
    objobjargproc mp_ass_subscript;
} PyMappingMethods;

typedef struct PyAsyncMethods {
    unaryfunc am_await, am_aiter, am_anext;
    sendfunc am_send;
} PyAsyncMethods;

typedef struct PyBufferProcs {
    getbufferproc bf_getbuffer;
    releasebufferproc bf_releasebuffer;
} PyBufferProcs;

struct _typeobject {
    PyVarObject ob_base;
    const char *tp_name;
    Py_ssize_t tp_basicsize, tp_itemsize;
    destructor tp_dealloc;
    Py_ssize_t tp_vectorcall_offset;
    getattrfunc tp_getattr;
    setattrfunc tp_setattr;
    PyAsyncMethods *tp_as_async;
    reprfunc tp_repr;
    PyNumberMethods *tp_as_number;
    PySequenceMethods *tp_as_sequence;
    PyMappingMethods *tp_as_mapping;
    hashfunc tp_hash;
    ternaryfunc tp_call;
    reprfunc tp_str;
    getattrofunc tp_getattro;
    setattrofunc tp_setattro;
    PyBufferProcs *tp_as_buffer;
    unsigned long tp_flags;
    const char *tp_doc;
    traverseproc tp_traverse;
    inquiry tp_clear;
    richcmpfunc tp_richcompare;
    Py_ssize_t tp_weaklistoffset;
    getiterfunc tp_iter;
    iternextfunc tp_iternext;
    PyMethodDef *tp_methods;
    PyMemberDef *tp_members;
    PyGetSetDef *tp_getset;
    PyTypeObject *tp_base;
    PyObject *tp_dict;
    descrgetfunc tp_descr_get;
    descrsetfunc tp_descr_set;
    Py_ssize_t tp_dictoffset;
    initproc tp_init;
    allocfunc tp_alloc;
    newfunc tp_new;
    freefunc tp_free;
    inquiry tp_is_gc;
    PyObject *tp_bases;
    PyObject *tp_mro;
    PyObject *tp_cache;
    void *tp_subclasses;
    PyObject *tp_weaklist;
    destructor tp_del;
    unsigned int tp_version_tag;
    destructor tp_finalize;
    vectorcallfunc tp_vectorcall;
};

typedef struct _heaptypeobject {
    PyTypeObject ht_type;
    PyAsyncMethods as_async;
    PyNumberMethods as_number;
    PyMappingMethods as_mapping;
    PySequenceMethods as_sequence;
    PyBufferProcs as_buffer;
    PyObject *ht_name, *ht_slots, *ht_qualname;
    void *ht_token;
    PyObject *ht_module;
    char *_ht_tpname;
    void *_spec_cache_getitem;
} PyHeapTypeObject;

typedef struct PyType_Slot {
    int slot;
    void *pfunc;
} PyType_Slot;

typedef struct PyType_Spec {
    const char *name;
    int basicsize;
    int itemsize;
    unsigned int flags;
    PyType_Slot *slots;
} PyType_Spec;

/* CPython's numbers, on which pcc/runtime/py/py_capi_slots_runtime.py and
 * PyType_GetSlot key. */
#define Py_bf_getbuffer _Py_SLOT_COMPAT_VALUE(1, 88)
#define Py_bf_releasebuffer _Py_SLOT_COMPAT_VALUE(2, 89)
#define Py_mp_ass_subscript _Py_SLOT_COMPAT_VALUE(3, 90)
#define Py_mp_length _Py_SLOT_COMPAT_VALUE(4, 91)
#define Py_mp_subscript 5
#define Py_slot_end 0
#define Py_nb_absolute 6
#define Py_nb_add 7
#define Py_nb_and 8
#define Py_nb_bool 9
#define Py_nb_divmod 10
#define Py_nb_float 11
#define Py_nb_floor_divide 12
#define Py_nb_index 13
#define Py_nb_inplace_add 14
#define Py_nb_inplace_and 15
#define Py_nb_inplace_floor_divide 16
#define Py_nb_inplace_lshift 17
#define Py_nb_inplace_multiply 18
#define Py_nb_inplace_or 19
#define Py_nb_inplace_power 20
#define Py_nb_inplace_remainder 21
#define Py_nb_inplace_rshift 22
#define Py_nb_inplace_subtract 23
#define Py_nb_inplace_true_divide 24
#define Py_nb_inplace_xor 25
#define Py_nb_int 26
#define Py_nb_invert 27
#define Py_nb_lshift 28
#define Py_nb_multiply 29
#define Py_nb_negative 30
#define Py_nb_or 31
#define Py_nb_positive 32
#define Py_nb_power 33
#define Py_nb_remainder 34
#define Py_nb_rshift 35
#define Py_nb_subtract 36
#define Py_nb_true_divide 37
#define Py_nb_xor 38
#define Py_sq_concat 40
#define Py_sq_inplace_concat 42
#define Py_sq_inplace_repeat 43
#define Py_sq_repeat 46
#define Py_tp_getattr 57
#define Py_tp_is_gc 61
#define Py_tp_setattr 68
#define Py_nb_matrix_multiply 75
#define Py_nb_inplace_matrix_multiply 76
#define Py_tp_vectorcall 82
#define Py_sq_ass_item 39
#define Py_sq_contains 41
#define Py_sq_item 44
#define Py_sq_length 45
#define Py_tp_alloc 47
#define Py_tp_base 48
#define Py_tp_bases 49
#define Py_tp_call 50
#define Py_tp_clear 51
#define Py_tp_dealloc 52
#define Py_tp_del 53
#define Py_tp_descr_get 54
#define Py_tp_descr_set 55
#define Py_tp_doc 56
#define Py_tp_getattro 58
#define Py_tp_hash 59
#define Py_tp_init 60
#define Py_tp_iter 62
#define Py_tp_iternext 63
#define Py_tp_methods 64
#define Py_tp_new 65
#define Py_tp_repr 66
#define Py_tp_richcompare 67
#define Py_tp_setattro 69
#define Py_tp_str 70
#define Py_tp_traverse 71
#define Py_tp_members 72
#define Py_tp_getset 73
#define Py_tp_free 74
#define Py_am_await 77
#define Py_am_aiter 78
#define Py_am_anext 79
#define Py_tp_finalize 80
#define Py_am_send 81
#define Py_tp_token 83
#define Py_TP_USE_SPEC NULL

#define METH_VARARGS 0x0001
/* PyInit must stay EXPORTED so the no-libpython loader's dlsym finds it. numpy
 * compiles with -fvisibility=hidden, which would otherwise hide PyInit; mirror
 * CPython by forcing default visibility (+ extern "C" for C++ modules so the
 * symbol name is not mangled). */
#ifndef PyMODINIT_FUNC
#ifdef __cplusplus
#define PyMODINIT_FUNC extern "C" __attribute__((visibility("default"))) PyObject *
#else
#define PyMODINIT_FUNC __attribute__((visibility("default"))) PyObject *
#endif
#endif
#ifndef PyMODEXPORT_FUNC
#ifdef __cplusplus
#define PyMODEXPORT_FUNC extern "C" __attribute__((visibility("default"))) PySlot *
#else
#define PyMODEXPORT_FUNC __attribute__((visibility("default"))) PySlot *
#endif
#endif
#define PYTHON_API_VERSION 1013

#define PyBUF_SIMPLE 0
#define PyBUF_WRITABLE 0x0001
#define PyBUF_FORMAT 0x0004
#define PyBUF_ND 0x0008
#define PyBUF_STRIDES (0x0010 | PyBUF_ND)
#define PyBUF_C_CONTIGUOUS (0x0020 | PyBUF_STRIDES)
#define PyBUF_F_CONTIGUOUS (0x0040 | PyBUF_STRIDES)
#define PyBUF_ANY_CONTIGUOUS (0x0080 | PyBUF_STRIDES)
#define PyBUF_INDIRECT (0x0100 | PyBUF_STRIDES)
#define PyBUF_CONTIG (PyBUF_ND | PyBUF_WRITABLE)
#define PyBUF_CONTIG_RO PyBUF_ND
#define PyBUF_STRIDED (PyBUF_STRIDES | PyBUF_WRITABLE)
#define PyBUF_STRIDED_RO PyBUF_STRIDES
#define PyBUF_RECORDS (PyBUF_STRIDES | PyBUF_WRITABLE | PyBUF_FORMAT)
#define PyBUF_RECORDS_RO (PyBUF_STRIDES | PyBUF_FORMAT)
#define PyBUF_FULL (PyBUF_INDIRECT | PyBUF_WRITABLE | PyBUF_FORMAT)
#define PyBUF_FULL_RO (PyBUF_INDIRECT | PyBUF_FORMAT)
#define PyBUF_READ 0x0100
#define PyBUF_WRITE 0x0200
#define PY_VECTORCALL_ARGUMENTS_OFFSET (((size_t)1) << (8 * sizeof(size_t) - 1))

#define Py_LT 0
#define Py_LE 1
#define Py_EQ 2
#define Py_NE 3
#define Py_GT 4
#define Py_GE 5

typedef enum PyLockStatus { PY_LOCK_FAILURE = 0, PY_LOCK_ACQUIRED = 1, PY_LOCK_INTR } PyLockStatus;
#include "pythread.h"

/* Object access macros, mapped to pcc shim functions (pcc's header uses
 * refcount/type_tag, not CPython's ob_refcnt/ob_type; the shim runtime maps
 * type_tag -> PyTypeObject). Declarations suffice for the C-extension compile;
 * the runtime impls are the type-object-model linkage (L3.5). */
PyTypeObject *pcc_capi_type(PyObject *o);
PyTypeObject **pcc_capi_type_addr(PyObject *o);
void pcc_capi_set_type(PyObject *o, PyTypeObject *t);
int pcc_capi_typecheck(PyObject *o, PyTypeObject *t);
Py_ssize_t pcc_capi_size(PyObject *o);
void pcc_capi_set_size(PyObject *o, Py_ssize_t size);
#ifndef Py_TYPE
#define Py_TYPE(o) (*pcc_capi_type_addr((PyObject *)(o)))
#endif
#ifndef Py_SIZE
#define Py_SIZE(o) pcc_capi_size((PyObject *)(o))
#endif
#ifndef Py_SET_TYPE
#define Py_SET_TYPE(o, t) pcc_capi_set_type((PyObject *)(o), (t))
#endif
#ifndef Py_SET_SIZE
#define Py_SET_SIZE(o, s) pcc_capi_set_size((PyObject *)(o), (s))
#endif
#ifndef Py_IS_TYPE
#define Py_IS_TYPE(o, t) (Py_TYPE(o) == (t))
#endif
#ifndef PyObject_TypeCheck
#define PyObject_TypeCheck(o, t) pcc_capi_typecheck((PyObject *)(o), (t))
#endif

/* type/slice identity checks (numpy uses these widely). */
#ifndef PyType_Check
#define PyType_Check(op) PyObject_TypeCheck((op), &PyType_Type)
#define PyType_CheckExact(op) (Py_TYPE(op) == &PyType_Type)
#endif
#ifndef PySlice_Check
#define PySlice_Check(op) (Py_TYPE(op) == &PySlice_Type)
#endif
#ifndef PyCFunction_Check
#define PyCFunction_Check(op) (Py_TYPE(op) == &PyCFunction_Type)
#define PyCFunction_GET_FUNCTION(op) (((PyCFunctionObject *)(op))->m_ml->ml_meth)
#define PyCFunction_GET_SELF(op) (((PyCFunctionObject *)(op))->m_self)
#define PyCFunction_GET_FLAGS(op) (((PyCFunctionObject *)(op))->m_ml->ml_flags)
#endif

/* RecursionError, and 1, when this thread has little of its stack left. No
 * depth is counted, so there is nothing to leave. */
int Py_EnterRecursiveCall(const char *where);
void Py_LeaveRecursiveCall(void);
#define Py_LeaveRecursiveCall() ((void)0)

/* Builtin type objects (extern; provided by the pcc C-API runtime). */
extern PyTypeObject PyType_Type, PyBaseObject_Type, PyTuple_Type, PyList_Type,
    PyDict_Type, PyUnicode_Type, PyLong_Type, PyFloat_Type, PyBool_Type,
    PyBytes_Type, PyByteArray_Type, PySet_Type, PyFrozenSet_Type, PySlice_Type,
    PyRange_Type, PyComplex_Type, PyModule_Type, PyFunction_Type, PyCFunction_Type,
    PyMemberDescr_Type, PyGetSetDescr_Type, PyMethodDescr_Type, PyWrapperDescr_Type,
    PyClassMethodDescr_Type, PyInstanceMethod_Type,
    PyDictProxy_Type, PyMemoryView_Type, PyEllipsis_Type;

/* --- numpy full-core long-tail C-API decls (B-P0-PKG, 2026-05-29). */
PyObject *_PyDict_GetItem_KnownHash(PyObject *mp, PyObject *key, Py_hash_t hash);
int PyDict_Merge(PyObject *a, PyObject *b, int override);
int PyDict_Update(PyObject *target, PyObject *source);
PyObject *PyDict_Copy(PyObject *mp);
/* frozendict. The PyDict functions that only read accept one as well. */
extern PyTypeObject PyFrozenDict_Type;
PyObject *PyFrozenDict_New(PyObject *iterable);
#define PyFrozenDict_CheckExact(op) Py_IS_TYPE((op), &PyFrozenDict_Type)
#define PyFrozenDict_Check(op) PyObject_TypeCheck((op), &PyFrozenDict_Type)
#define PyAnyDict_CheckExact(op) (PyDict_CheckExact(op) || PyFrozenDict_CheckExact(op))
#define PyAnyDict_Check(op) (PyDict_Check(op) || PyFrozenDict_Check(op))
PyObject *PyDictProxy_New(PyObject *mapping);
PyObject *PySlice_New(PyObject *start, PyObject *stop, PyObject *step);
int PySlice_GetIndices(PyObject *r, Py_ssize_t length,
                       Py_ssize_t *start, Py_ssize_t *stop, Py_ssize_t *step);
int PySlice_GetIndicesEx(PyObject *r, Py_ssize_t length, Py_ssize_t *start,
                         Py_ssize_t *stop, Py_ssize_t *step, Py_ssize_t *slicelen);
int PySlice_Unpack(PyObject *slice, Py_ssize_t *start, Py_ssize_t *stop, Py_ssize_t *step);
PyObject *PyUnicode_Format(PyObject *format, PyObject *args);
PyObject *PyUnicode_AsLatin1String(PyObject *unicode);
PyObject *PyContextVar_New(const char *name, PyObject *def);
PyObject *PyModuleDef_Init(PyModuleDef *def);
double PyOS_string_to_double(const char *s, char **endptr, PyObject *overflow_exc);
#define Py_DTSF_SIGN 0x01
#define Py_DTSF_ADD_DOT_0 0x02
#define Py_DTSF_ALT 0x04
#define Py_DTSF_NO_NEG_0 0x08
#define Py_DTST_FINITE 0
#define Py_DTST_INFINITE 1
#define Py_DTST_NAN 2
char *PyOS_double_to_string(double value, char code, int precision, int flags, int *type);
unsigned long PyType_GetFlags(PyTypeObject *type);
/* CPython's non-limited object.h defines this inline; there is no symbol. */
static inline int PyType_HasFeature(PyTypeObject *type, unsigned long feature) {
    return (PyType_GetFlags(type) & feature) != 0;
}
void *PyType_GetSlot(PyTypeObject *type, int slot);
int PyArg_UnpackTuple(PyObject *args, const char *name, Py_ssize_t min,
                       Py_ssize_t max, ...);
PyObject *_PyObject_GC_New(PyTypeObject *type);
PyVarObject *_PyObject_GC_NewVar(PyTypeObject *type, Py_ssize_t nitems);
void _Py_NewReference(PyObject *op);
int _PyTrash_defer(PyObject *op);
/* Only the actual tp_dealloc can defer. The existing per-thread deallocation
 * queue resumes it when the outermost destructor returns. */
#define Py_TRASHCAN_BEGIN(op, dealloc) do { \
    if (Py_TYPE(op)->tp_dealloc == (destructor)(dealloc) && _PyTrash_defer((PyObject *)(op))) break;
#define Py_TRASHCAN_END } while (0);
#define Py_UNREACHABLE() Py_FatalError("unreachable code")
int PyObject_GC_IsTracked(PyObject *op);
void PyObject_GC_Track(void *op);
void PyObject_GC_UnTrack(void *op);
void PyObject_GC_Del(void *op);
void PyObject_CallFinalizer(PyObject *self);
int PyObject_CallFinalizerFromDealloc(PyObject *self);
int PyObject_GC_IsFinalized(PyObject *op);
#ifndef PyObject_GC_New
#define PyObject_GC_New(type, typeobj) ((type *)_PyObject_GC_New(typeobj))
#endif
#define PyObject_GC_NewVar(type, typeobj, n) ((type *)_PyObject_GC_NewVar((typeobj), (n)))

/* A descriptor's d_type is its declaring class. Py_TYPE returns the
 * descriptor type using the runtime's separate builtin type slot. */
typedef struct {
    PyObjectHeader ob_base;
    PyTypeObject *d_type;
    PyObject *d_name;
    PyObject *d_qualname;
} PyDescrObject;
typedef struct { PyDescrObject d_common; PyMethodDef *d_method; } PyMethodDescrObject;
typedef struct { PyDescrObject d_common; PyMemberDef *d_member; } PyMemberDescrObject;
typedef struct { PyDescrObject d_common; PyGetSetDef *d_getset; } PyGetSetDescrObject;
/* Access tuple elements through the runtime accessors. */
typedef struct {
    PyObjectHeader ob_base;
    Py_ssize_t ob_size;
    PyObject *ob_item[1];
} PyTupleObject;

/* The values of Py_mod_gil and Py_mod_multiple_interpreters. */
#ifndef Py_MOD_GIL_USED
#define Py_MOD_GIL_USED ((void *)0)
#define Py_MOD_GIL_NOT_USED ((void *)1)
#define Py_MOD_MULTIPLE_INTERPRETERS_NOT_SUPPORTED ((void *)0)
#define Py_MOD_MULTIPLE_INTERPRETERS_SUPPORTED ((void *)1)
#define Py_MOD_PER_INTERPRETER_GIL_SUPPORTED ((void *)2)
#endif
#if !defined(Py_LIMITED_API) && defined(Py_GIL_DISABLED)
extern int PyUnstable_Module_SetGIL(PyObject *module, void *gil);
#endif
#ifndef _Py_TPFLAGS_HAVE_VECTORCALL
#define _Py_TPFLAGS_HAVE_VECTORCALL (1UL << 11)
#endif
#ifndef PyObject_INIT
#define PyObject_INIT(op, typeobj) (Py_SET_TYPE((PyObject *)(op), (typeobj)), (op))
#endif

/* C-function object accessors (numpy reads m_ml/m_self off PyCFunctionObject). */
PyObject *PyCFunction_New(PyMethodDef *method, PyObject *self);
PyObject *PyCFunction_NewEx(PyMethodDef *method, PyObject *self, PyObject *module);
PyCFunction PyCFunction_GetFunction(PyObject *op);
PyObject *PyCFunction_GetSelf(PyObject *op);
int PyCFunction_GetFlags(PyObject *op);
PyObject *PyCFunction_Call(PyObject *callable, PyObject *args, PyObject *kwds);

/* Thread-state surface (numpy uses Py_BEGIN/END_ALLOW_THREADS for slow ops). */
typedef struct PyThreadState PyThreadState;
PyThreadState *PyEval_SaveThread(void);
void PyEval_RestoreThread(PyThreadState *tstate);
#define Py_BEGIN_ALLOW_THREADS { PyThreadState *_save; _save = PyEval_SaveThread();
#define Py_END_ALLOW_THREADS PyEval_RestoreThread(_save); }
#define Py_BLOCK_THREADS PyEval_RestoreThread(_save);
#define Py_UNBLOCK_THREADS _save = PyEval_SaveThread();

PyObject *PyImport_Import(PyObject *name);
PyObject *PyImport_GetModuleDict(void);
PyObject *PyImport_GetModule(PyObject *name);
PyObject *PyImport_ReloadModule(PyObject *module);
PyObject *PyImport_AddModuleRef(const char *name);
PyObject *PyImport_ImportModuleLevelObject(PyObject *name, PyObject *globals, PyObject *locals,
                                           PyObject *fromlist, int level);
PyObject *PyImport_ImportModuleLevel(const char *name, PyObject *globals, PyObject *locals,
                                     PyObject *fromlist, int level);
/* 'O&' arg-parse converter return code requesting cleanup (CPython value). */
#ifndef Py_CLEANUP_SUPPORTED
#define Py_CLEANUP_SUPPORTED 0x20000
#endif

/* exception/eval helpers used by numpy core */
void PyErr_NormalizeException(PyObject **exc, PyObject **val, PyObject **tb);
PyObject *PyEval_GetBuiltins(void);
PyObject *PyEval_GetFrameGlobals(void);
PyObject *PyEval_GetFrameLocals(void);
PyObject *PyEval_GetFrameBuiltins(void);
void PyException_SetCause(PyObject *self, PyObject *cause);
void PyException_SetContext(PyObject *self, PyObject *context);
int PyExceptionClass_Check(PyObject *obj);
int PyExceptionInstance_Check(PyObject *obj);
PyObject *PyException_GetTraceback(PyObject *self);
int PyException_SetTraceback(PyObject *self, PyObject *tb);
PyObject *PyException_GetCause(PyObject *self);
PyObject *PyException_GetContext(PyObject *self);
PyObject *PyException_GetArgs(PyObject *self);
void PyException_SetArgs(PyObject *self, PyObject *args);
int PyObject_AsFileDescriptor(PyObject *o);
int PyType_Ready(PyTypeObject *type);
void PyType_Modified(PyTypeObject *type);
PyObject *PyType_FromSpec(PyType_Spec *spec);
PyObject *PyType_FromSpecWithBases(PyType_Spec *spec, PyObject *bases);
PyObject *PyType_FromMetaclass(PyTypeObject *metaclass, PyObject *module, PyType_Spec *spec,
                               PyObject *bases);
PyObject *PyType_GetName(PyTypeObject *type);
PyObject *PyType_GetQualName(PyTypeObject *type);
PyObject *PyType_GetModuleName(PyTypeObject *type);
PyObject *PyType_GetFullyQualifiedName(PyTypeObject *type);
PyObject *PyType_GetDict(PyTypeObject *type);
/* Borrow the raw attribute from the first defining class in the MRO. */
PyObject *_PyType_Lookup(PyTypeObject *type, PyObject *name);
PyObject *PyType_FromModuleAndSpec(
    PyObject *module,
    PyType_Spec *spec,
    PyObject *bases
);
PyObject *PyType_GetModule(PyTypeObject *type);
void *PyType_GetModuleState(PyTypeObject *type);
PyObject *PyType_GetModuleByDef(PyTypeObject *type, PyModuleDef *def);
PyObject *PyType_FromSlots(const PySlot *slots);
int PyType_Freeze(PyTypeObject *type);
int PyType_GetBaseByToken(PyTypeObject *type, void *token, PyTypeObject **result);
PyObject *PyType_GetModuleByToken(PyTypeObject *type, const void *token);
Py_ssize_t PyType_GetTypeDataSize(PyTypeObject *type);
void *PyObject_GetTypeData(PyObject *obj, PyTypeObject *type);
int PyABIInfo_Check(PyABIInfo *info, const char *module_name);
PyObject *PyModule_FromSlotsAndSpec(const PySlot *slots, PyObject *spec);
int PyModule_Exec(PyObject *module);
int PyModule_ExecDef(PyObject *module, PyModuleDef *def);
int PyModule_GetToken(PyObject *module, void **result);
int PyModule_GetStateSize(PyObject *module, Py_ssize_t *result);
/* As without the suffix, but the references they give are borrowed. */
int PyType_GetBaseByToken_DuringGC(PyTypeObject *type, void *token, PyTypeObject **result);
PyObject *PyType_GetModule_DuringGC(PyTypeObject *type);
void *PyType_GetModuleState_DuringGC(PyTypeObject *type);
PyObject *PyType_GetModuleByToken_DuringGC(PyTypeObject *type, const void *token);
void *PyObject_GetTypeData_DuringGC(PyObject *obj, PyTypeObject *type);
void *PyModule_GetState_DuringGC(PyObject *module);
int PyModule_GetToken_DuringGC(PyObject *module, void **result);
PyObject *PyType_GenericNew(PyTypeObject *type, PyObject *args, PyObject *kwds);
PyObject *PyType_GenericAlloc(PyTypeObject *type, Py_ssize_t nitems);

/* tp_flags bits (CPython values) */
#define Py_TPFLAGS_DEFAULT 0UL
/* Ignored since 3.8: tp_finalize is used whenever it is set. */
#define Py_TPFLAGS_HAVE_FINALIZE (1UL << 0)
#define Py_TPFLAGS_MANAGED_DICT (1UL << 4)
#define Py_TPFLAGS_SEQUENCE (1UL << 5)
#define Py_TPFLAGS_MAPPING (1UL << 6)
#define Py_TPFLAGS_DISALLOW_INSTANTIATION (1UL << 7)
#define Py_TPFLAGS_IMMUTABLETYPE (1UL << 8)
#define Py_TPFLAGS_HEAPTYPE (1UL << 9)
#define Py_TPFLAGS_BASETYPE (1UL << 10)
#define Py_TPFLAGS_READY (1UL << 12)
#define Py_TPFLAGS_READYING (1UL << 13)
#define Py_TPFLAGS_HAVE_GC (1UL << 14)
#define PyType_IS_GC(type) PyType_HasFeature((type), Py_TPFLAGS_HAVE_GC)
#define Py_TPFLAGS_HAVE_VERSION_TAG (1UL << 18)
#define Py_TPFLAGS_IS_ABSTRACT (1UL << 20)
#define Py_TPFLAGS_LONG_SUBCLASS (1UL << 24)
/* pcc-private: tp_dealloc only releases extension payload fields; pcc frees
 * the object body through pcc_gc_free_object_memory after the hook returns. */
#define PCC_TPFLAGS_MANAGED_DEALLOC (1UL << 62)
#define Py_TPFLAGS_LIST_SUBCLASS (1UL << 25)
#define Py_TPFLAGS_TUPLE_SUBCLASS (1UL << 26)
#define Py_TPFLAGS_BYTES_SUBCLASS (1UL << 27)
#define Py_TPFLAGS_UNICODE_SUBCLASS (1UL << 28)
#define Py_TPFLAGS_DICT_SUBCLASS (1UL << 29)
#define Py_TPFLAGS_BASE_EXC_SUBCLASS (1UL << 30)
#define Py_TPFLAGS_TYPE_SUBCLASS (1UL << 31)

/* PyMethodDef ml_flags bits */
#define METH_VARARGS 0x0001
#define METH_KEYWORDS 0x0002
#define METH_NOARGS 0x0004
#define METH_O 0x0008
#define METH_CLASS 0x0010
#define METH_STATIC 0x0020
#define METH_COEXIST 0x0040
#define METH_FASTCALL 0x0080
#define METH_METHOD 0x0200

/* buffer-protocol request flags */
#define PyBUF_SIMPLE 0
#define PyBUF_WRITABLE 0x0001
#define PyBUF_WRITEABLE PyBUF_WRITABLE
#define PyBUF_FORMAT 0x0004
#define PyBUF_ND 0x0008
#define PyBUF_STRIDES (0x0010 | PyBUF_ND)
#define PyBUF_C_CONTIGUOUS (0x0020 | PyBUF_STRIDES)
#define PyBUF_F_CONTIGUOUS (0x0040 | PyBUF_STRIDES)
#define PyBUF_ANY_CONTIGUOUS (0x0080 | PyBUF_STRIDES)
#define PyBUF_INDIRECT (0x0100 | PyBUF_STRIDES)
#define PyBUF_FULL (PyBUF_INDIRECT | PyBUF_WRITABLE | PyBUF_FORMAT)
#define PyBUF_FULL_RO (PyBUF_INDIRECT | PyBUF_FORMAT)

/* An instance of a C type that derives from an exception class starts with
 * this; its own fields follow. The two fields are the runtime's: C code reads
 * the state of an exception through the PyException_* functions. */
typedef struct {
    PyObject_HEAD
    PyObject *__pcc_dict;
    PyObject *__pcc_state;
} PyBaseExceptionObject;

#ifndef PY_SSIZE_T_MAX
#define PY_SSIZE_T_MAX ((Py_ssize_t)(((size_t)-1) >> 1))
#endif
#ifndef PY_SSIZE_T_MIN
#define PY_SSIZE_T_MIN (-PY_SSIZE_T_MAX - 1)
#endif

/* additional opaque object types referenced by numpy */
typedef struct PyCodeObject PyCodeObject;
typedef struct _is PyInterpreterState;
PyInterpreterState *PyInterpreterState_Main(void);
PyInterpreterState *PyInterpreterState_Get(void);
PyObject *PyInterpreterState_GetDict(PyInterpreterState *interp);
int64_t PyInterpreterState_GetID(PyInterpreterState *interp);
/* Complete PyThreadState enough for numpy's subinterpreter guard
 * (`PyThreadState_Get()->interp != PyInterpreterState_Main()`); only the interp
 * field is read. Extension-compile only. */
struct PyThreadState {
    PyInterpreterState *interp;
};
int PyUnstable_Object_IsUniqueReferencedTemporary(PyObject *op);
/* Complete layout so numpy can take sizeof(PyBytesObject) (scalartypes.c). Mirrors
 * CPython's struct: var-head + cached hash + inline char data. */
typedef struct PyBytesObject {
    PyObject_VAR_HEAD
    Py_hash_t ob_shash;
    char ob_sval[1];
} PyBytesObject;

/* Frame, free-threading and immortal APIs expose opaque pointers or scalars
 * so extensions need not inspect the runtime's internal layouts. */
#ifndef PyFrameObject_DEFINED
#define PyFrameObject_DEFINED
typedef struct _frame PyFrameObject;
#endif
PyAPI_FUNC(PyCodeObject *) PyFrame_GetCode(PyFrameObject *frame);
PyAPI_FUNC(PyObject *) PyCode_GetVarnames(PyCodeObject *code);
PyAPI_FUNC(PyFrameObject *) PyFrame_GetBack(PyFrameObject *frame);
PyAPI_FUNC(PyFrameObject *) PyThreadState_GetFrame(PyThreadState *tstate);
PyAPI_FUNC(int) PyUnstable_Object_IsUniquelyReferenced(PyObject *obj);
PyAPI_FUNC(void) _Py_SetImmortal(PyObject *op);
PyAPI_FUNC(Py_ssize_t) PyVectorcall_NARGS(size_t n);

/* 3.13 free-threading mutex (PyMutex is a 1-byte lock state in CPython). */
typedef struct { unsigned char _bits; } PyMutex;
PyAPI_FUNC(void) PyMutex_Lock(PyMutex *m);
PyAPI_FUNC(void) PyMutex_Unlock(PyMutex *m);

/* Critical sections lock an object, as in CPython's free-threaded build: pcc
 * has no GIL. */
typedef struct PyCriticalSection {
    uintptr_t _cs_prev;
    PyMutex *_cs_mutex;
} PyCriticalSection;
typedef struct PyCriticalSection2 {
    PyCriticalSection _cs_base;
    PyMutex *_cs_mutex2;
} PyCriticalSection2;
PyAPI_FUNC(void) PyCriticalSection_Begin(PyCriticalSection *c, PyObject *op);
PyAPI_FUNC(void) PyCriticalSection_BeginMutex(PyCriticalSection *c, PyMutex *m);
PyAPI_FUNC(void) PyCriticalSection_End(PyCriticalSection *c);
PyAPI_FUNC(void) PyCriticalSection2_Begin(PyCriticalSection2 *c, PyObject *a, PyObject *b);
PyAPI_FUNC(void) PyCriticalSection2_BeginMutex(PyCriticalSection2 *c, PyMutex *m1, PyMutex *m2);
PyAPI_FUNC(void) PyCriticalSection2_End(PyCriticalSection2 *c);
#define Py_BEGIN_CRITICAL_SECTION(op) \
    { PyCriticalSection _py_cs; PyCriticalSection_Begin(&_py_cs, (PyObject *)(op));
#define Py_END_CRITICAL_SECTION() PyCriticalSection_End(&_py_cs); }
#define Py_BEGIN_CRITICAL_SECTION_MUTEX(mutex) \
    { PyCriticalSection _py_cs; PyCriticalSection_BeginMutex(&_py_cs, mutex);
#define Py_BEGIN_CRITICAL_SECTION2(a, b) \
    { PyCriticalSection2 _py_cs2; PyCriticalSection2_Begin(&_py_cs2, (PyObject *)(a), (PyObject *)(b));
#define Py_BEGIN_CRITICAL_SECTION2_MUTEX(m1, m2) \
    { PyCriticalSection2 _py_cs2; PyCriticalSection2_BeginMutex(&_py_cs2, m1, m2);
#define Py_END_CRITICAL_SECTION2() PyCriticalSection2_End(&_py_cs2); }

/* Compact unicode header; the compat shim casts to it for ((PyASCIIObject*)op)
 * ->hash. Compile-surface only — pcc strings are not laid out this way, so the
 * runtime hash path must route through pcc's own str object, not this cast. */
typedef struct {
    PyObjectHeader ob_base;
    Py_ssize_t length;
    Py_hash_t hash;
    unsigned int state;
    void *wstr;
} PyASCIIObject;

/* additional C-API functions used by numpy core */
PyObject *_PyObject_New(PyTypeObject *type);
PyVarObject *_PyObject_NewVar(PyTypeObject *type, Py_ssize_t nitems);
#define PyObject_New(type, typeobj) ((type *)_PyObject_New(typeobj))
#define PyObject_NewVar(type, typeobj, n) ((type *)_PyObject_NewVar((typeobj), (n)))
PyObject *PyObject_Init(PyObject *op, PyTypeObject *type);
PyVarObject *PyObject_InitVar(PyVarObject *op, PyTypeObject *type, Py_ssize_t size);
PyObject *PyObject_GenericGetAttr(PyObject *o, PyObject *name);
int PyObject_GenericSetAttr(PyObject *o, PyObject *name, PyObject *value);
PyObject *PyObject_GenericGetDict(PyObject *o, void *context);
int PyObject_GenericSetDict(PyObject *o, PyObject *value, void *context);
int PyObject_VisitManagedDict(PyObject *obj, visitproc visit, void *arg);
void PyObject_ClearManagedDict(PyObject *obj);
int PyObject_IsSubclass(PyObject *derived, PyObject *cls);
int PyObject_IS_GC(PyObject *o);
void PyObject_ClearWeakRefs(PyObject *o);
PyObject *PyImport_AddModule(const char *name);
PyObject *PyList_GetSlice(PyObject *list, Py_ssize_t low, Py_ssize_t high);
int PyList_SetSlice(PyObject *list, Py_ssize_t low, Py_ssize_t high, PyObject *items);
int PyList_Extend(PyObject *list, PyObject *iterable);
PyObject *PyNumber_Divmod(PyObject *o1, PyObject *o2);
PyObject *PyMethod_New(PyObject *func, PyObject *self);
PyObject *PyStaticMethod_New(PyObject *func);
PyObject *PyClassMethod_New(PyObject *func);
PyTypeObject *_PyStaticMethod_TypeToken(void);
PyTypeObject *_PyClassMethod_TypeToken(void);
PyTypeObject *_PyProperty_TypeToken(void);
#define PyStaticMethod_Type (*_PyStaticMethod_TypeToken())
#define PyClassMethod_Type (*_PyClassMethod_TypeToken())
#define PyProperty_Type (*_PyProperty_TypeToken())
int PyMethod_Check(PyObject *obj);
PyObject *PyMethod_Function(PyObject *method);
PyObject *PyMethod_Self(PyObject *method);
#define PyMethod_GET_FUNCTION(m) PyMethod_Function((PyObject *)(m))
#define PyMethod_GET_SELF(m) PyMethod_Self((PyObject *)(m))
int PyInstanceMethod_Check(PyObject *obj);
PyObject *PyInstanceMethod_New(PyObject *func);
PyObject *PyInstanceMethod_Function(PyObject *method);
#define PyInstanceMethod_GET_FUNCTION(m) PyInstanceMethod_Function((PyObject *)(m))
PyObject *PySeqIter_New(PyObject *seq);
int PyContextVar_Get(PyObject *var, PyObject *default_value, PyObject **value);
PyObject *PyContextVar_Set(PyObject *var, PyObject *value);
int PyContextVar_Reset(PyObject *var, PyObject *token);
PyObject *PyContext_New(void);
PyObject *PyContext_Copy(PyObject *context);
PyObject *PyContext_CopyCurrent(void);
int PyContext_Enter(PyObject *context);
int PyContext_Exit(PyObject *context);
#ifndef _WIN32
void PyOS_BeforeFork(void);
void PyOS_AfterFork_Parent(void);
void PyOS_AfterFork_Child(void);
#endif
PyObject *PyBytes_FromFormat(const char *format, ...);
PyObject *PyBytes_FromFormatV(const char *format, va_list vargs);
long PyOS_strtol(const char *str, char **ptr, int base);
unsigned long PyOS_strtoul(const char *str, char **ptr, int base);
PyObject *PyVectorcall_Call(PyObject *callable, PyObject *tuple, PyObject *dict);
PyObject *Py_GenericAlias(PyObject *origin, PyObject *args);
Py_ssize_t PyDict_Size(PyObject *mp);
#define PyDict_GET_SIZE(d) PyDict_Size(d)
extern PyObject *Py_Ellipsis;
#define Py_Ellipsis (Py_Ellipsis)

/* Python2-era names some extensions/compat shims still reference (bytes-backed) */
int PyString_Check(PyObject *o);
char *PyString_AsString(PyObject *o);
#define PyString_AS_STRING(o) PyString_AsString(o)
PyObject *PyString_FromString(const char *str);
Py_ssize_t PyString_GET_SIZE(PyObject *op);

/* deeper C-API surface (numpy umath / scalartypes / dtype meta) */
int PyType_IsSubtype(PyTypeObject *a, PyTypeObject *b);
int PyWeakref_Check(PyObject *ob);
PyObject *PyWeakref_NewRef(PyObject *ob, PyObject *callback);
int PyWeakref_GetRef(PyObject *ref, PyObject **target);
PyObject *PyWeakref_GetObject(PyObject *ref);
int _PyFloat_Pack4(double x, unsigned char *p, int le);
int _PyFloat_Pack8(double x, unsigned char *p, int le);
double _PyFloat_Unpack4(const unsigned char *p, int le);
double _PyFloat_Unpack8(const unsigned char *p, int le);
int _PyLong_AsInt(PyObject *obj);
int _PyLong_Sign(PyObject *v);
PyObject **_PyObject_GetDictPtr(PyObject *obj);
PyObject *PySys_GetObject(const char *name);
PyObject *Py_CompileString(const char *source, const char *filename, int start);
PyObject *PyEval_EvalCode(PyObject *code, PyObject *globals, PyObject *locals);
PyThreadState *PyThreadState_Get(void);
PyThreadState *PyThreadState_GetUnchecked(void);
PyThreadState *PyGILState_GetThisThreadState(void);
#define PyThreadState_GET() PyThreadState_Get()
int PyTraceMalloc_Track(unsigned int domain, uintptr_t ptr, size_t size);
int PyTraceMalloc_Untrack(unsigned int domain, uintptr_t ptr);
#define PYMEM_DOMAIN_RAW 0
PyObject *PyTuple_GetSlice(PyObject *tuple, Py_ssize_t low, Py_ssize_t high);
int PyUnicode_KIND(PyObject *op);
void Py_FatalError(const char *message);
PyObject *_PyBytes_Join(PyObject *sep, PyObject *x);
int _PyBytes_Resize(PyObject **bytes, Py_ssize_t newsize);
PyObject *PyDict_GetItemWithError(PyObject *dp, PyObject *key);
PyObject *_PyDict_GetItemWithError(PyObject *dp, PyObject *key);
int _PyObject_GC_IS_TRACKED(PyObject *op);
int pcc_capi_visit_slot(PyObject **slot, visitproc visit, void *arg);
#define Py_CHARMASK(c) ((unsigned char)((c) & 0xff))
#if defined(__cplusplus) && defined(__has_builtin)
#if __has_builtin(__builtin_pcc_pointer_slot)
#define __PCC_HAS_POINTER_SLOT 1
#endif
#endif
#ifdef __PCC_HAS_POINTER_SLOT
/* A cast such as (PyObject *)Py_TYPE(obj) still names a pointer slot
 * the collector must be able to rewrite. Evaluate its address once. */
#define Py_VISIT(op) do { \
    PyObject **_pcc_slot = (PyObject **)__builtin_pcc_pointer_slot(op); \
    if (*_pcc_slot) { \
        int _vret = pcc_capi_visit_slot(_pcc_slot, visit, arg); \
        if (_vret) return _vret; \
    } \
} while (0)
#else
#define Py_VISIT(op) do { if (op) { int _vret = pcc_capi_visit_slot((PyObject **)&(op), visit, arg); if (_vret) return _vret; } } while (0)
#endif
#define Py_TPFLAGS_HAVE_VECTORCALL (1UL << 11)
#define Py_TPFLAGS_METHOD_DESCRIPTOR (1UL << 17)
#define _PyObject_VAR_SIZE(typeobj, nitems) \
    ((size_t)((typeobj)->tp_basicsize + (nitems) * (typeobj)->tp_itemsize))
Py_hash_t _Py_HashDouble(PyObject *inst, double v);
Py_hash_t _Py_HashPointer(const void *p);

extern PyObject *PyExc_ValueError;
extern PyObject *PyExc_TypeError;
extern PyObject *PyExc_RuntimeError;
extern PyObject *PyExc_KeyError;
extern PyObject *PyExc_IndexError;
extern PyObject *PyExc_AttributeError;
extern PyObject *PyExc_MemoryError;
extern PyObject *PyExc_OverflowError;
extern PyObject *PyExc_SystemError;
extern PyObject *PyExc_NameError;
extern PyObject *PyExc_UnboundLocalError;
extern PyObject *PyExc_GeneratorExit;
extern PyObject *PyExc_NotImplementedError;
extern PyObject *PyExc_BaseException;
extern PyObject *PyExc_Exception;
extern PyObject *PyExc_ArithmeticError;
extern PyObject *PyExc_LookupError;
extern PyObject *PyExc_OSError;
extern PyObject *PyExc_IOError;
extern PyObject *PyExc_AssertionError;
extern PyObject *PyExc_StopIteration;
extern PyObject *PyExc_StopAsyncIteration;
extern PyObject *PyExc_ZeroDivisionError;
extern PyObject *PyExc_ReferenceError;
extern PyObject *PyExc_BufferError;
extern PyObject *PyExc_ImportError;
extern PyObject *PyExc_ModuleNotFoundError;
extern PyObject *PyExc_ImportWarning;
extern PyObject *PyExc_FloatingPointError;
extern PyObject *PyExc_RecursionError;
extern PyObject *PyExc_UnicodeDecodeError;
extern PyObject *PyExc_Warning;
extern PyObject *PyExc_UserWarning;
extern PyObject *PyExc_RuntimeWarning;
extern PyObject *PyExc_DeprecationWarning;
extern PyObject *PyExc_FutureWarning;
extern PyObject *PyExc_UnicodeEncodeError;
extern PyObject *PyExc_UnicodeError;
extern PyObject *PyExc_PendingDeprecationWarning;
extern PyObject *PyExc_SyntaxWarning;
extern PyObject *PyExc_UnicodeWarning;
extern PyObject *PyExc_BytesWarning;
extern PyObject *PyExc_EncodingWarning;
extern PyObject *PyExc_ResourceWarning;
extern PyObject *PyExc_FileNotFoundError;
extern PyObject *PyExc_FileExistsError;
extern PyObject *PyExc_PermissionError;
extern PyObject *PyExc_IsADirectoryError;
extern PyObject *PyExc_NotADirectoryError;
extern PyObject *PyExc_ProcessLookupError;
extern PyObject *PyExc_ChildProcessError;
extern PyObject *PyExc_TimeoutError;
extern PyObject *PyExc_InterruptedError;
extern PyObject *PyExc_BlockingIOError;
extern PyObject *PyExc_ConnectionError;
extern PyObject *PyExc_BrokenPipeError;
extern PyObject *PyExc_ConnectionAbortedError;
extern PyObject *PyExc_ConnectionRefusedError;
extern PyObject *PyExc_ConnectionResetError;
extern PyObject *PyExc_SyntaxError;
extern PyObject *PyExc_IndentationError;
extern PyObject *PyExc_TabError;
extern PyObject *PyExc_EOFError;
extern PyObject *PyExc_SystemExit;
extern PyObject *PyExc_KeyboardInterrupt;
extern PyObject *PyExc_UnicodeTranslateError;
extern PyObject *PyExc_BaseExceptionGroup;
PyObject *PyUnicodeDecodeError_Create(const char *encoding, const char *object, Py_ssize_t length,
                                      Py_ssize_t start, Py_ssize_t end, const char *reason);
extern PyObject *PyExc_EnvironmentError;

/* --- C++ umath layer compat (numpy _core/*.cpp dispatch loops). */
typedef size_t Py_uhash_t;
#ifndef Py_MAX
#define Py_MAX(a, b) ((a) > (b) ? (a) : (b))
#endif
#ifndef Py_MIN
#define Py_MIN(a, b) ((a) < (b) ? (a) : (b))
#endif
#ifndef SIZEOF_VOID_P
#define SIZEOF_VOID_P 8
#endif
#ifndef HAVE_PROTOTYPES
#define HAVE_PROTOTYPES 1
#endif
#ifndef STDC_HEADERS
#define STDC_HEADERS 1
#endif
#define PyExceptionInstance_Class(x) ((PyObject *)Py_TYPE(x))
PyObject *PyLong_FromString(const char *text, char **end, int base);
PyObject *PyLong_FromUnicodeObject(PyObject *u, int base);
Py_ssize_t PySlice_AdjustIndices(Py_ssize_t length, Py_ssize_t *start, Py_ssize_t *stop, Py_ssize_t step);
PyObject *PyFloat_FromString(PyObject *str);
long long PyLong_AsLongLongAndOverflow(PyObject *obj, int *overflow);

#define Py_True py_True
#define Py_False py_False
#define Py_NotImplemented py_NotImplemented
#define Py_Is(x, y) ((x) == (y))
#define Py_IsNone(x) Py_Is((x), Py_None)
#define Py_IsTrue(x) Py_Is((x), Py_True)
#define Py_IsFalse(x) Py_Is((x), Py_False)

void Py_INCREF(PyObject *obj);
void Py_DECREF(PyObject *obj);
/* Cast the argument to PyObject* like CPython, so numpy's C++ code can pass
 * derived pointers (PyArrayObject* etc.) — C++ has no implicit pointer
 * conversion. The self-reference rule stops the inner name from re-expanding. */
#define Py_INCREF(obj) Py_INCREF((PyObject *)(obj))
#define Py_DECREF(obj) Py_DECREF((PyObject *)(obj))
Py_ssize_t pcc_capi_refcnt(PyObject *obj);
void pcc_capi_set_refcnt(PyObject *obj, Py_ssize_t refcnt);
/* Like CPython's functions, these read their argument once. */
#define Py_XINCREF(obj) do { PyObject *_py_op = (PyObject *)(obj); if (_py_op != NULL) Py_INCREF(_py_op); } while (0)
#define Py_XDECREF(obj) do { PyObject *_py_op = (PyObject *)(obj); if (_py_op != NULL) Py_DECREF(_py_op); } while (0)
#define Py_REFCNT(obj) pcc_capi_refcnt((PyObject *)(obj))
#define Py_SET_REFCNT(obj, refcnt) pcc_capi_set_refcnt((PyObject *)(obj), (Py_ssize_t)(refcnt))
static inline PyObject *_Py_NewRef(PyObject *obj) { Py_INCREF(obj); return obj; }
static inline PyObject *_Py_XNewRef(PyObject *obj) { Py_XINCREF(obj); return obj; }
#define Py_NewRef(obj) _Py_NewRef((PyObject *)(obj))
#define Py_XNewRef(obj) _Py_XNewRef((PyObject *)(obj))
#define Py_CLEAR(obj) do { PyObject *_py_tmp = (PyObject *)(obj); (obj) = NULL; Py_XDECREF(_py_tmp); } while (0)
#define Py_SETREF(obj, value) do { PyObject *_py_tmp = (PyObject *)(obj); (obj) = (value); Py_DECREF(_py_tmp); } while (0)
#define Py_XSETREF(obj, value) do { PyObject *_py_tmp = (PyObject *)(obj); (obj) = (value); Py_XDECREF(_py_tmp); } while (0)
#define Py_None py_None
#define Py_RETURN_NONE do { Py_INCREF(Py_None); return Py_None; } while (0)
#define Py_RETURN_TRUE do { return PyBool_FromLong(1); } while (0)
#define Py_RETURN_FALSE do { return PyBool_FromLong(0); } while (0)
#define Py_RETURN_NOTIMPLEMENTED do { Py_INCREF(Py_NotImplemented); return Py_NotImplemented; } while (0)

void *PyMem_Malloc(size_t size);
void *PyMem_Calloc(size_t nelem, size_t elsize);
void *PyMem_Realloc(void *ptr, size_t new_size);
void PyMem_Free(void *ptr);
void *PyMem_RawMalloc(size_t size);
void *PyMem_RawCalloc(size_t nelem, size_t elsize);
void *PyMem_RawRealloc(void *ptr, size_t new_size);
void PyMem_RawFree(void *ptr);
void *PyObject_Malloc(size_t size);
void *PyObject_Calloc(size_t nelem, size_t elsize);
void *PyObject_Realloc(void *ptr, size_t new_size);
void PyObject_Free(void *ptr);
#define PyMem_MALLOC(size) PyMem_Malloc((size))
#define PyMem_REALLOC(ptr, size) PyMem_Realloc((ptr), (size))
#define PyMem_FREE(ptr) PyMem_Free((ptr))
#define PyObject_MALLOC(size) PyObject_Malloc((size))
#define PyObject_REALLOC(ptr, size) PyObject_Realloc((ptr), (size))
#define PyObject_FREE(ptr) PyObject_Free((ptr))
#define PyObject_Del PyObject_Free
#define PyObject_DEL PyObject_Free
int PyOS_snprintf(char *str, size_t size, const char *format, ...);
int PyOS_vsnprintf(char *str, size_t size, const char *format, va_list va);

/* The digits of an int as C code sees them: 30 bits in a 32-bit word, least
   significant first, as sys.int_info says. */
typedef struct PyLongLayout {
    uint8_t bits_per_digit;
    uint8_t digit_size;
    int8_t digits_order;
    int8_t digit_endianness;
} PyLongLayout;
typedef struct PyLongExport {
    int64_t value;
    uint8_t negative;
    Py_ssize_t ndigits;
    const void *digits;
    Py_uintptr_t _reserved;
} PyLongExport;
typedef struct _longobject PyLongObject;
typedef struct PyLongWriter PyLongWriter;
const PyLongLayout *PyLong_GetNativeLayout(void);
int PyLong_Export(PyObject *obj, PyLongExport *export_long);
void PyLong_FreeExport(PyLongExport *export_long);
PyLongWriter *PyLongWriter_Create(int negative, Py_ssize_t ndigits, void **digits);
PyObject *PyLongWriter_Finish(PyLongWriter *writer);
void PyLongWriter_Discard(PyLongWriter *writer);
#define Py_ASNATIVEBYTES_DEFAULTS -1
#define Py_ASNATIVEBYTES_BIG_ENDIAN 0
#define Py_ASNATIVEBYTES_LITTLE_ENDIAN 1
#define Py_ASNATIVEBYTES_NATIVE_ENDIAN 3
#define Py_ASNATIVEBYTES_UNSIGNED_BUFFER 4
#define Py_ASNATIVEBYTES_REJECT_NEGATIVE 8
#define Py_ASNATIVEBYTES_ALLOW_INDEX 16
Py_ssize_t PyLong_AsNativeBytes(PyObject *v, void *buffer, Py_ssize_t n_bytes, int flags);
PyObject *PyLong_FromNativeBytes(const void *buffer, size_t n_bytes, int flags);
PyObject *PyLong_FromUnsignedNativeBytes(const void *buffer, size_t n_bytes, int flags);
int _PyLong_AsByteArray(PyLongObject *v, unsigned char *bytes, size_t n, int little_endian, int is_signed,
                        int with_exceptions);
PyObject *_PyLong_FromByteArray(const unsigned char *bytes, size_t n, int little_endian, int is_signed);
PyObject *PyLong_FromLong(long value);
PyObject *PyLong_FromUnsignedLong(unsigned long value);
PyObject *PyLong_FromLongLong(long long value);
PyObject *PyLong_FromUnsignedLongLong(unsigned long long value);
PyObject *PyLong_FromInt32(int32_t value);
PyObject *PyLong_FromInt64(int64_t value);
PyObject *PyLong_FromUInt32(uint32_t value);
PyObject *PyLong_FromUInt64(uint64_t value);
PyObject *PyLong_FromVoidPtr(void *value);
PyObject *PyLong_FromSsize_t(Py_ssize_t value);
PyObject *PyLong_FromSize_t(size_t value);
PyObject *PyLong_FromDouble(double value);
long PyLong_AsLong(PyObject *obj);
#define PyLong_AS_LONG(obj) PyLong_AsLong((PyObject *)(obj))
int PyLong_AsInt(PyObject *obj);
int PyLong_AsInt32(PyObject *obj, int32_t *pvalue);
int PyLong_AsInt64(PyObject *obj, int64_t *pvalue);
int PyLong_AsUInt32(PyObject *obj, uint32_t *pvalue);
int PyLong_AsUInt64(PyObject *obj, uint64_t *pvalue);
void *PyLong_AsVoidPtr(PyObject *obj);
long PyLong_AsLongAndOverflow(PyObject *obj, int *overflow);
long long PyLong_AsLongLong(PyObject *obj);
double PyLong_AsDouble(PyObject *obj);
unsigned long PyLong_AsUnsignedLong(PyObject *obj);
unsigned long long PyLong_AsUnsignedLongLong(PyObject *obj);
unsigned long long PyLong_AsUnsignedLongLongMask(PyObject *obj);
unsigned long PyLong_AsUnsignedLongMask(PyObject *obj);
Py_ssize_t PyLong_AsSsize_t(PyObject *obj);
size_t PyLong_AsSize_t(PyObject *obj);
int PyLong_Check(PyObject *obj);
int PyLong_CheckExact(PyObject *obj);
int PyLong_IsZero(PyObject *obj);
PyObject *PyBool_FromLong(long value);
int PyBool_Check(PyObject *obj);
PyObject *PyFloat_FromDouble(double value);
double PyFloat_AsDouble(PyObject *obj);
#define PyFloat_AS_DOUBLE(obj) PyFloat_AsDouble(obj)
int PyFloat_Check(PyObject *obj);
int PyFloat_CheckExact(PyObject *obj);
PyObject *PyComplex_FromDoubles(double real, double imag);
PyObject *PyComplex_FromCComplex(Py_complex value);
Py_complex PyComplex_AsCComplex(PyObject *obj);
double PyComplex_RealAsDouble(PyObject *obj);
double PyComplex_ImagAsDouble(PyObject *obj);
int PyComplex_Check(PyObject *obj);
int PyComplex_CheckExact(PyObject *obj);

PyObject *PyUnicode_FromString(const char *value);
PyObject *PyUnicode_FromStringAndSize(const char *value, Py_ssize_t len);
PyObject *PyUnicode_FromObject(PyObject *obj);
PyObject *PyUnicode_New(Py_ssize_t size, Py_UCS4 maxchar);
PyObject *PyUnicode_FromFormat(const char *format, ...);
PyObject *PyUnicode_FromFormatV(const char *format, va_list vargs);
PyObject *PyUnicode_Join(PyObject *separator, PyObject *seq);
PyObject *PyUnicode_InternFromString(const char *value);
void PyUnicode_InternInPlace(PyObject **value);
PyObject *PyUnicode_FromKindAndData(int kind, const void *buffer, Py_ssize_t size);
PyObject *PyUnicode_FromOrdinal(int ordinal);
Py_UCS4 *PyUnicode_AsUCS4(PyObject *unicode, Py_UCS4 *buffer, Py_ssize_t buflen, int copy_null);
Py_UCS4 *PyUnicode_AsUCS4Copy(PyObject *unicode);
PyObject *PyUnicode_FromEncodedObject(PyObject *obj, const char *encoding, const char *errors);
PyObject *PyUnicode_DecodeASCII(const char *str, Py_ssize_t size, const char *errors);
PyObject *PyUnicode_DecodeLatin1(const char *str, Py_ssize_t size, const char *errors);
PyObject *PyUnicode_DecodeUTF16(const char *str, Py_ssize_t size, const char *errors, int *byteorder);
PyObject *PyUnicode_DecodeUTF32(const char *str, Py_ssize_t size, const char *errors, int *byteorder);
PyObject *PyUnicode_DecodeUTF8(
    const char *str,
    Py_ssize_t size,
    const char *errors
);
PyObject *PyUnicode_Decode(
    const char *str,
    Py_ssize_t size,
    const char *encoding,
    const char *errors
);
PyObject *PyUnicode_AsEncodedString(PyObject *obj, const char *encoding, const char *errors);
PyObject *PyUnicode_EncodeFSDefault(PyObject *unicode);
PyObject *PyUnicode_DecodeFSDefault(const char *str);
PyObject *PyUnicode_DecodeFSDefaultAndSize(const char *str, Py_ssize_t size);
int PyUnicode_FSConverter(PyObject *obj, void *result);
int PyUnicode_FSDecoder(PyObject *obj, void *result);
PyObject *PyOS_FSPath(PyObject *path);
const char *PyUnicode_AsUTF8(PyObject *obj);
const char *PyUnicode_AsUTF8AndSize(PyObject *obj, Py_ssize_t *size);
PyObject *PyUnicode_AsUTF8String(PyObject *obj);
PyObject *PyUnicode_AsASCIIString(PyObject *obj);
int PyUnicode_Check(PyObject *obj);
int PyUnicode_CheckExact(PyObject *obj);
Py_ssize_t PyUnicode_GetLength(PyObject *obj);
#define PyUnicode_GET_LENGTH(obj) PyUnicode_GetLength((obj))
int PyUnicode_Compare(PyObject *left, PyObject *right);
int PyUnicode_Equal(PyObject *left, PyObject *right);
int PyUnicode_CompareWithASCIIString(PyObject *left, const char *right);
Py_ssize_t PyUnicode_Tailmatch(PyObject *str, PyObject *substr, Py_ssize_t start, Py_ssize_t end, int direction);
Py_ssize_t PyUnicode_Find(PyObject *str, PyObject *substr, Py_ssize_t start, Py_ssize_t end, int direction);
Py_UCS4 PyUnicode_ReadChar(PyObject *unicode, Py_ssize_t index);
Py_ssize_t PyUnicode_FindChar(PyObject *str, Py_UCS4 ch, Py_ssize_t start, Py_ssize_t end, int direction);
Py_ssize_t PyUnicode_Count(PyObject *str, PyObject *substr, Py_ssize_t start, Py_ssize_t end);
PyObject *PyUnicode_Replace(PyObject *str, PyObject *substr, PyObject *replstr, Py_ssize_t maxcount);
PyObject *PyUnicode_Substring(PyObject *str, Py_ssize_t start, Py_ssize_t end);
int PyUnicode_Contains(PyObject *container, PyObject *element);
PyObject *PyUnicode_Concat(PyObject *left, PyObject *right);
int PyUnicode_EqualToUTF8AndSize(PyObject *unicode, const char *str, Py_ssize_t str_len);
int PyUnicode_EqualToUTF8(PyObject *unicode, const char *str);
typedef struct PyUnicodeWriter PyUnicodeWriter;
PyUnicodeWriter *PyUnicodeWriter_Create(Py_ssize_t length);
PyObject *PyUnicodeWriter_Finish(PyUnicodeWriter *writer);
void PyUnicodeWriter_Discard(PyUnicodeWriter *writer);
int PyUnicodeWriter_WriteChar(PyUnicodeWriter *writer, Py_UCS4 ch);
int PyUnicodeWriter_WriteUTF8(PyUnicodeWriter *writer, const char *str, Py_ssize_t size);
int PyUnicodeWriter_WriteStr(PyUnicodeWriter *writer, PyObject *obj);
int PyUnicodeWriter_WriteRepr(PyUnicodeWriter *writer, PyObject *obj);
int PyUnicodeWriter_Format(PyUnicodeWriter *writer, const char *format, ...);
int PyUnicodeWriter_WriteSubstring(
    PyUnicodeWriter *writer,
    PyObject *str,
    Py_ssize_t start,
    Py_ssize_t end
);
#define PyUnicode_1BYTE_KIND 1
#define PyUnicode_2BYTE_KIND 2
#define PyUnicode_4BYTE_KIND 4
/* pcc strings use immutable UTF-8 storage, so PyUnicode_KIND() is always 1 and
 * PyUnicode_DATA() exposes the UTF-8 bytes. 2/4BYTE_DATA never apply (KIND==1)
 * but must be defined so files that branch on KIND still compile. READ and
 * READ_CHAR route through a helper that decodes the requested codepoint, rather
 * than treating a UTF-8 byte offset as a character index. */
extern const char *py_str_utf8(PyObject *s);
extern const char *pcc_capi_str_utf8_pinned(PyObject *s);
#define PyUnicode_1BYTE_DATA(op) ((Py_UCS1 *)pcc_capi_str_utf8_pinned(op))
#define PyUnicode_2BYTE_DATA(op) ((Py_UCS2 *)pcc_capi_str_utf8_pinned(op))
#define PyUnicode_4BYTE_DATA(op) ((Py_UCS4 *)pcc_capi_str_utf8_pinned(op))
#define PyUnicode_DATA(op) ((void *)pcc_capi_str_utf8_pinned(op))
Py_UCS4 pcc_capi_unicode_read(int kind, const void *data, Py_ssize_t index);
#define PyUnicode_READ(kind, data, index) pcc_capi_unicode_read((kind), (data), (index))
#define PyUnicode_READ_CHAR(op, i) \
    pcc_capi_unicode_read(PyUnicode_KIND(op), PyUnicode_DATA(op), (i))
/* Only a str that PyUnicode_New() made for ASCII text is written to: there an
 * index is a byte offset. */
#define PyUnicode_WRITE(kind, data, index, value) \
    ((void)(kind), (void)(((Py_UCS1 *)(data))[(index)] = (Py_UCS1)(value)))
/* The character properties come from the runtime's Unicode tables, under the
 * names that CPython exports. */
int _PyUnicode_IsWhitespace(Py_UCS4 ch);
int _PyUnicode_IsDigit(Py_UCS4 ch);
int _PyUnicode_IsDecimalDigit(Py_UCS4 ch);
int _PyUnicode_ToDecimalDigit(Py_UCS4 ch);
int _PyUnicode_IsNumeric(Py_UCS4 ch);
int _PyUnicode_IsLowercase(Py_UCS4 ch);
int _PyUnicode_IsUppercase(Py_UCS4 ch);
int _PyUnicode_IsTitlecase(Py_UCS4 ch);
int _PyUnicode_IsAlpha(Py_UCS4 ch);
#define Py_UNICODE_ISSPACE(ch) _PyUnicode_IsWhitespace(ch)
#define Py_UNICODE_ISDIGIT(ch) _PyUnicode_IsDigit(ch)
#define Py_UNICODE_ISDECIMAL(ch) _PyUnicode_IsDecimalDigit(ch)
#define Py_UNICODE_TODECIMAL(ch) _PyUnicode_ToDecimalDigit(ch)
#define Py_UNICODE_ISNUMERIC(ch) _PyUnicode_IsNumeric(ch)
#define Py_UNICODE_ISLOWER(ch) _PyUnicode_IsLowercase(ch)
#define Py_UNICODE_ISUPPER(ch) _PyUnicode_IsUppercase(ch)
#define Py_UNICODE_ISTITLE(ch) _PyUnicode_IsTitlecase(ch)
#define Py_UNICODE_ISALPHA(ch) _PyUnicode_IsAlpha(ch)
static inline int Py_UNICODE_ISALNUM(Py_UCS4 ch) {
    return _PyUnicode_IsAlpha(ch) || _PyUnicode_IsDecimalDigit(ch) || _PyUnicode_IsDigit(ch) || _PyUnicode_IsNumeric(ch);
}

PyObject *PyObject_GetAttr(PyObject *obj, PyObject *attr);
PyObject *PyObject_GetAttrString(PyObject *obj, const char *attr);
int PyObject_GetOptionalAttr(PyObject *obj, PyObject *attr, PyObject **result);
int PyObject_GetOptionalAttrString(PyObject *obj, const char *attr, PyObject **result);
int PyObject_DelAttr(PyObject *obj, PyObject *attr);
int PyObject_DelAttrString(PyObject *obj, const char *attr);
int PyObject_SetAttr(PyObject *obj, PyObject *attr, PyObject *value);
int PyObject_SetAttrString(PyObject *obj, const char *attr, PyObject *value);
int PyObject_HasAttr(PyObject *obj, PyObject *attr);
int PyObject_HasAttrString(PyObject *obj, const char *attr);
int PyObject_HasAttrWithError(PyObject *obj, PyObject *attr);
int PyObject_HasAttrStringWithError(PyObject *obj, const char *attr);
int PyObject_IsTrue(PyObject *obj);
int PyObject_Not(PyObject *obj);
Py_hash_t PyObject_Hash(PyObject *obj);
Py_hash_t PyObject_HashNotImplemented(PyObject *obj);
int PyCallable_Check(PyObject *obj);
PyObject *PyObject_Str(PyObject *obj);
PyObject *PyObject_Repr(PyObject *obj);
int Py_ReprEnter(PyObject *obj);
void Py_ReprLeave(PyObject *obj);
PyObject *PyObject_Bytes(PyObject *obj);
PyObject *PyObject_ASCII(PyObject *obj);
PyObject *PyObject_Dir(PyObject *obj);
PyObject *PyObject_Format(PyObject *obj, PyObject *format_spec);
#define Py_PRINT_RAW 1
int PyObject_Print(PyObject *obj, FILE *fp, int flags);
PyObject *PyObject_Type(PyObject *obj);
int PyObject_IsInstance(PyObject *obj, PyObject *cls);
PyObject *PyObject_RichCompare(PyObject *left, PyObject *right, int opid);
int PyObject_RichCompareBool(PyObject *left, PyObject *right, int opid);
PyObject *PyObject_GetItem(PyObject *obj, PyObject *key);
int PyObject_SetItem(PyObject *obj, PyObject *key, PyObject *value);
int PyObject_DelItem(PyObject *obj, PyObject *key);
Py_ssize_t PyObject_Size(PyObject *obj);
Py_ssize_t PyObject_Length(PyObject *obj);
Py_ssize_t PyObject_LengthHint(PyObject *obj, Py_ssize_t default_value);
PyObject *PyObject_SelfIter(PyObject *obj);
PyObject *PyObject_GetIter(PyObject *obj);
PyObject *PyIter_Next(PyObject *obj);
int PyIter_NextItem(PyObject *iter, PyObject **item);
PySendResult PyIter_Send(PyObject *iter, PyObject *arg, PyObject **result);
int PyIter_Check(PyObject *obj);
int PyGen_Check(PyObject *obj);
#define PyGen_CheckExact(op) PyGen_Check((PyObject *)(op))

PyObject *PyNumber_InPlaceAdd(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceSubtract(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceMultiply(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceTrueDivide(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceFloorDivide(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceRemainder(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlacePower(PyObject *left, PyObject *right, PyObject *mod);
PyObject *PyNumber_InPlaceLshift(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceRshift(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceAnd(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceXor(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceOr(PyObject *left, PyObject *right);
PyObject *PyNumber_InPlaceMatrixMultiply(PyObject *left, PyObject *right);
PyObject *PyNumber_MatrixMultiply(PyObject *left, PyObject *right);
PyObject *PyNumber_Add(PyObject *left, PyObject *right);
PyObject *PyNumber_Subtract(PyObject *left, PyObject *right);
PyObject *PyNumber_Multiply(PyObject *left, PyObject *right);
PyObject *PyNumber_TrueDivide(PyObject *left, PyObject *right);
PyObject *PyNumber_FloorDivide(PyObject *left, PyObject *right);
PyObject *PyNumber_Remainder(PyObject *left, PyObject *right);
PyObject *PyNumber_Power(PyObject *left, PyObject *right, PyObject *mod);
PyObject *PyNumber_Negative(PyObject *obj);
PyObject *PyNumber_Positive(PyObject *obj);
PyObject *PyNumber_Absolute(PyObject *obj);
int PyNumber_Check(PyObject *obj);
PyObject *PyNumber_Long(PyObject *obj);
PyObject *PyNumber_Float(PyObject *obj);
PyObject *PyNumber_And(PyObject *left, PyObject *right);
PyObject *PyNumber_Or(PyObject *left, PyObject *right);
PyObject *PyNumber_Xor(PyObject *left, PyObject *right);
PyObject *PyNumber_Invert(PyObject *obj);
PyObject *PyNumber_Lshift(PyObject *left, PyObject *right);
PyObject *PyNumber_Rshift(PyObject *left, PyObject *right);
PyObject *PyNumber_Index(PyObject *obj);
Py_ssize_t PyNumber_AsSsize_t(PyObject *obj, PyObject *exc);
int PyIndex_Check(PyObject *obj);

int PyMapping_Check(PyObject *obj);
Py_ssize_t PyMapping_Size(PyObject *obj);
Py_ssize_t PyMapping_Length(PyObject *obj);
PyObject *PyMapping_GetItemString(PyObject *obj, const char *key);
int PyMapping_SetItemString(PyObject *obj, const char *key, PyObject *value);
int PyMapping_HasKey(PyObject *obj, PyObject *key);
int PyMapping_HasKeyString(PyObject *obj, const char *key);
int PyMapping_GetOptionalItem(PyObject *obj, PyObject *key, PyObject **result);
int PyMapping_GetOptionalItemString(PyObject *obj, const char *key, PyObject **result);
int PyMapping_HasKeyWithError(PyObject *obj, PyObject *key);
int PyMapping_HasKeyStringWithError(PyObject *obj, const char *key);
PyObject *PyMapping_Keys(PyObject *obj);
PyObject *PyMapping_Values(PyObject *obj);
PyObject *PyMapping_Items(PyObject *obj);

PyObject *PyCapsule_New(void *pointer, const char *name, PyCapsule_Destructor destructor);
void *PyCapsule_GetPointer(PyObject *capsule, const char *name);
const char *PyCapsule_GetName(PyObject *capsule);
void *PyCapsule_GetContext(PyObject *capsule);
PyCapsule_Destructor PyCapsule_GetDestructor(PyObject *capsule);
int PyCapsule_IsValid(PyObject *capsule, const char *name);
int PyCapsule_CheckExact(PyObject *capsule);
int PyCapsule_SetContext(PyObject *capsule, void *context);
int PyCapsule_SetName(PyObject *capsule, const char *name);
int PyCapsule_SetPointer(PyObject *capsule, void *pointer);
int PyCapsule_SetDestructor(PyObject *capsule, PyCapsule_Destructor destructor);
void *PyCapsule_Import(const char *name, int no_block);

PyObject *PyTuple_New(Py_ssize_t size);
int PyTuple_SetItem(PyObject *obj, Py_ssize_t index, PyObject *value);
Py_ssize_t PyTuple_Size(PyObject *obj);
PyObject *PyTuple_GetItem(PyObject *obj, Py_ssize_t index);
PyObject *PyTuple_Pack(Py_ssize_t size, ...);
int PyTuple_Check(PyObject *obj);
int PyTuple_CheckExact(PyObject *obj);

PyObject *PyList_New(Py_ssize_t size);
int PyList_SetItem(PyObject *obj, Py_ssize_t index, PyObject *value);
PyObject *PyList_GetItem(PyObject *obj, Py_ssize_t index);
PyObject *PyList_GetItemRef(PyObject *obj, Py_ssize_t index);
Py_ssize_t PyList_Size(PyObject *obj);
int PyList_Append(PyObject *obj, PyObject *value);
int PyList_Insert(PyObject *obj, Py_ssize_t index, PyObject *value);
PyObject *PyList_AsTuple(PyObject *obj);
int PyList_Sort(PyObject *obj);
int PyList_Reverse(PyObject *obj);
int PyList_Check(PyObject *obj);
int PyList_CheckExact(PyObject *obj);

PyObject *PyDict_New(void);
void PyDict_Clear(PyObject *dict);
int PyDict_SetItem(PyObject *dict, PyObject *key, PyObject *value);
int PyDict_SetItemString(PyObject *dict, const char *key, PyObject *value);
PyObject *PyDict_GetItem(PyObject *dict, PyObject *key);
PyObject *PyDict_GetItemString(PyObject *dict, const char *key);
PyObject *PyDict_GetItemWithError(PyObject *dict, PyObject *key);
int PyDict_GetItemRef(PyObject *dict, PyObject *key, PyObject **result);
int PyDict_GetItemStringRef(PyObject *dict, const char *key, PyObject **result);
int PyDict_SetDefaultRef(PyObject *dict, PyObject *key, PyObject *default_value, PyObject **result);
PyObject *PyDict_SetDefault(PyObject *dict, PyObject *key, PyObject *default_value);
int PyDict_Pop(PyObject *dict, PyObject *key, PyObject **result);
int PyDict_PopString(PyObject *dict, const char *key, PyObject **result);
int PyDict_DelItem(PyObject *dict, PyObject *key);
int PyDict_DelItemString(PyObject *dict, const char *key);
Py_ssize_t PyDict_Size(PyObject *dict);
int PyDict_Contains(PyObject *dict, PyObject *key);
int PyDict_ContainsString(PyObject *dict, const char *key);
int PyDict_Next(PyObject *dict, Py_ssize_t *pos, PyObject **key, PyObject **value);
PyObject *PyDict_Keys(PyObject *dict);
PyObject *PyDict_Values(PyObject *dict);
PyObject *PyDict_Items(PyObject *dict);
int PyDict_Check(PyObject *obj);
int PyDict_CheckExact(PyObject *obj);

PyObject *PySet_New(PyObject *iterable);
int PySet_Add(PyObject *set, PyObject *key);
int PySet_Contains(PyObject *set, PyObject *key);
int PySet_Discard(PyObject *set, PyObject *key);
int PySet_Clear(PyObject *set);
PyObject *PySet_Pop(PyObject *set);
Py_ssize_t PySet_Size(PyObject *set);
int PySet_Check(PyObject *obj);
int PySet_CheckExact(PyObject *obj);
int PyAnySet_Check(PyObject *obj);
int PyAnySet_CheckExact(PyObject *obj);
PyObject *PyFrozenSet_New(PyObject *iterable);
int PyFrozenSet_Check(PyObject *obj);
int PyFrozenSet_CheckExact(PyObject *obj);
#define PySet_GET_SIZE(obj) PySet_Size((obj))

PyObject *PyBytes_FromString(const char *value);
PyObject *PyBytes_FromStringAndSize(const char *value, Py_ssize_t len);
char *PyBytes_AsString(PyObject *obj);
int PyBytes_AsStringAndSize(PyObject *obj, char **buffer, Py_ssize_t *length);
Py_ssize_t PyBytes_Size(PyObject *obj);
int PyBytes_Check(PyObject *obj);
int PyBytes_CheckExact(PyObject *obj);
#define PyBytes_AS_STRING(obj) PyBytes_AsString((obj))
#define PyBytes_GET_SIZE(obj) PyBytes_Size((obj))
PyObject *PyBytes_FromObject(PyObject *obj);

PyObject *PyByteArray_FromStringAndSize(const char *data, Py_ssize_t size);
int PyByteArray_Check(PyObject *obj);
int PyByteArray_CheckExact(PyObject *obj);
char *PyByteArray_AsString(PyObject *obj);
Py_ssize_t PyByteArray_Size(PyObject *obj);
int PyByteArray_Resize(PyObject *obj, Py_ssize_t size);
#define PyByteArray_AS_STRING(obj) PyByteArray_AsString((obj))
#define PyByteArray_GET_SIZE(obj) PyByteArray_Size((obj))

int PyArg_ValidateKeywordArguments(PyObject *kwargs);
int PyArg_Parse(PyObject *arg, const char *format, ...);
int PyArg_VaParse(PyObject *args, const char *format, va_list ap);
int PyArg_ParseTuple(PyObject *args, const char *format, ...);
int PyArg_ParseTupleAndKeywords(
    PyObject *args,
    PyObject *kwargs,
    const char *format,
    char **kwlist,
    ...
);
int PyArg_VaParseTupleAndKeywords(PyObject *args, PyObject *kwargs,
                                  const char *format, char **kwlist, va_list va);
PyObject *Py_BuildValue(const char *format, ...);

void PyErr_SetString(PyObject *type, const char *message);
void PyErr_SetNone(PyObject *type);
void PyErr_SetObject(PyObject *type, PyObject *value);
PyObject *PyErr_Format(PyObject *type, const char *format, ...);
PyObject *PyErr_FormatV(PyObject *type, const char *format, va_list vargs);
PyObject *PyErr_NoMemory(void);
PyObject *PyErr_SetFromErrno(PyObject *type);
PyObject *PyErr_SetFromErrnoWithFilenameObject(PyObject *type, PyObject *filenameObject);
PyObject *PyErr_NewException(const char *name, PyObject *base, PyObject *dict);
void PyErr_BadInternalCall(void);
int PyErr_WarnEx(PyObject *category, const char *message, Py_ssize_t stack_level);
int PyErr_WarnFormat(PyObject *category, Py_ssize_t stack_level, const char *format, ...);
void PyErr_WriteUnraisable(PyObject *obj);
void PyErr_Print(void);
void PyErr_PrintEx(int set_sys_last_vars);
int PyErr_CheckSignals(void);
PyObject *PyErr_Occurred(void);
void PyErr_Clear(void);
int PyErr_GivenExceptionMatches(PyObject *given, PyObject *exc);
int PyErr_ExceptionMatches(PyObject *exc);
PyObject *PyErr_GetRaisedException(void);
void PyErr_SetRaisedException(PyObject *exc);
PyObject *PyErr_GetHandledException(void);
void PyErr_SetHandledException(PyObject *value);
void PyErr_GetExcInfo(PyObject **type, PyObject **value, PyObject **traceback);
void PyErr_SetExcInfo(PyObject *type, PyObject *value, PyObject *traceback);
void PyErr_Fetch(PyObject **ptype, PyObject **pvalue, PyObject **ptraceback);
void PyErr_Restore(PyObject *type, PyObject *value, PyObject *traceback);

int PyObject_CheckBuffer(PyObject *obj);
int PyObject_GetBuffer(PyObject *obj, Py_buffer *view, int flags);
void PyBuffer_Release(Py_buffer *view);
int PyBuffer_FillInfo(Py_buffer *view, PyObject *exporter, void *buf, Py_ssize_t len, int readonly, int flags);
int PyMemoryView_Check(PyObject *obj);
PyObject *PyMemoryView_FromObject(PyObject *obj);
PyObject *PyMemoryView_FromBuffer(const Py_buffer *view);
PyObject *PyMemoryView_FromMemory(char *mem, Py_ssize_t size, int flags);
PyObject *PyMemoryView_GetContiguous(PyObject *obj, int buffertype, char order);
int PyBuffer_IsContiguous(const Py_buffer *view, char order);
Py_buffer *pcc_PyMemoryView_GET_BUFFER(PyObject *obj);
PyObject *pcc_PyMemoryView_GET_BASE(PyObject *obj);
#define PyMemoryView_GET_BUFFER(obj) pcc_PyMemoryView_GET_BUFFER((PyObject *)(obj))
#define PyMemoryView_GET_BASE(obj) pcc_PyMemoryView_GET_BASE((PyObject *)(obj))
PyObject *PyObject_Call(PyObject *callable, PyObject *args, PyObject *kwargs);
PyObject *PyObject_CallObject(PyObject *callable, PyObject *args);
PyObject *PyObject_CallNoArgs(PyObject *callable);
PyObject *PyObject_CallOneArg(PyObject *callable, PyObject *arg);
static inline PyObject *PyByteArray_FromObject(PyObject *source) {
    return PyObject_CallOneArg((PyObject *)&PyByteArray_Type, source);
}
PyObject *PyObject_Vectorcall(PyObject *callable, PyObject *const *args, size_t nargsf, PyObject *kwnames);
PyObject *PyObject_VectorcallDict(PyObject *callable, PyObject *const *args, size_t nargsf, PyObject *kwargs);
PyObject *PyObject_VectorcallMethod(PyObject *name, PyObject *const *args, size_t nargsf, PyObject *kwnames);
PyObject *PyObject_CallFunction(PyObject *callable, const char *format, ...);
PyObject *PyObject_CallMethod(PyObject *obj, const char *name, const char *format, ...);
PyObject *PyObject_CallMethodNoArgs(PyObject *obj, PyObject *name);
PyObject *PyObject_CallMethodOneArg(PyObject *obj, PyObject *name, PyObject *arg);
PyObject *PyObject_CallFunctionObjArgs(PyObject *callable, ...);
PyObject *PyObject_CallMethodObjArgs(PyObject *obj, PyObject *name, ...);
int Py_IsInitialized(void);
int Py_IsFinalizing(void);
void Py_Initialize(void);
void Py_InitializeEx(int install_handlers);
const char *Py_GetVersion(void);
/* The values of Py_GetConstant. */
#define Py_CONSTANT_NONE 0
#define Py_CONSTANT_FALSE 1
#define Py_CONSTANT_TRUE 2
#define Py_CONSTANT_ELLIPSIS 3
#define Py_CONSTANT_NOT_IMPLEMENTED 4
#define Py_CONSTANT_ZERO 5
#define Py_CONSTANT_ONE 6
#define Py_CONSTANT_EMPTY_STR 7
#define Py_CONSTANT_EMPTY_BYTES 8
#define Py_CONSTANT_EMPTY_TUPLE 9
PyObject *Py_GetConstant(unsigned int constant_id);
PyObject *Py_GetConstantBorrowed(unsigned int constant_id);
void Py_IncRef(PyObject *op);
void Py_DecRef(PyObject *op);
void _Py_IncRef(PyObject *op);
void _Py_DecRef(PyObject *op);
PyObject *PyErr_NewExceptionWithDoc(const char *name, const char *doc, PyObject *base, PyObject *dict);
void PyErr_DisplayException(PyObject *exc);
void PyErr_Display(PyObject *type, PyObject *value, PyObject *tb);
int PyTraceBack_Print(PyObject *tb, PyObject *file);
#define PyModule_Check(op) PyObject_TypeCheck((PyObject *)(op), &PyModule_Type)
#define PyModule_CheckExact(op) Py_IS_TYPE((PyObject *)(op), &PyModule_Type)
PyGILState_STATE PyGILState_Ensure(void);
void PyGILState_Release(PyGILState_STATE state);
int PyGILState_Check(void);

int PyRange_Check(PyObject *obj);
int PySequence_Check(PyObject *obj);
Py_ssize_t PySequence_Size(PyObject *obj);
Py_ssize_t PySequence_Length(PyObject *obj);
PyObject *PySequence_GetItem(PyObject *obj, Py_ssize_t index);
PyObject *PySequence_GetSlice(PyObject *obj, Py_ssize_t low, Py_ssize_t high);
int PySequence_SetSlice(PyObject *obj, Py_ssize_t low, Py_ssize_t high, PyObject *value);
int PySequence_DelSlice(PyObject *obj, Py_ssize_t low, Py_ssize_t high);
int PySequence_SetItem(PyObject *obj, Py_ssize_t index, PyObject *value);
int PySequence_DelItem(PyObject *obj, Py_ssize_t index);
int PySequence_Contains(PyObject *obj, PyObject *value);
PyObject *PySequence_Concat(PyObject *left, PyObject *right);
PyObject *PySequence_Repeat(PyObject *obj, Py_ssize_t count);
PyObject *PySequence_InPlaceConcat(PyObject *left, PyObject *right);
PyObject *PySequence_InPlaceRepeat(PyObject *obj, Py_ssize_t count);
PyObject *PySequence_Fast(PyObject *obj, const char *message);
Py_ssize_t PySequence_Fast_GET_SIZE(PyObject *obj);
PyObject **PySequence_Fast_ITEMS(PyObject *obj);
PyObject *PySequence_List(PyObject *obj);
PyObject *PySequence_Tuple(PyObject *obj);

PyObject *PyModule_Create2(PyModuleDef *def, int api_version);
PyObject *PyModule_NewObject(PyObject *name);
const char *PyModule_GetName(PyObject *module);
PyObject *PyModule_GetNameObject(PyObject *module);
const char *PyModule_GetFilename(PyObject *module);
PyObject *PyModule_GetFilenameObject(PyObject *module);
PyObject *PyModule_GetDict(PyObject *module);
void *PyModule_GetState(PyObject *module);
PyModuleDef *PyModule_GetDef(PyObject *module);
PyObject *PyState_FindModule(PyModuleDef *def);
int PyModule_AddObject(PyObject *module, const char *name, PyObject *value);
int PyModule_AddObjectRef(PyObject *module, const char *name, PyObject *value);
int PyModule_AddType(PyObject *module, PyTypeObject *type);
int PyModule_Add(PyObject *module, const char *name, PyObject *value);
int PyModule_AddIntConstant(PyObject *module, const char *name, long value);
int PyModule_AddStringConstant(PyObject *module, const char *name, const char *value);
#define PyModule_Create(def) PyModule_Create2((def), PYTHON_API_VERSION)

PyObject *PyImport_ImportModule(const char *name);

#if __has_builtin(__builtin_pcc_slot_value) && !defined(__cplusplus)
/* A value read projects a class to its C type. Taking the address yields
 * contiguous borrowed slots of the tuple payload, including for subclasses. */
PyObject **_PyTuple_Items(PyObject *obj);
#define PyTuple_GET_ITEM(obj, index) __builtin_pcc_slot_value( \
    PyTuple_GetItem((PyObject *)(obj), (index)), _PyTuple_Items((PyObject *)(obj))[(index)])
#else
#define PyTuple_GET_ITEM(obj, index) PyTuple_GetItem((obj), (index))
#endif
#define PyTuple_GET_SIZE(obj) PyTuple_Size((obj))
void pcc_capi_tuple_set_slot(PyObject *obj, Py_ssize_t index, PyObject *value);
#define PyTuple_SET_ITEM(obj, index, value) \
    pcc_capi_tuple_set_slot((PyObject *)(obj), (index), (PyObject *)(value))
#define PyList_GET_ITEM(obj, index) PyList_GetItem((obj), (index))
#define PyList_GET_SIZE(obj) PyList_Size((obj))
#define PyList_SET_ITEM(obj, index, value) ((void)PyList_SetItem((obj), (index), (value)))
#define PySequence_Fast_GET_ITEM(obj, index) (PySequence_Fast_ITEMS(obj)[index])

#ifdef __cplusplus
}
#endif

#endif
