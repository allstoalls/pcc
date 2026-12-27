"""Dict/set commit contracts under the graph lock.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
import pytest

from _gc_substrate_common import *  # noqa: F401,F403


def test_dict_set_commits_key_value_index_and_size_under_graph_lock():
    """Proposal No.23: dict fresh insert and value replacement publish their
    structural state inside one graph-locked transaction and release the
    displaced value only after the lock is dropped."""

    # Replacement keeps the original stored key: the key slot is never written.

    py_source = (RUNTIME_DIR / "py" / "py_dict.py").read_text(encoding="utf-8")
    py_insert = py_source.split("def _dict_insert_rooted_slot(", 1)[1].split(
        "def _dict_replace_value_rooted_slot(", 1
    )[0]
    key_plan = py_insert.index("pcc_gc_store_ptr_plan_init(key_plan")
    value_plan = py_insert.index("pcc_gc_store_ptr_plan_init(value_plan")
    lock = py_insert.index("pcc_py_gc_minor_graph_lock()", value_plan)
    key_commit = py_insert.index("pcc_gc_store_ptr_plan_commit_locked(", lock)
    value_commit = py_insert.index(
        "pcc_gc_store_ptr_plan_commit_locked(", key_commit + 1
    )
    index_publish = py_insert.index("store_i64(indices, slot * 8, ei)", value_commit)
    size = py_insert.index("PYDICTOBJECT_ITEM_COUNT_OFFSET, size + 1)", index_publish)
    unlock = py_insert.index("pcc_py_gc_minor_graph_unlock()", size)
    finish = py_insert.index("pcc_gc_store_ptr_plan_finish", unlock)
    assert (
        key_plan < value_plan < lock < key_commit < value_commit
        < index_publish < size < unlock < finish
    )
    assert "py_decref" not in py_insert[lock:unlock]

    py_replace = py_source.split(
        "def _dict_replace_value_rooted_slot(", 1
    )[1].split("def _dict_del_rooted_slot(", 1)[0]
    plan = py_replace.index("pcc_gc_store_ptr_plan_init")
    lock = py_replace.index("pcc_py_gc_minor_graph_lock()", plan)
    commit = py_replace.index("pcc_gc_store_ptr_plan_commit_locked(", lock)
    unlock = py_replace.index("pcc_py_gc_minor_graph_unlock()", commit)
    finish = py_replace.index("pcc_gc_store_ptr_plan_finish", unlock)
    assert plan < lock < commit < unlock < finish
    # Replacement keeps the original stored key: the key slot is never written.
    assert "DICTENTRY_KEY_OFFSET" not in py_replace.split(
        "pcc_py_gc_minor_graph_lock()", 1
    )[1]
    assert "store_ptr(entries, entry_off + DICTENTRY_KEY_OFFSET" not in py_replace
    assert "py_decref" not in py_replace[lock:unlock]


def test_dict_del_commits_tombstone_and_size_before_releasing_key_and_value():
    """Proposal No.24: dict delete publishes key->NULL, value->NULL, the index
    tombstone and the decremented size inside one graph-locked transaction, and
    releases the detached key and value only after the lock is dropped."""
    # A release inside the locked transaction would let a finalizer see a freed
    # key behind a still-live index — the exact defect this slice removes.

    # The legacy raw probe is gone from both mirrors, not merely bypassed.

    py_source = (RUNTIME_DIR / "py" / "py_dict.py").read_text(encoding="utf-8")
    py_del = py_source.split("def _dict_del_rooted_slot(", 1)[1].split(
        "def _dict_retain_locked(", 1
    )[0]
    key_plan = py_del.index("pcc_gc_store_ptr_plan_init(key_plan")
    value_plan = py_del.index("pcc_gc_store_ptr_plan_init(value_plan")
    lock = py_del.index("pcc_py_gc_minor_graph_lock()", value_plan)
    key_commit = py_del.index("pcc_gc_store_ptr_plan_commit_locked(", lock)
    value_commit = py_del.index(
        "pcc_gc_store_ptr_plan_commit_locked(", key_commit + 1
    )
    tombstone = py_del.index("store_i64(indices, slot * 8, -2)", value_commit)
    size = py_del.index("PYDICTOBJECT_ITEM_COUNT_OFFSET, size - 1)", tombstone)
    unlock = py_del.index("pcc_py_gc_minor_graph_unlock()", size)
    finish = py_del.index("pcc_gc_store_ptr_plan_finish", unlock)
    assert (
        key_plan < value_plan < lock < key_commit < value_commit
        < tombstone < size < unlock < finish
    )
    assert "py_decref" not in py_del

    py_public_del = py_source.split('def _dict_del_key(d, key, missing: int) -> int:', 1)[1].split(
        "\n\n\n", 1
    )[0]
    # A str or tagged-int key is removed in one transaction, which hands the
    # entry's two references over to be released after it.
    removed = py_public_del.index("_dict_take_gc0_locked(d, key, kind, taken)")
    assert py_public_del.count("py_decref(") == 2 and removed < py_public_del.index("py_decref(")
    assert "_dict_rooted_op(d, key, null(), _DICT_OP_DELETE + missing, status)" in py_public_del
    py_take = py_source.split("def _dict_take_gc0_locked(", 1)[1].split("\n\n\n", 1)[0]
    assert "_dict_take_entry_locked(" in py_take and "py_decref" not in py_take
    assert "_lookup(" not in py_source


@pytest.mark.parametrize("kind", ["pcc_python"])
def test_dict_raising_equality_leaves_the_dict_unmodified(
    tmp_path: Path,
    kind: str,
) -> None:
    """A raising ``__eq__`` during a dict probe must abort the operation.

    ``py_obj_eq`` returns 0 and sets the thread-local exception when the user
    comparison raises.  Without a post-call ``py_err_occurred()`` check the
    probe reads that 0 as "not equal", keeps probing, and in set mode inserts a
    new entry -- so ``d[k] = v`` raises *and* mutates the dict, which Python
    does not allow.
    """
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="dict_raising_equality_abort",
        source_text=r'''
            #include "Python.h"
            #include <stdint.h>
            #include <stdio.h>

            typedef struct ProbeKeyObject {
                PyObject_HEAD
            } ProbeKeyObject;

            extern void *py_tls_exc_get(void);
            extern PyObject *py_dict_pop(PyObject *d, PyObject *key);

            static int64_t eq_calls;

            /* Same hash for every probe key, so the two keys collide and the
             * stored key's comparison is reached. */
            static Py_hash_t probe_hash(PyObject *self) {
                (void)self;
                return 7;
            }

            static PyObject *probe_eq(PyObject *self, PyObject *other, int op) {
                (void)self;
                (void)other;
                if (op != Py_EQ) {
                    Py_INCREF(Py_NotImplemented);
                    return Py_NotImplemented;
                }
                eq_calls++;
                PyErr_SetString(PyExc_ValueError, "comparison exploded");
                return NULL;
            }

            static PyTypeObject ProbeKeyType = {
                PyVarObject_HEAD_INIT(NULL, 0)
                .tp_name = "pcc_probe.RaisingEqKey",
                .tp_basicsize = sizeof(ProbeKeyObject),
                .tp_flags = Py_TPFLAGS_DEFAULT,
                .tp_hash = probe_hash,
                .tp_richcompare = probe_eq,
            };

            static PyObject *new_key(void) {
                return (PyObject *)PyObject_New(ProbeKeyObject, &ProbeKeyType);
            }

            int main(void) {
                if (PyType_Ready(&ProbeKeyType) != 0) return 2;
                int64_t roots_before = pcc_gc_scheduler_root_count();

                PyObject *d = py_dict_new();
                PyObject *stored = new_key();
                PyObject *query = new_key();
                PyObject *v1 = py_int_from_i64(11);
                PyObject *v2 = py_int_from_i64(22);
                if (d == NULL || stored == NULL || query == NULL
                    || v1 == NULL || v2 == NULL) return 3;

                py_dict_set(d, stored, v1);
                if (py_dict_len(d) != 1) return 4;
                if (py_err_occurred()) return 5;

                /* The colliding insert must reach the stored key's __eq__. */
                eq_calls = 0;
                py_clear_exception();
                py_dict_set(d, query, v2);

                if (eq_calls < 1) {
                    printf("equality never ran: eq_calls=%lld\n",
                           (long long)eq_calls);
                    return 6;
                }
                if (!py_err_occurred()) {
                    printf("exception did not propagate\n");
                    return 7;
                }
                if (py_dict_len(d) != 1) {
                    printf("dict mutated by a failed set: len=%lld\n",
                           (long long)py_dict_len(d));
                    return 8;
                }
                py_clear_exception();

                /* The original mapping must be intact and reachable. */
                PyObject *got = py_dict_get(d, stored);
                py_clear_exception();
                if (got == NULL || py_int_to_i64(got, NULL) != 11) {
                    printf("original entry damaged\n");
                    return 9;
                }
                py_decref(got);
                py_clear_exception();

                if (pcc_gc_scheduler_root_count() != roots_before) {
                    printf("scheduler roots leaked: %lld -> %lld\n",
                           (long long)roots_before,
                           (long long)pcc_gc_scheduler_root_count());
                    return 10;
                }
                return 0;
            }
        ''',
        extra_include_dirs=(REPO_ROOT / "utils" / "fake_libc_include",),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert run.returncode == 0, (
        f"{kind} dict raising equality returned {run.returncode}: "
        + run.stdout + run.stderr
    )


@pytest.mark.parametrize("gc_kind", [
    "PCC_GC_KIND_REFCOUNT_CYCLE",
])
@pytest.mark.parametrize("kind", ["pcc_python"])
def test_user_instance_raising_eq_aborts_set_list_and_tuple_operations(
    tmp_path: Path,
    kind: str,
    gc_kind: str,
) -> None:
    """Every py_obj_eq consumer must preserve a user equality exception."""
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="raising_instance_eq_consumers_" + gc_kind.lower(),
        source_text=r'''
            #include "py_internal.h"

            static struct PyClassObject *key_class;
            static int64_t eq_calls;

            extern struct PyClassObject *py_class_new(
                const char *, struct PyClassObject **, int32_t,
                const char **, int32_t
            );
            extern void py_class_add_method(
                struct PyClassObject *, const char *, PyObject *
            );
            extern PyObject *py_instance_new(struct PyClassObject *);

            static PyObject *probe_hash(PyObject *self) {
                (void)self;
                return py_int_from_i64(7);
            }

            static PyObject *probe_eq(PyObject *self, PyObject *other) {
                (void)self; (void)other;
                eq_calls++;
                py_raise_owned(py_exc_new(PY_EXC_RUNTIMEERROR, "eq boom"));
                py_incref(py_False);
                return py_False;
            }

            static PyObject *probe_callable(
                PyObject *captures, PyObject *args
            ) {
                (void)args;
                return py_tuple_get(captures, 0);
            }

            extern int PyObject_RichCompareBool(
                PyObject *, PyObject *, int
            );

            static int is_runtime_error(void) {
                PyObject *exc = py_current_exception();
                struct PyClassObject *cls =
                    py_exc_builtin_class(PY_EXC_RUNTIMEERROR);
                return exc != NULL &&
                    py_exc_matches(exc, (PyObject *)cls);
            }

            int main(void) {
                key_class = py_class_new("RaisingEqKey", NULL, 0, NULL, 0);
                if (key_class == NULL) return 3;
                pcc_gc_pin((PyObject *)key_class);
                py_class_add_method(
                    key_class, "__hash__", (PyObject *)(uintptr_t)probe_hash
                );
                py_class_add_method(
                    key_class, "__eq__", (PyObject *)(uintptr_t)probe_eq
                );
                PyObject *stored = py_instance_new(key_class);
                PyObject *query = py_instance_new(key_class);
                if (stored == NULL || query == NULL) return 4;

                PyObject *set = py_set_new();
                py_set_add(set, stored);
                py_set_add(set, query);
                if (!is_runtime_error() || py_set_len(set) != 1) return 10;
                py_clear_exception();

                PyObject *list = py_list_new(0);
                py_list_append(list, stored);
                if (py_list_contains(list, query) != 0 || !is_runtime_error()) {
                    return 11;
                }
                py_clear_exception();
                py_list_remove(list, query);
                if (!is_runtime_error() || py_list_len(list) != 1) return 12;
                py_clear_exception();

                PyObject *tuple = py_tuple_new(1);
                py_tuple_set_item(tuple, 0, stored);
                if (py_tuple_index(tuple, query) != -1 || !is_runtime_error()) {
                    return 13;
                }
                py_clear_exception();

                if (
                    PyObject_RichCompareBool(stored, query, 2) != -1
                    || !is_runtime_error()
                ) return 14;
                py_clear_exception();

                PyObject *captures = py_tuple_new(1);
                py_tuple_set_item(captures, 0, query);
                PyObject *callable = py_func_new(
                    (void *)(uintptr_t)probe_callable, captures
                );
                PyObject *iterator = py_iter_callable_new(callable, stored);
                if (callable == NULL || iterator == NULL) return 15;
                PyObject *next = py_obj_next(iterator);
                if (next != NULL || !is_runtime_error()) return 16;
                py_clear_exception();

                int64_t before_callback_eq = eq_calls;
                py_gc_callbacks_append(stored);
                py_gc_callbacks_remove(query);
                if (eq_calls == before_callback_eq) return 170;
                if (!is_runtime_error()) return 171;
                py_clear_exception();
                PyObject *callbacks = py_gc_callbacks_list();
                if (callbacks == NULL) return 172;
                if (py_list_len(callbacks) != 1) return 173;
                py_gc_callbacks_remove(stored);
                if (py_list_len(callbacks) != 0) return 18;
                if (eq_calls < 7) return 19;

                py_decref(callbacks);
                py_decref(iterator);
                py_decref(callable);
                py_decref(captures);
                py_decref(stored);
                py_decref(query);
                py_decref(set);
                py_decref(list);
                py_decref(tuple);
                pcc_gc_unpin((PyObject *)key_class);
                py_decref((PyObject *)key_class);
                return 0;
            }
        '''.replace("__GC_KIND__", gc_kind),
        extra_sources=(
            ()
        ),
        extra_compile_args=(
            ()
        ),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, (
        f"{kind} {gc_kind} raising instance equality returned "
        f"{run.returncode}: " + run.stdout + run.stderr
    )
