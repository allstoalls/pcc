"""Collect-during-container-op liveness family and dict update snapshots.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
import pytest

from _gc_substrate_common import *  # noqa: F401,F403


@pytest.mark.parametrize("phase", ["contains", "remove"])
@pytest.mark.parametrize("gc_kind", ("PCC_GC_KIND_REFCOUNT_CYCLE",))
@pytest.mark.parametrize("kind", ["pcc_python"])
def test_collect_during_list_op_keeps_list_and_collector_live(
    tmp_path: Path,
    kind: str,
    gc_kind: str,
    phase: str,
) -> None:
    """The list and tuple half of the collect-during-mutation class.

    Equality runs while scanning for contains or remove. Removing the match
    can release the last list-owned reference; the equality callback forces
    a collection and the following collection and finalizer observe liveness.

    Tuples are deliberately absent: immutable, so the mutation-commit class
    does not apply, and ``tuple.index`` is the same scan shape as
    ``list.contains``.  (``py_tuple_index`` also does not link against the
    reduced runtime archive these probes use.)
    """
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="collect_during_list_" + phase + "_" + gc_kind.lower(),
        source_text=r"""
            #include "Python.h"
            #include <stdint.h>
            #include <stdio.h>

            typedef struct ProbeElemObject {
                PyObject_HEAD
            } ProbeElemObject;

            static PyObject *list_root;
            static PyObject *victim_root;
            static PyObject *keeper_root;
            static PyObject *other_root;
            static PyObject *target_root;
            static struct PyClassObject *victim_class;
            static struct PyClassObject *control_class;
            static int64_t armed;
            static int64_t remove_collects;
            static int64_t contains_collects;
            static int64_t victim_finalized;
            static int64_t control_finalized;
            /* Single-variable switch: count the callback but skip its
             * collect, to separate 'the in-op collect wedged the
             * collector' from 'this probe never had anything to collect'. */
            static int64_t collect_in_remove = __ARM_REMOVE__;
            static int64_t collect_in_contains = __ARM_CONTAINS__;

            extern struct PyClassObject *py_class_new(
                const char *, struct PyClassObject **, int32_t,
                const char **, int32_t
            );
            extern void py_class_add_method(
                struct PyClassObject *, const char *, PyObject *
            );
            extern PyObject *py_instance_new(struct PyClassObject *);

            /* Equality on the probe's own target object.  Collects once per
             * armed phase, then answers by identity against the object the
             * phase is looking for. */
            static PyObject *probe_eq(PyObject *self, PyObject *other, int op) {
                (void)self;
                if (op != Py_EQ) {
                    Py_INCREF(Py_NotImplemented);
                    return Py_NotImplemented;
                }
                PyObject *want = NULL;
                if (armed == 1) {
                    if (remove_collects == 0) {
                        if (collect_in_remove)
                            (void)pcc_gc_collect(0);
                        remove_collects++;
                    }
                    want = pcc_gc_load_ptr(NULL, &victim_root);
                } else if (armed == 2) {
                    if (contains_collects == 0) {
                        if (collect_in_contains)
                            (void)pcc_gc_collect(0);
                        contains_collects++;
                    }
                    want = pcc_gc_load_ptr(NULL, &keeper_root);
                }
                if (want != NULL && other == want) {
                    Py_INCREF(Py_True);
                    return Py_True;
                }
                Py_INCREF(Py_False);
                return Py_False;
            }

            static PyObject *probe_victim_del(PyObject *self) {
                (void)self;
                victim_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            static PyObject *probe_control_del(PyObject *self) {
                (void)self;
                control_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            static PyTypeObject ProbeElemType = {
                PyVarObject_HEAD_INIT(NULL, 0)
                .tp_name = "pcc_probe.ListProbeElem",
                .tp_basicsize = sizeof(ProbeElemObject),
                .tp_flags = Py_TPFLAGS_DEFAULT,
                .tp_richcompare = probe_eq,
            };

            int main(void) {

                if (PyType_Ready(&ProbeElemType) != 0) return 3;

                victim_class = py_class_new("ListVictim", NULL, 0, NULL, 0);
                control_class = py_class_new("ListControl", NULL, 0, NULL, 0);
                if (victim_class == NULL || control_class == NULL) return 4;
                pcc_gc_pin((PyObject *)victim_class);
                pcc_gc_pin((PyObject *)control_class);
                py_class_add_method(
                    victim_class, "__del__",
                    (PyObject *)(uintptr_t)probe_victim_del
                );
                py_class_add_method(
                    control_class, "__del__",
                    (PyObject *)(uintptr_t)probe_control_del
                );

                PyObject *cyc_a = py_dict_new();
                PyObject *cyc_b = py_dict_new();
                PyObject *control = py_instance_new(control_class);
                PyObject *link = py_str_new("link", 4);
                PyObject *held = py_str_new("held", 4);
                if (cyc_a == NULL || cyc_b == NULL || control == NULL
                    || link == NULL || held == NULL) return 5;
                py_dict_set(cyc_a, link, cyc_b);
                py_dict_set(cyc_b, link, cyc_a);
                py_dict_set(cyc_a, held, control);
                py_decref(control);
                py_decref(cyc_a);
                py_decref(cyc_b);
                py_decref(link);
                py_decref(held);

                list_root = py_list_new(0);
                if (list_root == NULL) return 6;
                keeper_root = py_str_new("keeper", 6);
                other_root = py_str_new("other", 5);
                victim_root = py_instance_new(victim_class);
                if (keeper_root == NULL || other_root == NULL
                    || victim_root == NULL) return 7;
                py_list_append(list_root, keeper_root);
                py_list_append(list_root, victim_root);
                py_list_append(list_root, other_root);
                py_decref(victim_root);  /* the list holds it */

                void *l_h = pcc_gc_scheduler_root_register_handle(&list_root);
                void *v_h = pcc_gc_scheduler_root_register_handle(&victim_root);
                void *k_h = pcc_gc_scheduler_root_register_handle(&keeper_root);
                void *o_h = pcc_gc_scheduler_root_register_handle(&other_root);
                if (l_h == NULL || v_h == NULL || k_h == NULL
                    || o_h == NULL) return 8;

                /* The collect driven from the callback performs a real
                 * mark+sweep, so an object reachable only from a C local is
                 * garbage to it.  Every other pointer this probe needs across
                 * the callback is a registered root; this one was an omission,
                 * and it surfaced only once the drain stopped exiting early and
                 * the sweep actually ran. */
                target_root = (PyObject *)PyObject_New(
                    ProbeElemObject, &ProbeElemType
                );
                if (target_root == NULL) return 9;
                void *target_h = pcc_gc_scheduler_root_register_handle(
                    &target_root
                );
                if (target_h == NULL) return 25;

                /* ---- list.remove: equality collects mid-scan, then the list
                 *      commits the removal and releases the element ---- */
                armed = 1;
                py_list_remove(list_root, pcc_gc_load_ptr(NULL, &target_root));
                armed = 0;
                if (py_err_occurred() != NULL) {
                    printf("list.remove left an exception pending\n");
                    return 26;
                }
                list_root = pcc_gc_load_ptr(NULL, &list_root);
                keeper_root = pcc_gc_load_ptr(NULL, &keeper_root);
                other_root = pcc_gc_load_ptr(NULL, &other_root);

                if (remove_collects != 1) {
                    printf("list.remove did not run the probe equality: "
                           "collects=%lld -- the runtime compares from the "
                           "other side, so this phase proved nothing\n",
                           (long long)remove_collects);
                    return 10;
                }
                if (py_list_len(list_root) != 2) {
                    printf("list.remove left len=%lld (expected 2)\n",
                           (long long)py_list_len(list_root));
                    return 11;
                }
                PyObject *at0 = py_list_get(list_root, 0);
                PyObject *at1 = py_list_get(list_root, 1);
                if (py_err_occurred() != NULL) {
                    printf("py_list_get on a valid index raised\n");
                    return 27;
                }
                int order_ok = (at0 == keeper_root && at1 == other_root);
                if (at0 != NULL) py_decref(at0);   /* py_list_get: new ref */
                if (at1 != NULL) py_decref(at1);
                if (!order_ok) {
                    printf("list order damaged across the collect\n");
                    return 12;
                }

                /* The removed element is gone: py_list_remove released the
                 * list's only reference and its finalizer has run.  Its
                 * scheduler root now points at freed memory, so retire it
                 * before anything else scans the root set.  Leaving it
                 * registered made the contains phase and every later collect
                 * walk a dangling root. */
                pcc_gc_scheduler_root_unregister_handle(v_h);
                victim_root = NULL;

                /* ---- list.contains: equality collects, nothing mutates ---- */
                armed = 2;
                int64_t found = py_list_contains(list_root, pcc_gc_load_ptr(NULL, &target_root));
                armed = 0;
                if (py_err_occurred() != NULL) {
                    printf("list.contains left an exception pending\n");
                    return 28;
                }
                list_root = pcc_gc_load_ptr(NULL, &list_root);
                keeper_root = pcc_gc_load_ptr(NULL, &keeper_root);
                if (contains_collects != 1) {
                    printf("list.contains did not run the probe equality\n");
                    return 13;
                }
                if (found != 1) {
                    printf("list.contains answered %lld (expected 1)\n",
                           (long long)found);
                    return 14;
                }
                if (py_list_len(list_root) != 2) {
                    printf("list.contains changed the list\n");
                    return 15;
                }

                int64_t roots_before = pcc_gc_scheduler_root_count();

                /* Backends 1 and 2 request a cycle from the allocator, so a
                 * drain loop with no allocation in it can find nothing to do. */
                int64_t collected_total = 0;
                for (int i = 0; i < 8; i++) {
                    PyObject *churn = py_dict_new();
                    if (churn != NULL) py_decref(churn);
                    collected_total += pcc_gc_collect(0);
                }
                list_root = pcc_gc_load_ptr(NULL, &list_root);

                if (victim_finalized != 1) {
                    printf("removed element finalized %lld times "
                           "(expected exactly 1)\n",
                           (long long)victim_finalized);
                    return 21;
                }
                if (control_finalized == 0) {
                    printf("control cycle was never collected: the tracing "
                           "sweep did not run, so this probe is vacuous "
                           "(collect returned %lld total, remove=%lld "
                           "contains=%lld victim_final=%lld)\n",
                           (long long)collected_total,
                           (long long)remove_collects,
                           (long long)contains_collects,
                           (long long)victim_finalized);
                    return 22;
                }
                if (pcc_gc_scheduler_root_count() != roots_before) {
                    printf("roots leaked: %lld -> %lld\n",
                           (long long)roots_before,
                           (long long)pcc_gc_scheduler_root_count());
                    return 23;
                }

                pcc_gc_scheduler_root_unregister_handle(target_h);
                Py_DECREF(pcc_gc_load_ptr(NULL, &target_root));
                py_decref(pcc_gc_load_ptr(NULL, &keeper_root));
                py_decref(pcc_gc_load_ptr(NULL, &other_root));
                pcc_gc_scheduler_root_unregister_handle(k_h);
                pcc_gc_scheduler_root_unregister_handle(o_h);
                pcc_gc_scheduler_root_unregister_handle(l_h);
                py_decref(pcc_gc_load_ptr(NULL, &list_root));
                pcc_gc_unpin((PyObject *)victim_class);
                pcc_gc_unpin((PyObject *)control_class);
                py_decref((PyObject *)victim_class);
                py_decref((PyObject *)control_class);
                return 0;
            }
        """.replace("__GC_KIND__", gc_kind)
        .replace("__ARM_REMOVE__", "1" if phase == "remove" else "0")
        .replace("__ARM_CONTAINS__", "1" if phase == "contains" else "0"),
        extra_include_dirs=(REPO_ROOT / "utils" / "fake_libc_include",),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, (
        f"{kind} {gc_kind} collect-during-list-{phase} returned "
        f"{run.returncode}: " + run.stdout + run.stderr
    )


@pytest.mark.parametrize("gc_kind", ("PCC_GC_KIND_REFCOUNT_CYCLE",))
@pytest.mark.parametrize("kind", ["pcc_python"])
def test_collect_during_set_add_update_discard_keeps_set_consistent(
    tmp_path: Path,
    kind: str,
    gc_kind: str,
) -> None:
    """The set counterpart of the dict collect-during-mutation probes.

    ``py_set_add`` publishes table, size and fill; ``py_set_update`` walks a
    source across destination callbacks; discard commits a tombstone and
    releases the stored element.  Each is a window in which a callback-driven
    mark/sweep can act on a half-committed set, and none was covered outside
    the relocating backend.
    """
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="collect_during_set_ops_" + gc_kind.lower(),
        source_text=r"""
            #include "Python.h"
            #include <stdint.h>
            #include <stdio.h>

            static PyObject *set_root;
            static PyObject *src_root;
            static PyObject *e0_root;
            static PyObject *e1_root;
            static PyObject *e2_root;
            static struct PyClassObject *hash_class;
            static struct PyClassObject *control_class;
            static int64_t armed;
            static int64_t add_collects;
            static int64_t update_collects;
            static int64_t discard_collects;
            static int64_t control_finalized;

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
                if (armed == 1 && add_collects == 0) {
                    (void)pcc_gc_collect(0);
                    add_collects++;
                } else if (armed == 3 && discard_collects == 0) {
                    (void)pcc_gc_collect(0);
                    discard_collects++;
                }
                return py_int_from_i64(7);
            }

            /* An update takes the hashes that the source holds, as CPython
             * does: only the comparison of equal hashes calls back. */
            static PyObject *probe_eq(PyObject *self, PyObject *other) {
                if (armed == 2 && update_collects == 0) {
                    (void)pcc_gc_collect(0);
                    update_collects++;
                }
                return PyBool_FromLong(self == other);
            }

            /* One control per armed phase, checked immediately after that
             * phase.  A single control checked at the end only shows that SOME
             * later collect swept, which is not the claim being made. */
            /* The count-free collectors root by a conservative scan of the
             * stack: words a builder left in its dead frame would keep the
             * control cycle alive. Build out of line, then clear that
             * residue, as the GC4 production probes do (6bda7e91). */
            __attribute__((noinline)) static void probe_scrub_stack(void) {
                volatile unsigned char words[65536];
                for (int i = 0; i < (int)sizeof(words); i++) words[i] = 0;
            }

            __attribute__((noinline)) static int make_control(void) {
                PyObject *a = py_dict_new();
                PyObject *b = py_dict_new();
                PyObject *c = py_instance_new(control_class);
                PyObject *l = py_str_new("link", 4);
                PyObject *h = py_str_new("held", 4);
                if (a == NULL || b == NULL || c == NULL
                    || l == NULL || h == NULL) return 0;
                py_dict_set(a, l, b);
                py_dict_set(b, l, a);
                py_dict_set(a, h, c);
                py_decref(c);
                py_decref(a);
                py_decref(b);
                py_decref(l);
                py_decref(h);
                return 1;
            }

            static PyObject *probe_control_del(PyObject *self) {
                (void)self;
                control_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            int main(void) {

                hash_class = py_class_new("SetCollectingKey", NULL, 0, NULL, 0);
                control_class = py_class_new("SetControl", NULL, 0, NULL, 0);
                if (hash_class == NULL || control_class == NULL) return 3;
                pcc_gc_pin((PyObject *)hash_class);
                pcc_gc_pin((PyObject *)control_class);
                py_class_add_method(
                    hash_class, "__hash__", (PyObject *)(uintptr_t)probe_hash
                );
                py_class_add_method(
                    hash_class, "__eq__", (PyObject *)(uintptr_t)probe_eq
                );
                py_class_add_method(
                    control_class, "__del__",
                    (PyObject *)(uintptr_t)probe_control_del
                );

                PyObject *cyc_a = py_dict_new();
                PyObject *cyc_b = py_dict_new();
                PyObject *control = py_instance_new(control_class);
                PyObject *link = py_str_new("link", 4);
                PyObject *held = py_str_new("held", 4);
                if (cyc_a == NULL || cyc_b == NULL || control == NULL
                    || link == NULL || held == NULL) return 4;
                py_dict_set(cyc_a, link, cyc_b);
                py_dict_set(cyc_b, link, cyc_a);
                py_dict_set(cyc_a, held, control);
                py_decref(control);
                py_decref(cyc_a);
                py_decref(cyc_b);
                py_decref(link);
                py_decref(held);

                set_root = py_set_new();
                src_root = py_set_new();
                if (set_root == NULL || src_root == NULL) return 5;
                e0_root = py_instance_new(hash_class);
                e1_root = py_instance_new(hash_class);
                e2_root = py_instance_new(hash_class);
                if (e0_root == NULL || e1_root == NULL
                    || e2_root == NULL) return 6;

                void *s_h = pcc_gc_scheduler_root_register_handle(&set_root);
                void *sr_h = pcc_gc_scheduler_root_register_handle(&src_root);
                void *e0_h = pcc_gc_scheduler_root_register_handle(&e0_root);
                void *e1_h = pcc_gc_scheduler_root_register_handle(&e1_root);
                void *e2_h = pcc_gc_scheduler_root_register_handle(&e2_root);
                if (s_h == NULL || sr_h == NULL || e0_h == NULL
                    || e1_h == NULL || e2_h == NULL) return 7;
                int64_t roots_before = pcc_gc_scheduler_root_count();

                /* ---- add ---- */
                armed = 1;
                if (!make_control()) return 90;
                probe_scrub_stack();
                int64_t ctrl_add = control_finalized;
                py_set_add(set_root, e0_root);
                armed = 0;
                if (control_finalized == ctrl_add) {
                    printf("the add callback's collect swept "
                           "nothing: that phase proves nothing\\n");
                    return 91;
                }
                set_root = pcc_gc_load_ptr(NULL, &set_root);
                e0_root = pcc_gc_load_ptr(NULL, &e0_root);
                if (py_err_occurred() != NULL) {
                    printf("set operation left an exception pending\n");
                    return 99;
                }
                if (add_collects != 1) {
                    printf("add callback did not collect: %lld\n",
                           (long long)add_collects);
                    return 8;
                }
                if (py_set_len(set_root) != 1
                    || py_set_contains(set_root, e0_root) != 1) {
                    printf("add lost the element: len=%lld\n",
                           (long long)py_set_len(set_root));
                    return 9;
                }

                /* ---- update ---- */
                py_set_add(src_root, e1_root);
                py_set_add(src_root, e2_root);
                src_root = pcc_gc_load_ptr(NULL, &src_root);
                e1_root = pcc_gc_load_ptr(NULL, &e1_root);
                e2_root = pcc_gc_load_ptr(NULL, &e2_root);
                if (py_err_occurred() != NULL) {
                    printf("set operation left an exception pending\n");
                    return 99;
                }
                armed = 2;
                if (!make_control()) return 92;
                probe_scrub_stack();
                int64_t ctrl_update = control_finalized;
                py_set_update(set_root, pcc_gc_load_ptr(NULL, &src_root));
                armed = 0;
                if (control_finalized == ctrl_update) {
                    printf("the update callback's collect swept "
                           "nothing: that phase proves nothing\\n");
                    return 93;
                }
                set_root = pcc_gc_load_ptr(NULL, &set_root);
                src_root = pcc_gc_load_ptr(NULL, &src_root);
                e1_root = pcc_gc_load_ptr(NULL, &e1_root);
                e2_root = pcc_gc_load_ptr(NULL, &e2_root);
                if (py_err_occurred() != NULL) {
                    printf("set operation left an exception pending\n");
                    return 99;
                }
                if (update_collects != 1) {
                    printf("update callback did not collect: %lld\n",
                           (long long)update_collects);
                    return 10;
                }
                if (py_set_len(set_root) != 3) {
                    printf("update lost elements: len=%lld (expected 3)\n",
                           (long long)py_set_len(set_root));
                    return 11;
                }
                if (py_set_contains(set_root, e1_root) != 1
                    || py_set_contains(set_root, e2_root) != 1
                    || py_set_contains(set_root, e0_root) != 1) {
                    printf("update dropped a member across the collect\n");
                    return 12;
                }

                /* ---- discard ---- */
                armed = 3;
                if (!make_control()) return 94;
                probe_scrub_stack();
                int64_t ctrl_discard = control_finalized;
                (void)py_set_remove(
                    set_root, pcc_gc_load_ptr(NULL, &e1_root)
                );
                armed = 0;
                if (control_finalized == ctrl_discard) {
                    printf("the discard callback's collect swept "
                           "nothing: that phase proves nothing\\n");
                    return 95;
                }
                if (py_err_occurred() != NULL) {
                    printf("set operation left an exception pending\n");
                    return 99;
                }
                set_root = pcc_gc_load_ptr(NULL, &set_root);
                e0_root = pcc_gc_load_ptr(NULL, &e0_root);
                e1_root = pcc_gc_load_ptr(NULL, &e1_root);
                e2_root = pcc_gc_load_ptr(NULL, &e2_root);
                if (discard_collects != 1) {
                    printf("discard callback did not collect: %lld\n",
                           (long long)discard_collects);
                    return 13;
                }
                if (py_set_len(set_root) != 2) {
                    printf("discard left len=%lld (expected 2)\n",
                           (long long)py_set_len(set_root));
                    return 14;
                }
                if (py_set_contains(set_root, e1_root) != 0) {
                    printf("discarded element still present\n");
                    return 15;
                }
                if (py_set_contains(set_root, e0_root) != 1
                    || py_set_contains(set_root, e2_root) != 1) {
                    printf("discard removed a survivor\n");
                    return 16;
                }

                for (int i = 0; i < 8; i++) {
                    (void)pcc_gc_collect(0);
                }
                set_root = pcc_gc_load_ptr(NULL, &set_root);

                if (pcc_gc_scheduler_root_count() != roots_before) {
                    printf("roots leaked: %lld -> %lld\n",
                           (long long)roots_before,
                           (long long)pcc_gc_scheduler_root_count());
                    return 18;
                }

                py_decref(pcc_gc_load_ptr(NULL, &e0_root));
                py_decref(pcc_gc_load_ptr(NULL, &e1_root));
                py_decref(pcc_gc_load_ptr(NULL, &e2_root));
                pcc_gc_scheduler_root_unregister_handle(e0_h);
                pcc_gc_scheduler_root_unregister_handle(e1_h);
                pcc_gc_scheduler_root_unregister_handle(e2_h);
                pcc_gc_scheduler_root_unregister_handle(sr_h);
                pcc_gc_scheduler_root_unregister_handle(s_h);
                py_decref(pcc_gc_load_ptr(NULL, &src_root));
                py_decref(pcc_gc_load_ptr(NULL, &set_root));
                pcc_gc_unpin((PyObject *)hash_class);
                pcc_gc_unpin((PyObject *)control_class);
                py_decref((PyObject *)hash_class);
                py_decref((PyObject *)control_class);
                return 0;
            }
        """.replace("__GC_KIND__", gc_kind),
        extra_include_dirs=(REPO_ROOT / "utils" / "fake_libc_include",),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, (
        f"{kind} {gc_kind} collect-during-set-ops returned {run.returncode}: "
        + run.stdout + run.stderr
    )


@pytest.mark.parametrize("gc_kind", ("PCC_GC_KIND_REFCOUNT_CYCLE",))
@pytest.mark.parametrize("kind", ["pcc_python"])
def test_collect_during_update_and_delete_keeps_container_consistent(
    tmp_path: Path,
    kind: str,
    gc_kind: str,
) -> None:
    """The insert sibling, for the update and delete paths.

    ``collect_during_insert`` covered publication.  Update walks a source
    across destination callbacks and delete commits a tombstone and releases a
    displaced value, so each has its own window in which a callback-driven
    mark/sweep can act on a half-committed container.  Both were probed only on
    the relocating backend.

    Every pointer the probe needs after a collect is a registered root: the
    collect relocates under backend 4, and reading a moved pointer afterwards
    produces a convincing false finding -- that mistake cost one round on the
    insert probe already.
    """
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="collect_during_update_delete_" + gc_kind.lower(),
        source_text=r"""
            #include "Python.h"
            #include <stdint.h>
            #include <stdio.h>

            static PyObject *dst_root;
            static PyObject *src_root;
            static PyObject *del_root;
            static PyObject *k0_root;
            static PyObject *k1_root;
            static PyObject *del_key_root;
            static PyObject *keep_key_root;
            static struct PyClassObject *hash_class;
            static struct PyClassObject *victim_class;
            static struct PyClassObject *control_class;
            static int64_t armed;
            static int64_t update_collects;
            static int64_t delete_collects;
            static int64_t victim_finalized;
            static int64_t control_finalized;

            extern struct PyClassObject *py_class_new(
                const char *, struct PyClassObject **, int32_t,
                const char **, int32_t
            );
            extern void py_class_add_method(
                struct PyClassObject *, const char *, PyObject *
            );
            extern PyObject *py_instance_new(struct PyClassObject *);

            /* An update from an exact dict reuses the source's cached
             * hashes, as CPython's dict merge does, so its callbacks are the
             * destination's equality checks: both keys hash to 7, and
             * inserting the second compares it with the first. */
            static PyObject *probe_hash(PyObject *self) {
                (void)self;
                if (armed == 2 && delete_collects == 0) {
                    (void)pcc_gc_collect(0);
                    delete_collects++;
                }
                return py_int_from_i64(7);
            }

            static PyObject *probe_eq(PyObject *self, PyObject *other) {
                (void)self;
                (void)other;
                if (armed == 1 && update_collects == 0) {
                    (void)pcc_gc_collect(0);
                    update_collects++;
                }
                Py_INCREF(Py_False);
                return Py_False;
            }

            /* The value removed by the delete.  Exactly one finalization. */
            static PyObject *probe_victim_del(PyObject *self) {
                (void)self;
                victim_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            /* Control: only a real tracing sweep can reclaim this cycle.  If it
             * never fires, the collects above did nothing and every assertion
             * below is vacuous. */
            /* One control per armed phase, checked immediately after that
             * phase.  A single control checked at the end only shows that SOME
             * later collect swept, which is not the claim being made. */
            /* The count-free collectors root by a conservative scan of the
             * stack: words a builder left in its dead frame would keep the
             * control cycle alive. Build out of line, then clear that
             * residue, as the GC4 production probes do (6bda7e91). */
            __attribute__((noinline)) static void probe_scrub_stack(void) {
                volatile unsigned char words[65536];
                for (int i = 0; i < (int)sizeof(words); i++) words[i] = 0;
            }

            __attribute__((noinline)) static int make_control(void) {
                PyObject *a = py_dict_new();
                PyObject *b = py_dict_new();
                PyObject *c = py_instance_new(control_class);
                PyObject *l = py_str_new("link", 4);
                PyObject *h = py_str_new("held", 4);
                if (a == NULL || b == NULL || c == NULL
                    || l == NULL || h == NULL) return 0;
                py_dict_set(a, l, b);
                py_dict_set(b, l, a);
                py_dict_set(a, h, c);
                py_decref(c);
                py_decref(a);
                py_decref(b);
                py_decref(l);
                py_decref(h);
                return 1;
            }

            static PyObject *probe_control_del(PyObject *self) {
                (void)self;
                control_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            int main(void) {

                hash_class = py_class_new(
                    "CollectingKey", NULL, 0, NULL, 0
                );
                victim_class = py_class_new(
                    "DeleteVictim", NULL, 0, NULL, 0
                );
                control_class = py_class_new(
                    "ControlValue", NULL, 0, NULL, 0
                );
                if (hash_class == NULL || victim_class == NULL
                    || control_class == NULL) return 3;
                pcc_gc_pin((PyObject *)hash_class);
                pcc_gc_pin((PyObject *)victim_class);
                pcc_gc_pin((PyObject *)control_class);
                py_class_add_method(
                    hash_class, "__hash__", (PyObject *)(uintptr_t)probe_hash
                );
                py_class_add_method(
                    hash_class, "__eq__", (PyObject *)(uintptr_t)probe_eq
                );
                py_class_add_method(
                    victim_class, "__del__",
                    (PyObject *)(uintptr_t)probe_victim_del
                );
                py_class_add_method(
                    control_class, "__del__",
                    (PyObject *)(uintptr_t)probe_control_del
                );

                /* Unreachable cycle holding a finalizable instance. */
                PyObject *cyc_a = py_dict_new();
                PyObject *cyc_b = py_dict_new();
                PyObject *control = py_instance_new(control_class);
                PyObject *link = py_str_new("link", 4);
                PyObject *held = py_str_new("held", 4);
                if (cyc_a == NULL || cyc_b == NULL || control == NULL
                    || link == NULL || held == NULL) return 4;
                py_dict_set(cyc_a, link, cyc_b);
                py_dict_set(cyc_b, link, cyc_a);
                py_dict_set(cyc_a, held, control);
                py_decref(control);
                py_decref(cyc_a);
                py_decref(cyc_b);
                py_decref(link);
                py_decref(held);

                /* ---- update: a destination equality check collects mid-walk ---- */
                dst_root = py_dict_new();
                src_root = py_dict_new();
                if (dst_root == NULL || src_root == NULL) return 5;
                k0_root = py_instance_new(hash_class);
                k1_root = py_instance_new(hash_class);
                if (k0_root == NULL || k1_root == NULL) return 6;
                py_dict_set(src_root, k0_root, py_int_from_i64(100));
                py_dict_set(src_root, k1_root, py_int_from_i64(101));
                /* An empty dict takes the whole table and compares nothing,
                 * as in CPython. */
                PyObject *own = py_str_new("own", 3);
                if (own == NULL) return 6;
                py_dict_set(dst_root, own, py_int_from_i64(1));
                py_decref(own);

                void *dst_h = pcc_gc_scheduler_root_register_handle(&dst_root);
                void *src_h = pcc_gc_scheduler_root_register_handle(&src_root);
                void *k0_h = pcc_gc_scheduler_root_register_handle(&k0_root);
                void *k1_h = pcc_gc_scheduler_root_register_handle(&k1_root);
                if (dst_h == NULL || src_h == NULL || k0_h == NULL
                    || k1_h == NULL) return 7;
                /* Baseline BEFORE the first armed phase: taken later, a root
                 * leaked by the update would be absorbed into it. */
                int64_t roots_before = pcc_gc_scheduler_root_count();

                if (!make_control()) return 90;
                probe_scrub_stack();
                int64_t ctrl_update = control_finalized;
                armed = 1;
                py_dict_update(dst_root, pcc_gc_load_ptr(NULL, &src_root));
                armed = 0;
                if (control_finalized == ctrl_update) {
                    printf("the update callback's collect swept nothing: that "
                           "phase proves nothing\n");
                    return 91;
                }
                dst_root = pcc_gc_load_ptr(NULL, &dst_root);
                src_root = pcc_gc_load_ptr(NULL, &src_root);
                k0_root = pcc_gc_load_ptr(NULL, &k0_root);
                k1_root = pcc_gc_load_ptr(NULL, &k1_root);

                if (py_err_occurred()) {
                    printf("update raised\n");
                    return 8;
                }
                if (update_collects != 1) {
                    printf("update callback did not collect: %lld\n",
                           (long long)update_collects);
                    return 9;
                }
                if (py_dict_len(dst_root) != 3) {
                    printf("update lost entries: len=%lld (expected 3)\n",
                           (long long)py_dict_len(dst_root));
                    return 10;
                }
                PyObject *g0 = py_dict_get(dst_root, k0_root);
                if (py_err_occurred() != NULL) {
                    printf("dict operation left an exception pending\n");
                    return 99;
                }
                PyObject *g1 = py_dict_get(dst_root, k1_root);
                if (py_err_occurred() != NULL) {
                    printf("dict operation left an exception pending\n");
                    return 99;
                }
                if (g0 == NULL || py_int_to_i64(g0, NULL) != 100
                    || g1 == NULL || py_int_to_i64(g1, NULL) != 101) {
                    printf("update entry wrong across collect\n");
                    return 11;
                }
                py_decref(g0);
                py_decref(g1);

                /* ---- delete: the key collects while the tombstone and the
                 *      displaced value release are being committed ---- */
                del_root = py_dict_new();
                if (del_root == NULL) return 12;
                del_key_root = py_instance_new(hash_class);
                keep_key_root = py_str_new("keep", 4);
                PyObject *victim = py_instance_new(victim_class);
                if (del_key_root == NULL || keep_key_root == NULL
                    || victim == NULL) return 13;
                py_dict_set(del_root, keep_key_root, py_int_from_i64(55));
                py_dict_set(del_root, del_key_root, victim);
                py_decref(victim);   /* the dict holds the only reference */

                void *del_h = pcc_gc_scheduler_root_register_handle(&del_root);
                void *dk_h = pcc_gc_scheduler_root_register_handle(
                    &del_key_root
                );
                void *kk_h = pcc_gc_scheduler_root_register_handle(
                    &keep_key_root
                );
                if (del_h == NULL || dk_h == NULL || kk_h == NULL) return 14;

                if (victim_finalized != 0) {
                    printf("victim died before the delete: %lld\n",
                           (long long)victim_finalized);
                    return 15;
                }

                if (!make_control()) return 92;
                probe_scrub_stack();
                int64_t ctrl_delete = control_finalized;
                armed = 2;
                (void)py_dict_del(del_root, pcc_gc_load_ptr(
                    NULL, &del_key_root
                ));
                armed = 0;
                if (control_finalized == ctrl_delete) {
                    printf("the delete callback's collect swept nothing: that "
                           "phase proves nothing\n");
                    return 93;
                }
                if (py_err_occurred() != NULL) {
                    printf("dict operation left an exception pending\n");
                    return 99;
                }
                del_root = pcc_gc_load_ptr(NULL, &del_root);
                del_key_root = pcc_gc_load_ptr(NULL, &del_key_root);
                keep_key_root = pcc_gc_load_ptr(NULL, &keep_key_root);

                if (delete_collects != 1) {
                    printf("delete callback did not collect: %lld\n",
                           (long long)delete_collects);
                    return 16;
                }
                if (py_dict_len(del_root) != 1) {
                    printf("delete left len=%lld (expected 1)\n",
                           (long long)py_dict_len(del_root));
                    return 17;
                }
                PyObject *gone = py_dict_get(del_root, del_key_root);
                if (py_err_occurred() != NULL) {
                    printf("dict operation left an exception pending\n");
                    return 99;
                }
                if (gone != NULL) {
                    printf("deleted key still present\n");
                    return 18;
                }
                PyObject *kept = py_dict_get(del_root, keep_key_root);
                if (py_err_occurred() != NULL) {
                    printf("dict operation left an exception pending\n");
                    return 99;
                }
                if (kept == NULL || py_int_to_i64(kept, NULL) != 55) {
                    printf("surviving entry lost across delete collect\n");
                    return 19;
                }
                py_decref(kept);

                for (int i = 0; i < 8; i++) {
                    (void)pcc_gc_collect(0);
                }
                del_root = pcc_gc_load_ptr(NULL, &del_root);

                if (victim_finalized != 1) {
                    printf("displaced value finalized %lld times "
                           "(expected exactly 1)\n",
                           (long long)victim_finalized);
                    return 20;
                }
                /* Retire the delete phase's own handles first: the baseline
                 * was taken before they existed, so comparing with them still
                 * registered is not like-for-like.  Retiring them here also
                 * means a root leaked by either phase now shows up. */
                pcc_gc_scheduler_root_unregister_handle(dk_h);
                pcc_gc_scheduler_root_unregister_handle(kk_h);
                pcc_gc_scheduler_root_unregister_handle(del_h);
                if (pcc_gc_scheduler_root_count() != roots_before) {
                    printf("roots leaked: %lld -> %lld\n",
                           (long long)roots_before,
                           (long long)pcc_gc_scheduler_root_count());
                    return 22;
                }

                py_decref(pcc_gc_load_ptr(NULL, &k0_root));
                py_decref(pcc_gc_load_ptr(NULL, &k1_root));
                py_decref(pcc_gc_load_ptr(NULL, &del_key_root));
                py_decref(pcc_gc_load_ptr(NULL, &keep_key_root));
                pcc_gc_scheduler_root_unregister_handle(k0_h);
                pcc_gc_scheduler_root_unregister_handle(k1_h);
                pcc_gc_scheduler_root_unregister_handle(src_h);
                pcc_gc_scheduler_root_unregister_handle(dst_h);
                py_decref(pcc_gc_load_ptr(NULL, &src_root));
                py_decref(pcc_gc_load_ptr(NULL, &dst_root));
                py_decref(pcc_gc_load_ptr(NULL, &del_root));
                pcc_gc_unpin((PyObject *)hash_class);
                pcc_gc_unpin((PyObject *)victim_class);
                pcc_gc_unpin((PyObject *)control_class);
                py_decref((PyObject *)hash_class);
                py_decref((PyObject *)victim_class);
                py_decref((PyObject *)control_class);
                return 0;
            }
        """.replace("__GC_KIND__", gc_kind),
        extra_include_dirs=(REPO_ROOT / "utils" / "fake_libc_include",),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, (
        f"{kind} {gc_kind} collect-during-update/delete returned "
        f"{run.returncode}: " + run.stdout + run.stderr
    )


@pytest.mark.parametrize("gc_kind", ("PCC_GC_KIND_REFCOUNT_CYCLE",))
@pytest.mark.parametrize("kind", ["pcc_python"])
def test_collect_during_insert_keeps_fresh_entry_alive_on_every_backend(
    tmp_path: Path,
    kind: str,
    gc_kind: str,
) -> None:
    """A callback that collects mid-insert must not strand the fresh entry.

    This is the class the relocation probes cannot reach, and it applies to
    every collector rather than only the one that moves objects.  The danger is
    that the container is already marked when the user ``__hash__`` runs, the
    callback drives a mark/sweep to completion, and the value published
    immediately afterwards is still white -- reachable only from a black
    object, so nothing will ever mark it, and the sweep frees it while the dict
    still points at it.

    The value carries ``__del__``, so a premature free is observed directly
    rather than inferred from a corrupted read.

    The garbage control must be collected before the fresh-entry observation.
    ``pcc_gc_collect`` is the entry point that actually marks and sweeps.
    """
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="collect_during_insert_" + gc_kind.lower(),
        source_text=r"""
            #include "Python.h"
            #include <stdint.h>
            #include <stdio.h>

            static PyObject *dict_root;
            static struct PyClassObject *hash_class;
            static struct PyClassObject *value_class;
            static int64_t armed;
            static int64_t mark_advances;
            static int64_t value_finalized;
            static int64_t control_finalized;
            static struct PyClassObject *control_class;
            static PyObject *key_root;
            static PyObject *settled_root;
            static PyObject *value_root;

            extern struct PyClassObject *py_class_new(
                const char *, struct PyClassObject **, int32_t,
                const char **, int32_t
            );
            extern void py_class_add_method(
                struct PyClassObject *, const char *, PyObject *
            );
            extern PyObject *py_instance_new(struct PyClassObject *);

            /* The dict is mid-insert here.  Drive the incremental mark as far
             * as it will go, so if the container is already black the entry
             * published after this call has no marker left to reach it. */
            static PyObject *probe_hash(PyObject *self) {
                (void)self;
                if (armed && mark_advances == 0) {
                    /* Force a real collection inside the hash callback. The
                     * insertion must allow user code to reenter safely. */
                    (void)pcc_gc_collect(0);
                    mark_advances++;
                }
                return py_int_from_i64(7);
            }

            /* Must never run: the dict holds the only reference and the dict
             * is a registered root for the whole probe. */
            static PyObject *probe_value_del(PyObject *self) {
                (void)self;
                value_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            /* Control.  Reachable only from an unreachable dict cycle, so
             * refcounting alone cannot free it and only a real tracing sweep
             * can.  If this never fires, the steps below collected nothing and
             * "the fresh entry survived" would be vacuous. */
            /* Build an unreachable cycle holding a finalizable instance.
             * Refcounting alone cannot reclaim it, so only a real tracing
             * sweep can.  One of these per armed phase, checked immediately
             * after that phase: a single shared control checked at the end only
             * shows that SOME later collect swept, which is not the claim. */
            /* The count-free collectors root by a conservative scan of the
             * stack: words a builder left in its dead frame would keep the
             * control cycle alive. Build out of line, then clear that
             * residue, as the GC4 production probes do (6bda7e91). */
            __attribute__((noinline)) static void probe_scrub_stack(void) {
                volatile unsigned char words[65536];
                for (int i = 0; i < (int)sizeof(words); i++) words[i] = 0;
            }

            __attribute__((noinline)) static int make_control(void) {
                PyObject *a = py_dict_new();
                PyObject *b = py_dict_new();
                PyObject *c = py_instance_new(control_class);
                PyObject *l = py_str_new("link", 4);
                PyObject *h = py_str_new("held", 4);
                if (a == NULL || b == NULL || c == NULL
                    || l == NULL || h == NULL) return 0;
                py_dict_set(a, l, b);
                py_dict_set(b, l, a);
                py_dict_set(a, h, c);
                py_decref(c);
                py_decref(a);
                py_decref(b);
                py_decref(l);
                py_decref(h);
                return 1;
            }

            static PyObject *probe_control_del(PyObject *self) {
                (void)self;
                control_finalized++;
                Py_INCREF(Py_None);
                return Py_None;
            }

            int main(void) {

                hash_class = py_class_new(
                    "Backend1MarkingKey", NULL, 0, NULL, 0
                );
                value_class = py_class_new(
                    "Backend1TrackedValue", NULL, 0, NULL, 0
                );
                control_class = py_class_new(
                    "Backend1ControlValue", NULL, 0, NULL, 0
                );
                if (hash_class == NULL || value_class == NULL
                    || control_class == NULL) return 3;
                pcc_gc_pin((PyObject *)hash_class);
                pcc_gc_pin((PyObject *)value_class);
                pcc_gc_pin((PyObject *)control_class);
                py_class_add_method(
                    control_class,
                    "__del__",
                    (PyObject *)(uintptr_t)probe_control_del
                );
                py_class_add_method(
                    hash_class,
                    "__hash__",
                    (PyObject *)(uintptr_t)probe_hash
                );
                py_class_add_method(
                    value_class,
                    "__del__",
                    (PyObject *)(uintptr_t)probe_value_del
                );

                dict_root = py_dict_new();
                if (dict_root == NULL) return 4;
                void *handle = pcc_gc_scheduler_root_register_handle(
                    &dict_root
                );
                if (handle == NULL) return 5;

                /* Settle the dict and let the mark reach it, so it is plausibly
                 * black by the time the armed insert runs. */
                settled_root = py_str_new("settled", 7);
                if (settled_root == NULL) return 6;
                py_dict_set(dict_root, settled_root, py_int_from_i64(1));

                key_root = py_instance_new(hash_class);
                value_root = py_instance_new(value_class);
                if (key_root == NULL || value_root == NULL) return 7;
                /* Backend 4 relocates during the collect the callback drives,
                 * so these must be roots or the probe reads stale pointers
                 * afterwards and blames the runtime for its own bug. */
                void *key_handle = pcc_gc_scheduler_root_register_handle(
                    &key_root
                );
                void *settled_handle = pcc_gc_scheduler_root_register_handle(
                    &settled_root
                );
                void *value_handle = pcc_gc_scheduler_root_register_handle(
                    &value_root
                );
                if (key_handle == NULL || settled_handle == NULL
                    || value_handle == NULL) return 19;
                int64_t roots_before = pcc_gc_scheduler_root_count();

                if (!make_control()) return 90;
                probe_scrub_stack();
                int64_t ctrl_before_insert = control_finalized;

                armed = 1;
                py_dict_set(dict_root, key_root, value_root);
                armed = 0;
                if (control_finalized == ctrl_before_insert) {
                    printf("the insert callback's collect swept nothing: this "
                           "phase proves nothing about a mid-insert collect\n");
                    return 91;
                }
                dict_root = pcc_gc_load_ptr(NULL, &dict_root);
                key_root = pcc_gc_load_ptr(NULL, &key_root);
                value_root = pcc_gc_load_ptr(NULL, &value_root);
                settled_root = pcc_gc_load_ptr(NULL, &settled_root);
                /* Hand the dict the only reference. */
                py_decref(value_root);

                if (py_err_occurred()) {
                    printf("insert raised\n");
                    return 8;
                }
                if (mark_advances != 1) {
                    printf("callback did not run: advances=%lld\n",
                           (long long)mark_advances);
                    return 9;
                }

                /* Complete several more cycles: a white entry reachable only
                 * from a black container would be swept here. */
                for (int i = 0; i < 8; i++) {
                    (void)pcc_gc_collect(0);
                }

                dict_root = pcc_gc_load_ptr(NULL, &dict_root);
                key_root = pcc_gc_load_ptr(NULL, &key_root);
                value_root = pcc_gc_load_ptr(NULL, &value_root);
                settled_root = pcc_gc_load_ptr(NULL, &settled_root);

                if (value_finalized != 0) {
                    printf("fresh entry finalized while still in the dict: "
                           "%lld\n", (long long)value_finalized);
                    return 10;
                }
                if (py_dict_len(dict_root) != 2) {
                    printf("dict len=%lld (expected 2)\n",
                           (long long)py_dict_len(dict_root));
                    return 11;
                }
                PyObject *got = py_dict_get(dict_root, key_root);
                if (py_err_occurred() != NULL) {
                    printf("py_dict_get raised on a key that must be present\n");
                    return 92;
                }
                if (got == NULL) {
                    printf("fresh entry lost from the dict\n");
                    return 12;
                }
                if (got != value_root) {
                    printf("fresh entry identity drifted: %p != %p\n",
                           (void *)got, (void *)value_root);
                    return 13;
                }
                py_decref(got);
                PyObject *kept = py_dict_get(dict_root, settled_root);
                if (py_err_occurred() != NULL) {
                    printf("py_dict_get raised on the settled key\n");
                    return 93;
                }
                if (kept == NULL || py_int_to_i64(kept, NULL) != 1) {
                    printf("settled entry lost\n");
                    return 14;
                }
                py_decref(kept);
                if (pcc_gc_scheduler_root_count() != roots_before) {
                    printf("roots leaked: %lld -> %lld\n",
                           (long long)roots_before,
                           (long long)pcc_gc_scheduler_root_count());
                    return 15;
                }

                py_decref(pcc_gc_load_ptr(NULL, &key_root));
                py_decref(pcc_gc_load_ptr(NULL, &settled_root));
                pcc_gc_scheduler_root_unregister_handle(key_handle);
                pcc_gc_scheduler_root_unregister_handle(settled_handle);
                pcc_gc_scheduler_root_unregister_handle(value_handle);
                pcc_gc_scheduler_root_unregister_handle(handle);
                py_decref(pcc_gc_load_ptr(NULL, &dict_root));
                pcc_gc_unpin((PyObject *)hash_class);
                pcc_gc_unpin((PyObject *)value_class);
                pcc_gc_unpin((PyObject *)control_class);
                py_decref((PyObject *)hash_class);
                py_decref((PyObject *)value_class);
                py_decref((PyObject *)control_class);
                return 0;
            }
        """.replace("__GC_KIND__", gc_kind),
        extra_include_dirs=(REPO_ROOT / "utils" / "fake_libc_include",),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=60
    )
    assert run.returncode == 0, (
        f"{kind} {gc_kind} collect-during-insert returned {run.returncode}: "
        + run.stdout + run.stderr
    )
