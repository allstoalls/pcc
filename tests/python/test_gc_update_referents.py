"""Backend-4 remap plumbing: pcc_gc_visit_object_slots (C harness).

Stage-2 plumbing from docs/plans/gc4-relocation-remap-plan.md: the
slot-ADDRESS walker that relocation remap, tracing and sweeping share.
The probe builds containers through the public C API, counts the slots
the walker hands out per role (owned / borrowed / update-only), and
proves in-place rewrite through a public accessor. Coverage parity with
the trace walker is a review obligation (same per-type switch); this
gate covers the representative container types end-to-end.
"""

from __future__ import annotations

import ast
import os
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded
from py_class_sources import joined_source_path

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STRICT_OBJECT_SLOTS = RUNTIME_DIR / "py" / "freestanding_gc_object_slots.py"
STRICT_BACKEND0_SLOTS = (
    RUNTIME_DIR / "py" / "freestanding_gc_cycle_slots.py"
)
STRICT_BACKEND0_COLLECTOR = (
    RUNTIME_DIR / "py" / "freestanding_gc_cycle_collector.py"
)
STRICT_COMMON_MARK_CYCLE = (
    RUNTIME_DIR / "py" / "freestanding_gc_common_mark_cycle.py"
)
STRICT_RELOCATION_REMAP = (
    RUNTIME_DIR / "py" / "freestanding_gc_relocation_remap.py"
)
STRICT_RELOCATION_PAYLOAD = (
    RUNTIME_DIR / "py" / "freestanding_gc_relocation_payload.py"
)
STRICT_SWEEP_SLOTS = RUNTIME_DIR / "py" / "freestanding_gc_sweep_slots.py"
STRICT_TRACING_SWEEP_COLLECTOR = (
    RUNTIME_DIR / "py" / "freestanding_gc_tracing_sweep_collector.py"
)


def _body(path, name):
    text = path.read_text()
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name)
    return ast.get_source_segment(text,node)


def _cc() -> str:
    return os.environ.get("CC", "cc")


def test_pyclass_layout_matches_pcc_python_mirror(tmp_path):
    """The C struct is the owner; the port's complete layout table is checked."""
    src = tmp_path / "pyclass_layout_probe.c"
    exe = tmp_path / "pyclass_layout_probe.out"
    fields = (
        "h",
        "name",
        "n_bases",
        "bases",
        "n_mro",
        "mro",
        "n_methods",
        "methods",
        "n_fields",
        "field_names",
        "instance_size",
        "type_tag_alloc",
        "del_method",
        "attrs",
        "metaclass",
    )
    emit_fields = "\n".join(
        f'    printf("class.{field} %zu\\n", offsetof(PyClassObject, {field}));'
        for field in fields
    )
    src.write_text(
        textwrap.dedent(
            f"""
            #include "py_internal.h"
            #include <stddef.h>
            #include <stdio.h>

            int main(void) {{
                printf("class.size %zu\\n", sizeof(PyClassObject));
            {emit_fields}
                printf("method.size %zu\\n", sizeof(PyClassMethod));
                printf("method.name %zu\\n", offsetof(PyClassMethod, name));
                printf("method.func %zu\\n", offsetof(PyClassMethod, func));
                return 0;
            }}
            """
        ).lstrip(),
        encoding="utf-8",
    )
    build = subprocess.run(
        [
            _cc(),
            "-std=c11",
            f"-I{RUNTIME_DIR / 'include'}",
            f"-I{RUNTIME_DIR / 'src'}",
            str(src),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
    c_layout = {
        name: int(offset)
        for name, offset in (line.split() for line in result.stdout.splitlines())
    }

    # Compare against the GENERATED ABI constants, not against numbers repeated
    # in py_class.py's prose.  That module's own docstring states the rule --
    # "Numeric copies do not belong in this prose: the C headers and generator
    # are the layout authority" -- so the layout table this test used to parse
    # was deliberately removed, and the test kept requiring it.  Reading the
    # generated constants checks the same invariant (port offsets equal C
    # offsets) against the artifact that is actually authoritative.
    from pcc.runtime.py import py_abi_constants as abi

    mirror_layout = {
        "class.size": abi.PYCLASSOBJECT_SIZE,
        "class.h": 0,
        "class.name": abi.PYCLASSOBJECT_NAME_OFFSET,
        "class.n_bases": abi.PYCLASSOBJECT_N_BASES_OFFSET,
        "class.bases": abi.PYCLASSOBJECT_BASES_OFFSET,
        "class.n_mro": abi.PYCLASSOBJECT_N_MRO_OFFSET,
        "class.mro": abi.PYCLASSOBJECT_MRO_OFFSET,
        "class.n_methods": abi.PYCLASSOBJECT_N_METHODS_OFFSET,
        "class.methods": abi.PYCLASSOBJECT_METHODS_OFFSET,
        "class.n_fields": abi.PYCLASSOBJECT_N_FIELDS_OFFSET,
        "class.field_names": abi.PYCLASSOBJECT_FIELD_NAMES_OFFSET,
        "class.instance_size": abi.PYCLASSOBJECT_INSTANCE_SIZE_OFFSET,
        "class.type_tag_alloc": abi.PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET,
        "class.del_method": abi.PYCLASSOBJECT_DEL_METHOD_OFFSET,
        "class.attrs": abi.PYCLASSOBJECT_ATTRS_OFFSET,
        "class.metaclass": abi.PYCLASSOBJECT_METACLASS_OFFSET,
        "method.size": abi.PYCLASSMETHOD_SIZE,
        "method.name": abi.PYCLASSMETHOD_NAME_OFFSET,
        "method.func": abi.PYCLASSMETHOD_FUNC_OFFSET,
    }

    assert set(mirror_layout) == set(c_layout)
    assert mirror_layout == c_layout

    substrate_source = (RUNTIME_DIR / "py" / "py_substrate.py").read_text(
        encoding="utf-8"
    )
    object_root = substrate_source.split("def py_subs_object_root():", 1)[1]
    object_root = object_root.split("\ndef ", 1)[0]
    # The port allocates through the named ABI constant, not a literal, so pin
    # the constant's value (already checked equal to the C offset above) and
    # assert the named form.  Requiring the literal made this fail as soon as
    # the magic number was replaced by the generated constant.
    class_size = c_layout["class.size"]
    assert abi.PYCLASSOBJECT_SIZE == class_size
    assert "r = malloc(PYCLASSOBJECT_SIZE)" in object_root
    assert "memset(r, 0, PYCLASSOBJECT_SIZE)" in object_root

    visitor_source = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")
    visitor = visitor_source.split("def _visit_class_slots(", 1)[1].split(
        "\ndef ", 1
    )[0]
    # The visitor reads its offsets through abi_constant("object.class.<field>")
    # rather than literals.  Assert the named form and separately pin each
    # constant's value against the C offset, which is strictly stronger than
    # matching a literal: a wrong constant now fails, and a renamed-but-correct
    # spelling no longer does.
    for field, accessor in (
        ("n_bases", "load_i32"),
        ("bases", "load_ptr"),
        ("n_mro", "load_i32"),
        ("mro", "load_ptr"),
        ("n_methods", "load_i32"),
        ("methods", "load_ptr"),
    ):
        literal = f"{accessor}(o, {c_layout[f'class.{field}']})"
        named = f'{accessor}(o, abi_constant("object.class.{field}_offset"))'
        assert literal in visitor or named in visitor, (
            f"{field}: neither {literal!r} nor {named!r} found"
        )
    for field in ("del_method", "attrs", "metaclass"):
        literal = f"{c_layout[f'class.{field}']},"
        named = f'abi_constant("object.class.{field}_offset")'
        assert literal in visitor or named in visitor, (
            f"{field}: neither literal offset nor named constant found"
        )

    internal_header = (RUNTIME_DIR / "src" / "py_internal.h").read_text(
        encoding="utf-8"
    )
    for field in fields:
        assert f"PCC_ASSERT_CLASS_OFFSET({field}," in internal_header


def test_del_method_is_update_only_in_both_runtime_sources():
    py_dunder = (RUNTIME_DIR / "py" / "py_dunder.py").read_text(encoding="utf-8")
    py_class = joined_source_path(RUNTIME_DIR / "py" / "py_class.py").read_text(encoding="utf-8")
    py_gc = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")

    py_dispatch = py_dunder.split("def py_user_del_dispatch(o) -> None:", 1)[1]
    py_dispatch = py_dispatch.split("\n@c_abi_export", 1)[0]
    assert 'py_class_lookup(cls, cstr("__del__"))' in py_dispatch
    assert "load_ptr(cls, 96)" not in py_dispatch
    assert "store_ptr(cls, 96" not in py_dispatch

    py_add = py_class.split("def py_class_add_method(cls, name, func) -> None:", 1)[1]
    py_add = py_add.split("\n@c_abi_export", 1)[0]
    assert "store_ptr(cls, PYCLASSOBJECT_DEL_METHOD_OFFSET, func)" in py_add
    assert "_class_note_borrowed_metadata_slot_store" in py_add

    py_gc_class = py_gc.split("def _visit_class_slots(", 1)[1]
    py_gc_class = py_gc_class.split("\ndef ", 1)[0]
    assert 'abi_constant("object.class.del_method_offset")' in py_gc_class


def test_c_finalizer_ignores_stale_update_only_del_alias(tmp_path, pcc_runtime_archive):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "del_method_update_only_probe.c"
    exe = tmp_path / "del_method_update_only_probe.out"
    src.write_text(
        textwrap.dedent(
            """
            #include "py_internal.h"
            #include <stdio.h>

            static int semantic_hits = 0;
            static int stale_hits = 0;

            static PyObject *semantic_del(PyObject *captures, PyObject *args) {
                (void)captures;
                (void)args;
                semantic_hits++;
                return py_int_from_i64(1);
            }

            static PyObject *stale_del(PyObject *captures, PyObject *args) {
                (void)captures;
                (void)args;
                stale_hits++;
                return py_int_from_i64(2);
            }

            int main(void) {
                PyClassObject *cls = py_class_new("Probe", NULL, 0, NULL, 0);
                PyObject *semantic = py_func_new_named(
                    (void *)semantic_del, NULL, "semantic_del"
                );
                PyObject *stale = py_func_new_named(
                    (void *)stale_del, NULL, "stale_del"
                );
                if (cls == NULL || semantic == NULL || stale == NULL) return 10;
                py_class_add_method(cls, "__del__", semantic);

                /* The alias participates in GC pointer updating but is not the
                 * semantic lookup owner.  Poison it to make cache reads fail. */
                cls->del_method = stale;
                PyObject *inst = py_instance_new(cls);
                if (inst == NULL) return 11;
                py_user_del_dispatch(inst);

                printf("%d\\n", semantic_hits == 1);
                printf("%d\\n", stale_hits == 0);
                printf("%d\\n", cls->del_method == stale);
                return 0;
            }
            """
        ).lstrip(),
        encoding="utf-8",
    )
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == ["1", "1", "1"]


_PROBE = """
#include "py_internal.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int64_t pcc_gc_visit_object_slots(
    PyObject *o,
    void (*visit)(PyObject **slot, int64_t role, void *ctx),
    void *ctx
);
void py_class_set_metaclass(PyClassObject *cls, PyClassObject *metaclass);

/* Slot roles: 1 owned (traced and updated), 2 borrowed (traced, not
 * owned), 3 update-only metadata (rewritten on relocation, never a mark
 * edge).  Index 0 counts any other role, which must never appear. */
static int64_t g_roles[4];
static PyObject *g_sentinel = NULL;
static PyObject *g_rewrite_target = NULL;

static void count_and_rewrite(PyObject **slot, int64_t role, void *ctx) {
    (void)ctx;
    if (role >= 1 && role <= 3) {
        g_roles[role]++;
    } else {
        g_roles[0]++;
    }
    if (g_rewrite_target != NULL && *slot == g_rewrite_target) {
        *slot = g_sentinel;
    }
}

static int visit_expect(
    PyObject *o, int64_t owned, int64_t borrowed, int64_t update_only
) {
    memset(g_roles, 0, sizeof g_roles);
    if (pcc_gc_visit_object_slots(o, count_and_rewrite, NULL) != 1) return 0;
    return g_roles[0] == 0
        && g_roles[1] == owned
        && g_roles[2] == borrowed
        && g_roles[3] == update_only;
}

int main(void) {
    g_sentinel = py_str_new("SENTINEL", 8);

    /* list [10, 20, 30]: 3 owned slots; rewrite the 20 in place */
    PyObject *lst = py_list_new(4);
    PyObject *twenty = py_str_new("twenty", 6);
    py_list_append(lst, py_int_from_i64(10));
    py_list_append(lst, twenty);
    py_list_append(lst, py_int_from_i64(30));
    g_rewrite_target = twenty;
    printf("%d\\n", visit_expect(lst, 3, 0, 0));
    PyObject *got = py_list_getitem(lst, 1);
    printf("%d\\n", got == g_sentinel);

    /* tuple (1, 2): 2 slots */
    PyObject *tup = py_tuple_new(2);
    py_tuple_set_item(tup, 0, py_int_from_i64(1));
    py_tuple_set_item(tup, 1, py_int_from_i64(2));
    g_rewrite_target = NULL;
    printf("%d\\n", visit_expect(tup, 2, 0, 0));

    /* dict {"a": 1, "b": 2}: 2 entries -> 4 slots */
    PyObject *d = py_dict_new();
    py_dict_set(d, py_str_new("a", 1), py_int_from_i64(1));
    py_dict_set(d, py_str_new("b", 1), py_int_from_i64(2));
    printf("%d\\n", visit_expect(d, 4, 0, 0));

    /* set {"x"}: 1 occupied key slot */
    PyObject *s = py_set_new();
    py_set_add(s, py_str_new("x", 1));
    printf("%d\\n", visit_expect(s, 1, 0, 0));

    /* non-container (str): handled with zero slots, no crash */
    printf("%d\\n", visit_expect(g_sentinel, 0, 0, 0));

    /* instance: borrowed cls + declared fields + dynamic attrs slot */
    const char *field_names[2] = {"a", "b"};
    PyClassObject *cls = py_class_new("Probe", NULL, 0, field_names, 2);
    PyObject *inst_obj = py_instance_new(cls);
    PyInstanceObject *inst = (PyInstanceObject *)inst_obj;
    PyObject *field_value = py_str_new("field", 5);
    py_instance_set_field(inst, 0, field_value);
    py_instance_setattr(inst, "dyn", py_str_new("dyn", 3));
    g_rewrite_target = field_value;
    printf("%d\\n", visit_expect(inst_obj, 3, 1, 0));
    PyObject *field_got = py_instance_get_field(inst, 0);
    printf("%d\\n", field_got == g_sentinel);

    /* class: borrowed bases + update-only MRO, method and __del__
     * metadata + owned attrs and metaclass (a retaining relation since
     * f3a043008, stored through its public setter) */
    PyClassObject *base_cls = py_class_new("Base", NULL, 0, NULL, 0);
    PyClassObject *meta_cls = py_class_new("Meta", NULL, 0, NULL, 0);
    PyClassObject *klass = (PyClassObject *)pcc_gc_alloc(
        sizeof(PyClassObject), PY_TYPE_CLASS, 0
    );
    if (base_cls == NULL || meta_cls == NULL || klass == NULL) return 10;
    memset((char *)klass + sizeof(PyObjectHeader), 0,
           sizeof(PyClassObject) - sizeof(PyObjectHeader));
    klass->n_bases = 1;
    klass->bases = (PyClassObject **)calloc(1, sizeof(PyClassObject *));
    klass->n_mro = 1;
    klass->mro = (PyClassObject **)calloc(1, sizeof(PyClassObject *));
    klass->n_methods = 1;
    klass->methods = (PyClassMethod *)calloc(1, sizeof(PyClassMethod));
    if (klass->bases == NULL || klass->mro == NULL || klass->methods == NULL) {
        return 11;
    }
    klass->bases[0] = base_cls;
    klass->mro[0] = base_cls;
    klass->methods[0].func = py_str_new("method", 6);
    klass->del_method = py_str_new("del", 3);
    klass->attrs = py_dict_new();
    py_class_set_metaclass(klass, meta_cls);
    g_rewrite_target = klass->attrs;
    printf("%d\\n", visit_expect((PyObject *)klass, 2, 1, 3));
    printf("%d\\n", klass->attrs == g_sentinel);
    return 0;
}
"""


def test_object_slot_visitor_counts_roles_and_rewrites(tmp_path, pcc_runtime_archive):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "object_slot_visitor_probe.c"
    exe = tmp_path / "object_slot_visitor_probe.out"
    src.write_text(textwrap.dedent(_PROBE).lstrip(), encoding="utf-8")
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == [
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
    ]


@pytest.mark.xdist_group(name="cext_slot_traversal")
@pytest.mark.parametrize("cast_slot", (False, True))
def test_object_slot_visitor_routes_capi_extension_object_slots(
    tmp_path, pcc_runtime_archive, cast_slot,
):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "object_slot_visitor_cext_probe.c"
    exe = tmp_path / "object_slot_visitor_cext_probe.out"
    defines = "#define CAST_SLOT 1\n" if cast_slot else ""
    src.write_text(
        defines + textwrap.dedent("""
        #include "Python.h"
        #include <stdio.h>
        #include <stddef.h>

        int64_t pcc_gc_visit_object_slots(
            PyObject *o,
            void (*visit)(PyObject **slot, int64_t role, void *ctx),
            void *ctx
        );

        typedef struct ProbeCextObject {
            PyObject ob_base;
            PyObject *child;
        } ProbeCextObject;

        static int evaluations;
        static PyObject **child_slot(ProbeCextObject *obj) {
            evaluations++;
            return &obj->child;
        }

        static int probe_traverse(PyObject *self, visitproc visit, void *arg) {
            ProbeCextObject *obj = (ProbeCextObject *)self;
        #ifdef CAST_SLOT
            Py_VISIT((PyObject *)(void *)*child_slot(obj));
        #else
            Py_VISIT(obj->child);
        #endif
            return 0;
        }

        static PyTypeObject ProbeType = {
            .tp_name = "pcc_probe.Cext",
            .tp_basicsize = sizeof(ProbeCextObject),
            .tp_flags = Py_TPFLAGS_DEFAULT | Py_TPFLAGS_HAVE_GC,
            .tp_traverse = probe_traverse,
        };

        static int64_t g_count = 0;
        static int64_t g_role = 0;
        static PyObject *g_sentinel = NULL;
        static PyObject *g_rewrite_target = NULL;

        static void count_and_rewrite(PyObject **slot, int64_t role, void *ctx) {
            (void)ctx;
            g_count++;
            g_role = role;
            if (g_rewrite_target != NULL && *slot == g_rewrite_target) {
                *slot = g_sentinel;
            }
        }

        int main(void) {
            if (PyType_Ready(&ProbeType) != 0) return 2;
            g_sentinel = py_str_new("SENTINEL", 8);
            PyObject *child = py_str_new("cext-child", 10);
            ProbeCextObject *obj = (
                ProbeCextObject *
            )PyType_GenericAlloc(&ProbeType, 0);
            if (g_sentinel == NULL || child == NULL || obj == NULL) return 3;

            pcc_gc_store_ptr((PyObject *)obj, &obj->child, child);
            g_count = 0;
            g_rewrite_target = child;
            evaluations = 0;
            int64_t handled = pcc_gc_visit_object_slots(
                (PyObject *)obj, count_and_rewrite, NULL
            );
        #ifdef CAST_SLOT
            if (evaluations != 1) return 4;
        #endif

            printf("%d\\n", handled == 1 && g_count == 1 && g_role == 1);
            printf("%d\\n", obj->child == g_sentinel);
            printf("%d\\n", obj->ob_base.ob_type == &ProbeType);
            return 0;
        }
        """).lstrip(),
        encoding="utf-8",
    )
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == ["1", "1", "1"]


def test_capi_extension_dynamic_object_finalizer_and_dealloc_dispatch(tmp_path, pcc_runtime_archive):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "cext_dynamic_dealloc_probe.c"
    exe = tmp_path / "cext_dynamic_dealloc_probe.out"
    src.write_text(
        textwrap.dedent("""
        #define PY_SSIZE_T_CLEAN
        #include "Python.h"
        #include <stdint.h>
        #include <stdio.h>

        void py_user_del_dispatch(PyObject *o);

        typedef struct ProbeManagedObject {
            PyObject_HEAD
            long value;
        } ProbeManagedObject;

        static long dealloc_hits = 0;

        static void probe_managed_dealloc(PyObject *self) {
            (void)self;
            dealloc_hits += 1;
        }

        static PyTypeObject ProbeManagedType = {
            PyVarObject_HEAD_INIT(NULL, 0)
            .tp_name = "pcc_probe.Managed",
            .tp_basicsize = sizeof(ProbeManagedObject),
            .tp_flags = Py_TPFLAGS_DEFAULT | PCC_TPFLAGS_MANAGED_DEALLOC,
            .tp_dealloc = probe_managed_dealloc,
            .tp_new = PyType_GenericNew,
        };

        int main(void) {
            if (PyType_Ready(&ProbeManagedType) != 0) return 2;
            PyObject *obj = PyType_GenericNew(&ProbeManagedType, NULL, NULL);
            if (obj == NULL) return 3;

            PyObjectHeader *header = (PyObjectHeader *)obj;
            int32_t tag_before = header->type_tag;
            py_user_del_dispatch(obj);

            printf("%d\\n", header->type_tag == tag_before);
            printf("%d\\n", (header->flags & 4) == 0);  /* PY_FLAG_FINALIZED */
            printf("%d\\n", dealloc_hits == 0);

            Py_DECREF(obj);
            printf("%d\\n", dealloc_hits == 1);
            return 0;
        }
        """).lstrip(),
        encoding="utf-8",
    )
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.splitlines() == ["1", "1", "1", "1"]


def test_capi_extension_object_slot_contract_source():
    header = (RUNTIME_DIR / "src" / "py_internal.h").read_text(encoding="utf-8")
    visit_port = (RUNTIME_DIR / "py" / "py_capi_visit_runtime.py").read_text(
        encoding="utf-8"
    )

    assert "int pcc_capi_visit_cext_object_slots(" in header

    cext_visit = "pcc_capi_visit_cext_object_slots(o, visit, ctx)"

    cext_exclude = "pcc_capi_is_cext_type_tag((int64_t)tag) != 0"
    user_instance_catchall = (
        "tag == PY_TYPE_INSTANCE || tag >= PY_TYPE_USER_CLASS_START"
    )

    assert '@c_abi_typed_export("pcc_capi_visit_cext_object_slots"' in visit_port


def test_pcc_python_cext_object_slot_bridge_source():
    header = (RUNTIME_DIR / "src" / "py_internal.h").read_text(encoding="utf-8")
    visit_port = (RUNTIME_DIR / "py" / "py_capi_visit_runtime.py").read_text(
        encoding="utf-8"
    )
    strict_slots_py = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")
    gc_backend_py = (RUNTIME_DIR / "py" / "py_gc_backend.py").read_text(encoding="utf-8")
    obj_gc_py = (RUNTIME_DIR / "py" / "py_obj_gc.py").read_text(encoding="utf-8")
    collector_py = STRICT_BACKEND0_COLLECTOR.read_text(encoding="utf-8")

    assert "PccPyObjSlotVisitorI64" in header
    assert "int pcc_capi_visit_cext_object_slots_i64(" in header
    assert '@c_abi_typed_export("pcc_capi_visit_cext_object_slots_i64"' in visit_port
    assert "pcc_capi_visit_cext_object_slot_i64_adapter" in visit_port
    strict_i64_bridge = visit_port.split(
        'def pcc_capi_visit_cext_object_slots_i64(', 1
    )[1]
    assert 'function_addr("pcc_capi_visit_cext_object_slot_i64_adapter")' in (
        strict_i64_bridge
    )
    assert 'function_addr("pcc_capi_visit_cext_object_slot_ref")' not in (
        strict_i64_bridge
    )

    assert "pcc_capi_visit_cext_object_slots_i64 = extern(" in strict_slots_py
    strict_dispatch = strict_slots_py.split(
        # The port migrated its return annotations from `int` to explicit
        # `i64`; split on the signature without the annotation so the marker
        # survives the next such migration too.
        "def pcc_gc_visit_object_slots(o, visitor, context)", 1
    )[1]
    cext_call = "pcc_capi_visit_cext_object_slots_i64("
    assert cext_call in strict_dispatch
    assert strict_dispatch.index("pcc_gc_visit_object_slots_slice(") < (
        strict_dispatch.index(cext_call)
    )

    assert "pcc_gc_visit_object_slots = extern(" in obj_gc_py
    append_body = obj_gc_py.split(
        "def _append_referents_to(o, out) -> None:", 1
    )[1].split("\ndef ", 1)[0]
    assert "pcc_gc_visit_object_slots(" in append_body
    assert "_py_obj_gc_visit_append_slot" in append_body
    assert "pcc_capi_visit_cext_object_slots_i64" not in obj_gc_py

    backend0_slots = STRICT_BACKEND0_SLOTS.read_text(encoding="utf-8")
    assert "pcc_gc_visit_object_slots = extern(" in backend0_slots
    assert "pcc_capi_visit_cext_object_slots_i64" not in backend0_slots


def test_capi_extension_dynamic_tags_do_not_use_instance_layout_source():
    instance = _body(STRICT_OBJECT_SLOTS, "_visit_instance_slots")
    assert instance.index("pcc_capi_is_cext_type_tag(tag)") < instance.index('abi_constant("object.instance.cls_offset")')
    sliced = _body(STRICT_OBJECT_SLOTS, "pcc_gc_visit_object_slots_slice")
    assert sliced.index("pcc_capi_is_cext_type_tag(tag)") < sliced.index('abi_constant("object.instance.cls_offset")')
    exact = _body(STRICT_BACKEND0_COLLECTOR, "_dealloc_unreachable")
    assert exact.index("pcc_capi_dealloc_cext_object(obj, tag)") < exact.index("py_instance_dealloc(obj)",exact.index("pcc_capi_dealloc_cext_object(obj, tag)"))
    assert "pcc_capi_is_cext_type_tag(tag) == 0" in _body(STRICT_BACKEND0_COLLECTOR,"_maybe_finalize_unreachable")
    dispatch = _body(RUNTIME_DIR/"py/py_obj_dealloc.py","_dealloc_dispatch")
    cext = dispatch.index("pcc_capi_dealloc_cext_object(o, tag)")
    assert cext < dispatch.index("py_instance_dealloc(o)",cext)


def test_weakref_target_is_update_only_slot_contract_source():
    py_source = (RUNTIME_DIR / "py" / "py_gc_backend.py").read_text(encoding="utf-8")
    py_obj_gc_source = (RUNTIME_DIR / "py" / "py_obj_gc.py").read_text(encoding="utf-8")
    strict_source = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")

    weak_body = strict_source.split(
        "def _visit_weakref_slots(o, visitor, context)", 1
    )[1].split("\ndef ", 1)[0]
    weak_compact = "".join(weak_body.split())
    assert '!=abi_constant("object.type.weakref")' in weak_compact
    assert "_visit_slot(o,16,3,visitor,context)" in weak_compact
    assert "_visit_slot(o,24,1,visitor,context)" in weak_compact

    fixed_body = strict_source.split(
        "def _visit_fixed_owner_slots(o, visitor, context)", 1
    )[1].split("def _visit_weakref_slots(", 1)[0]
    assert 'tag == abi_constant("object.type.weakref")' not in fixed_body

    dispatch = strict_source.split(
        # The port migrated its return annotations from `int` to explicit
        # `i64`; split on the signature without the annotation so the marker
        # survives the next such migration too.
        "def pcc_gc_visit_object_slots(o, visitor, context)", 1
    )[1]
    assert "pcc_gc_visit_object_slots_slice(" in dispatch
    strict_slice = strict_source.split(
        "def pcc_gc_visit_object_slots_slice(", 1
    )[1].split('@c_abi_export("pcc_gc_visit_object_slots")', 1)[0]
    assert 'tag == abi_constant("object.type.weakref")' in strict_slice
    assert "role = 3" in strict_slice
    backend0_slots = STRICT_BACKEND0_SLOTS.read_text(encoding="utf-8")
    sweep_slots = STRICT_SWEEP_SLOTS.read_text(encoding="utf-8")
    assert "pcc_gc_visit_object_slots = extern(" in backend0_slots
    for callback in (
        "pcc_gc_cycle_subtract_slot",
        "pcc_gc_cycle_mark_slot",
    ):
        assert callback in backend0_slots
    assert "pcc_gc_cycle_clear_slot" in sweep_slots
    append_body = py_obj_gc_source.split(
        "def _append_referents_to(o, out) -> None:", 1
    )[1].split("\ndef ", 1)[0]
    assert "pcc_gc_visit_object_slots(" in append_body


def test_object_slot_contract_exposes_precise_full_and_sliced_visitors():
    source = STRICT_OBJECT_SLOTS.read_text()
    for name in ("pcc_gc_visit_object_slots", "pcc_gc_visit_object_slots_slice"):
        assert '@c_abi_export("' + name + '")' in source
    body = _body(STRICT_OBJECT_SLOTS,"pcc_gc_visit_object_slots")
    assert body.index("pcc_gc_visit_object_slots_slice(") < body.index("pcc_capi_visit_cext_object_slots_i64(")


def test_owned_edges_are_loaded_by_both_incremental_and_exact_mark_and_subtract():
    incremental = RUNTIME_DIR / "py/freestanding_gc_cycle_incremental.py"
    for path,names in [(STRICT_BACKEND0_SLOTS,("pcc_gc_cycle_subtract_slot","pcc_gc_cycle_mark_slot")),
                       (incremental,("_subtract_slot","_mark_slot"))]:
        for name in names:
            body = _body(path,name)
            assert body.index("if role == 3") < body.index("pcc_gc_load_ptr(null(), slot)")


def test_no_pointer_slot_families_are_explicitly_classified_source():
    py_source = (RUNTIME_DIR / "py" / "py_gc_backend.py").read_text(encoding="utf-8")
    strict_source = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")
    py_helper_start = strict_source.index("def _has_no_pointer_slots(o)")
    py_helper_end = strict_source.index(
        "def pcc_gc_visit_object_slots(", py_helper_start
    )
    py_helper_body = strict_source[py_helper_start:py_helper_end]
    for token in (
        'abi_constant("object.type.none")',
        'abi_constant("object.type.bool")',
        'abi_constant("object.type.int")',
        'abi_constant("object.type.float")',
        'abi_constant("object.type.str")',
        'abi_constant("object.type.complex")',
        'abi_constant("object.type.bytes")',
        'abi_constant("object.type.bytearray")',
        'abi_constant("object.type.cpy_handle")',
        'abi_constant("object.type.thread_lock")',
        'abi_constant("object.type.thread_rlock")',
        'abi_constant("object.type.thread_event")',
        'abi_constant("object.type.thread_condition")',
        'abi_constant("object.type.thread_semaphore")',
    ):
        assert token in py_helper_body

    assert "_has_no_pointer_slots(o)" in _body(STRICT_OBJECT_SLOTS, "pcc_gc_visit_object_slots_slice")
    assert "pcc_gc_visit_object_slots_slice(" in _body(STRICT_OBJECT_SLOTS,"pcc_gc_visit_object_slots")


def test_current_runtime_type_tags_have_a_finite_slot_classification_source():
    """A new concrete runtime tag must declare whether it owns object slots."""
    public_header = (RUNTIME_DIR / "include" / "py_runtime.h").read_text(
        encoding="utf-8"
    )
    internal_header = (RUNTIME_DIR / "src" / "py_internal.h").read_text(
        encoding="utf-8"
    )

    type_enum = public_header.split("enum {", 1)[1].split("};", 1)[0]
    current_tags = set(re.findall(r"\b(PY_TYPE_[A-Z0-9_]+)\s*=", type_enum))

    pointerless = {
        "PY_TYPE_NONE",
        # The immortal Ellipsis singleton is a bare header
        # (py_substrate.define_global_header("py_ellipsis_storage", ...)).
        "PY_TYPE_ELLIPSIS",
        # So is NotImplemented ("py_notimplemented_storage"), tagged since 1bf8df737.
        "PY_TYPE_NOTIMPLEMENTED",
        "PY_TYPE_BOOL",
        "PY_TYPE_INT",
        "PY_TYPE_FLOAT",
        "PY_TYPE_STR",
        "PY_TYPE_COMPLEX",
        "PY_TYPE_BYTES",
        "PY_TYPE_BYTEARRAY",
        "PY_TYPE_THREAD_LOCK",
        "PY_TYPE_THREAD_RLOCK",
        "PY_TYPE_THREAD_EVENT",
        "PY_TYPE_THREAD_CONDITION",
        "PY_TYPE_THREAD_SEMAPHORE",
        "PY_TYPE_CPY_HANDLE",
    }
    slot_bearing = {
        # Descriptors may have zero slots; the tag always uses precise geometry.
        "PY_TYPE_DESCRIBED_LAYOUT",
        "PY_TYPE_LIST",
        "PY_TYPE_DICT",
        "PY_TYPE_TUPLE",
        "PY_TYPE_SET",
        "PY_TYPE_FUNC",
        "PY_TYPE_CLASS",
        "PY_TYPE_INSTANCE",
        "PY_TYPE_EXC",
        "PY_TYPE_ITER",
        "PY_TYPE_GEN",
        "PY_TYPE_MEMORYVIEW",
        # The object that lent a C extension its buffer.
        "PY_TYPE_MANAGED_BUFFER",
        "PY_TYPE_COROUTINE",
        "PY_TYPE_WEAKREF",
        # The file below it and its dictionary.
        "PY_TYPE_FILE",
        "PY_TYPE_THREAD",
        "PY_TYPE_TASK",
        "PY_TYPE_CONTINUATION",
        "PY_TYPE_VIRTUAL_THREAD",
        "PY_TYPE_PROPERTY",
        "PY_TYPE_CLASSMETHOD",
        "PY_TYPE_STATICMETHOD",
        "PY_TYPE_VALUEBOX",
        # PyVThreadChannelEndpointObject carries `PyObject *core`, so the tag is
        # slot-bearing, and the runtime does visit it (freestanding_gc_object_
        # slots.py dispatches on object.type.vthread_channel; py_obj.c lists the
        # tag in its slot-visiting switch).  The classification table simply had
        # not been extended when the tag was added -- this test is the guard
        # against a tag whose slots nobody traces, so a missing entry here is
        # exactly what it should report.
        "PY_TYPE_VTHREAD_CHANNEL",
    }
    # These names mark the reserved user-tag range and the start of the
    # C-extension registry's dynamic tags; descriptors, concrete user-class
    # tags and C-extension objects are classified separately above / by the
    # instance walker / by the extension's tp_traverse bridge.
    dynamic_boundaries = {
        "PY_TYPE_USER",
        "PY_TYPE_USER_CLASS_START",
        "PY_TYPE_CEXT_TAG_BASE",
    }
    assert current_tags == pointerless | slot_bearing | dynamic_boundaries

    for descriptor_tag in (
        "PY_TYPE_PROPERTY",
        "PY_TYPE_CLASSMETHOD",
        "PY_TYPE_STATICMETHOD",
    ):
        assert descriptor_tag in type_enum
    assert "PY_TYPE_USER_CLASS_START" in type_enum


def test_file_disposal_closes_before_storage_release():
    owner = RUNTIME_DIR / "py/py_obj_dealloc.py"
    assert "py_dealloc_file(o)" in _body(owner,"_dealloc_dispatch")
    body = _body(owner,"py_dealloc_file")
    # The finalizer closes the stream, before the deallocator gives up the layer
    # below. After a collection it has run and closes nothing here.
    assert body.index("py_file_finalize(o)") < body.index("ptr_add(o, 56)") < body.index("pcc_gc_free_object_memory(o)")
    assert "_file_close(" in _body(RUNTIME_DIR / "py/py_file.py", "py_file_finalize")


def test_exact_incremental_and_introspection_consume_the_same_slot_layout():
    assert "pcc_gc_visit_object_slots(" in _body(RUNTIME_DIR/"py/py_obj_gc.py","_append_referents_to")
    assert "_readonly_edges(" in _body(STRICT_BACKEND0_SLOTS,"pcc_gc_cycle_visit_subtract")
    dispatch = _body(STRICT_BACKEND0_SLOTS,"_readonly_edges")
    assert "pcc_gc_visit_object_slots(" in dispatch
    assert "pcc_gc_visit_object_readonly_edges(" in dispatch
    assert "pcc_gc_visit_object_slots(" in _body(STRICT_SWEEP_SLOTS,"pcc_gc_cycle_clear_referents")
    inc = _body(RUNTIME_DIR/"py/freestanding_gc_cycle_incremental.py","_scan")
    # Objects without resumable slots are those of C extensions.
    assert "pcc_gc_visit_object_slots_slice(" in inc and "pcc_capi_visit_cext_object_edges(" in inc


def test_pcc_python_cycle_collector_reuses_slot_helpers_source():
    py_source = STRICT_BACKEND0_COLLECTOR.read_text(encoding="utf-8")
    strict_source = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")
    backend0_slots = STRICT_BACKEND0_SLOTS.read_text(encoding="utf-8")
    sweep_slots = STRICT_SWEEP_SLOTS.read_text(encoding="utf-8")

    assert "__pcc_freestanding__ = True" in backend0_slots
    assert "pcc_gc_visit_object_slots = extern(" in backend0_slots
    for action in (
        "pcc_gc_cycle_visit_subtract",
        "pcc_gc_cycle_mark_reachable",
        "pcc_gc_cycle_clear_referents",
    ):
        assert f"{action} = extern(" in py_source
        assert f'"{action}"' in py_source
    recompute_body = py_source.split(
        "def _recompute_reachability() -> None:", 1
    )[1].split("\ndef ", 1)[0]
    assert "pcc_gc_cycle_visit_subtract(" in recompute_body
    assert "pcc_gc_cycle_mark_reachable(" in recompute_body
    collect_body = py_source.split(
        '@c_abi_export("py_gc_collect")', 1
    )[1]
    assert "pcc_gc_cycle_clear_referents(obj)" in collect_body

    subtract_body = backend0_slots.split(
        "def pcc_gc_cycle_subtract_slot(", 1
    )[1].split("\ndef ", 1)[0]
    mark_body = backend0_slots.split(
        "def pcc_gc_cycle_mark_slot(", 1
    )[1].split("\ndef ", 1)[0]
    clear_body = sweep_slots.split(
        "def pcc_gc_cycle_clear_slot(", 1
    )[1].split("\ndef ", 1)[0]
    assert "role == 3" in subtract_body
    assert "pcc_gc_load_ptr(" in subtract_body
    assert "role == 3" in mark_body
    assert "_mark_value(pcc_gc_load_ptr(null(), slot), context)" in mark_body
    assert "pcc_gc_cycle_mark_reachable(" in _body(STRICT_BACKEND0_SLOTS,"_mark_value")
    assert "role != 1" in clear_body
    assert "py_decref(child)" in clear_body

    continuation_body = strict_source.split(
        "def _visit_continuation_slots(o, visitor, context)", 1
    )[1].split("\ndef ", 1)[0]
    assert "if ptr_is_null(slots) == 0:" in continuation_body
    assert "_visit_slot(slots, index * 8, 1, visitor, context)" in continuation_body

    clear_metadata_body = sweep_slots.split(
        "def pcc_gc_clear_container_metadata(",
        1,
    )[1].split("\n@c_abi_export", 1)[0]
    set_clear_body = clear_metadata_body.split("if tag == PY_TYPE_SET:", 1)[1]
    assert "store_ptr(entries, index * 16 + 8, null())" in set_clear_body
    assert "store_i64(entries, index * 16, 0)" in set_clear_body


def test_pcc_python_function_slot_walkers_match_current_layout_source():
    """Backend #0 and the tracing backends must see every owned function slot,
    and not the static descriptor of the definition at 40."""
    expected_offsets = (24, 32, 64, 80, 88)
    source = STRICT_OBJECT_SLOTS.read_text(encoding="utf-8")
    body = source.split(
        "def _visit_fixed_owner_slots(o, visitor, context)", 1
    )[1].split('if tag == abi_constant("object.type.iter"):', 1)[0]
    func_case = body.split('if tag == abi_constant("object.type.func"):', 1)[1]
    for offset in expected_offsets:
        assert f"_visit_slot(o, {offset}, 1, visitor, context)" in func_case
    assert "_visit_slot(o, 40, 1, visitor, context)" not in func_case.split("return 1", 1)[0]


def test_pcc_python_runtime_roots_reuse_root_slot_helpers_source():
    py_source = STRICT_BACKEND0_COLLECTOR.read_text(encoding="utf-8")

    for helper_name in (
        "_mapped_root_count",
        "_mark_root_slot",
        "_mark_root_slots",
        "_visit_mapped_root_slots",
        "_visit_scheduler_root_slots",
    ):
        assert f"def {helper_name}(" in py_source

    count_body = py_source.split(
        "def _mapped_root_count(frame_map)",
        1,
    )[1].split("\n@c_abi_export", 1)[0]
    assert "if root_count < 0:" in count_body
    assert "root_count = 0 - root_count" in count_body
    assert "if root_count > 100000:" in count_body

    root_slot_body = py_source.split(
        "def _mark_root_slot(",
        1,
    )[1].split("\n@c_abi_export", 1)[0]
    assert "pcc_gc_load_ptr(" in root_slot_body
    assert "ptr_add(slot_base, slot_offset)" in root_slot_body
    assert "pcc_gc_cycle_mark_reachable(child)" in root_slot_body

    mapped_body = py_source.split(
        "def _visit_mapped_root_slots(frame_map, root_slots)",
        1,
    )[1].split("\n@c_abi_export", 1)[0]
    assert "_mapped_root_count(frame_map)" in mapped_body
    assert "_mark_root_slots(root_slots, root_count)" in mapped_body

    root_slots_body = py_source.split(
        "def _mark_root_slots(",
        1,
    )[1].split("\n@c_abi_export", 1)[0]
    assert "_mark_root_slot(root_slots, i * 8)" in root_slots_body

    scheduler_body = py_source.split(
        "def _visit_scheduler_root_slots()",
        1,
    )[
        1
    ].split("\n@c_abi_export", 1)[0]
    assert 'global_load_ptr("pcc_gc_scheduler_root_head")' in scheduler_body
    assert "_mark_root_slot(slot, 0)" in scheduler_body
    assert "node = load_ptr(node, 8)" in scheduler_body

    runtime_body = py_source.split("def _mark_runtime_roots() -> None:", 1)[1]
    runtime_body = runtime_body.split("\n@c_abi_export", 1)[0]
    assert "_visit_scheduler_root_slots(" in runtime_body
    assert "_visit_mapped_root_slots(frame_map, slots)" in runtime_body
    assert "_visit_scheduler_root_slots()" in runtime_body
    assert "_mark_reachable(load_ptr(slot, 0))" not in runtime_body


def test_capi_py_visit_routes_native_module_state_slots_through_load_barrier_source():
    python_h = (REPO_ROOT / "utils" / "fake_libc_include" / "Python.h").read_text(
        encoding="utf-8"
    )
    # The visit + module-state-roots helpers are owned by pcc-Python runtime
    # modules now (py_capi_visit_runtime.py / py_capi_module_state_runtime.py);
    # the C shim only carries guarded externs.
    visit_source = (RUNTIME_DIR / "py" / "py_capi_visit_runtime.py").read_text(
        encoding="utf-8"
    )
    module_state_source = (
        RUNTIME_DIR / "py" / "py_capi_module_state_runtime.py"
    ).read_text(encoding="utf-8")

    assert "int pcc_capi_visit_slot(" in python_h
    assert "PyObject **slot" in python_h
    assert "pcc_capi_visit_slot((PyObject **)&(op), visit, arg)" in python_h
    assert "visit((PyObject *)(op), arg)" not in python_h

    assert 'def pcc_capi_visit_slot(slot, visit, arg) -> int:' in visit_source
    assert "pcc_gc_load_ptr(null(), slot)" in visit_source
    assert "call_i64_ptr2(visit, obj, arg)" in visit_source

    assert (
        "def pcc_capi_visit_extension_module_state_roots(visit, ctx) -> None:"
        in module_state_source
    )
    assert "pcc_capi_visit_module_state_ref" in module_state_source
    assert "call_i64_ptr3(" in module_state_source


def test_builtin_exception_cache_accessors_agree_on_owning_table_and_bounds():
    path = RUNTIME_DIR / "py/py_substrate.py"
    for entry in ("py_subs_exc_cache_get","py_subs_exc_cache_set","py_subs_exc_cache_slot"):
        body = _body(path,entry)
        assert "tag < 0 or tag >= 65" in body
        assert "global_addr(\"py_exc_classes\")" in body and "tag * 8" in body


def test_builtin_exception_cache_is_visible_as_a_runtime_root(tmp_path, pcc_runtime_archive):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "builtin_exception_cache_root_probe.c"
    exe = tmp_path / "builtin_exception_cache_root_probe.out"
    src.write_text(
        textwrap.dedent(r"""
            #include "py_internal.h"


            int main(void) {
                PyObject *expected = (PyObject *)py_exc_builtin_class(
                    PY_EXC_STOPITERATION
                );
                if (expected == NULL) return 10;
                /* The cached class lives in the table slot the collector
                 * walks, and mode 0 (visit, no action) walks the whole
                 * PY_EXC_N_BUILTIN table plus the builtin type roots. */
                PyObject **slot = (PyObject **)py_subs_exc_cache_slot(
                    PY_EXC_STOPITERATION
                );
                if (slot == NULL || *slot != expected) return 11;
                (void)pcc_gc_collect(0);
                PyObject *cached = (PyObject *)py_exc_builtin_class(
                    PY_EXC_STOPITERATION
                );
                if (cached != expected) return 13;
                if (!pcc_gc_pointer_is_managed(cached)) return 14;
                if (py_header(cached)->type_tag != PY_TYPE_CLASS) return 15;
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_scheduler_root_walk_visits_every_registered_root(tmp_path, pcc_runtime_archive):
    work_runtime = RUNTIME_DIR
    src = tmp_path / "scheduler_root_walk_probe.c"
    exe = tmp_path / "scheduler_root_walk_probe.out"
    src.write_text(
        textwrap.dedent(r"""
            #include "py_internal.h"

            int64_t pcc_gc_cycle_visit_scheduler_root_slots(void);

            /* More roots than any fixed-size snapshot a walker might use. */
            static PyObject *roots[80];
            static void *handles[80];

            int main(void) {
                int64_t base = pcc_gc_scheduler_root_count();
                if (pcc_gc_cycle_visit_scheduler_root_slots() != base) return 3;
                for (int i = 0; i < 80; i++) {
                    roots[i] = py_list_new(0);
                    if (roots[i] == 0) return 10;
                    handles[i] = pcc_gc_scheduler_root_register_handle(
                        &roots[i]
                    );
                    if (handles[i] == 0) return 11;
                }
                if (pcc_gc_scheduler_root_count() != base + 80) return 12;
                if (pcc_gc_cycle_visit_scheduler_root_slots() != base + 80) {
                    return 13;
                }
                /* Fixed exit codes: 200 + i would wrap to 0 at i == 56. */
                for (int i = 0; i < 80; i++) {
                    if (pcc_gc_slot_is_runtime_root(&roots[i]) != 1) {
                        return 16;
                    }
                }
                (void)pcc_gc_collect(0);
                for (int i = 0; i < 80; i++) {
                    if (!pcc_gc_pointer_is_managed(roots[i])) return 17;
                    pcc_gc_scheduler_root_unregister_handle(handles[i]);
                    py_decref(roots[i]);
                }
                if (pcc_gc_scheduler_root_count() != base) return 14;
                if (pcc_gc_cycle_visit_scheduler_root_slots() != base) return 15;
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    build = link_c_harness_bounded(src, exe, runtime_archive=pcc_runtime_archive,
                                   extra_include_dirs=(RUNTIME_DIR / "src",))
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
