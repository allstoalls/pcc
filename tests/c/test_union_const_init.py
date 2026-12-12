import os
import sys

this_dir = os.path.dirname(os.path.abspath(__file__))
# tests/{c,python}/<file>.py -> repo root is two levels up. This used to
# rely on tests/conftest.py's global Path.resolve/dirname shim.
parent_dir = os.path.dirname(os.path.dirname(this_dir))
sys.path.insert(0, parent_dir)

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

from tests.owned_c_execution import compile_and_run_owned_c


def test_static_const_union_scalar_initializer():
    source = r"""
        union U { int i; double d; };
        static const union U u = { 42 };

        int main() {
            return u.i == 42 ? 0 : 1;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, r.stderr


def test_static_const_union_scalar_initializer_via_evaluator():
    source = r"""
        union U {
            int i;
            unsigned char bytes[4];
        };

        static const union U nativeendian = {1};

        int main() {
            return nativeendian.i == 1 && nativeendian.bytes[0] == 1 ? 0 : 1;
        }
    """

    ret = CEvaluator().evaluate(source, optimize=False)
    assert ret == 0


def test_static_const_union_nested_struct_initializer():
    source = r"""
        typedef union Value {
            void *p;
            long long raw;
            unsigned char ub;
        } Value;

        typedef union Node {
            struct {
                Value value_;
                unsigned char value_tt;
                unsigned char key_tt;
                int next;
                Value key_val;
            } u;
            struct {
                Value value_;
                unsigned char tt_;
            } i_val;
        } Node;

        static const Node dummynode = {
            {{0}, 16, 9, 0, {0}}
        };

        int main() {
            return dummynode.u.value_.p == 0 &&
                   dummynode.u.value_tt == 16 &&
                   dummynode.u.key_tt == 9 &&
                   dummynode.u.next == 0 &&
                   dummynode.u.key_val.p == 0 ? 0 : 1;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, r.stderr


def test_static_union_holding_an_address_keeps_the_address():
    # upb's generated mini tables are arrays of exactly this shape: a union
    # whose designated member points at another global.  The address used to
    # become 0, and upb's decoder crashed loading descriptor.proto.
    source = r"""
        struct T { int a; };
        typedef union { const struct T *const *p; const int *e; } Sub;
        typedef union { int (*fn)(void); long raw; } Callback;
        struct Holder { int tag; Sub sub; };

        const struct T t = {42};
        const struct T *t_ptr = &t;
        static const int values[3] = {5, 6, 7};
        static int seven(void) { return 7; }

        static const Sub subs[3] = {
            {.p = &t_ptr},
            {.e = &values[2]},
            {.e = 0},
        };
        static const Sub first = {&t_ptr};
        static const Callback callback = {seven};
        static const struct Holder holder = {3, {.e = &values[1]}};

        int main(void) {
            if (subs[0].p != &t_ptr || (*subs[0].p)->a != 42) return 1;
            if (subs[1].e != &values[2] || *subs[1].e != 7) return 2;
            if (subs[2].e != 0) return 3;
            if (first.p != &t_ptr) return 4;
            if (callback.fn() != 7) return 5;
            if (holder.tag != 3 || *holder.sub.e != 6) return 6;
            return 0;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, (r.returncode, r.stderr)


def test_static_pointer_wide_integer_holding_an_address():
    # upb and CPython-style tables store addresses in integer fields:
    # ``static long g = (long)&x;``.  GCC and Clang accept a cast of an
    # address constant to a pointer-wide integer, with a constant offset.
    # pcc rejected it as "initializer is not a compile-time constant".
    source = r"""
        static int x = 5;
        static int arr[4] = {1, 2, 3, 4};
        static int seven(void) { return 7; }
        static long g = (long)&x;
        static long gs[3] = {(long)&x, (long)&arr[2], (long)arr};
        static unsigned long gu = (unsigned long)&arr[1] + 8;
        static long back = 4 + (long)&arr[2] - 8;
        static unsigned long fn = (unsigned long)seven;
        struct S { long a; void *p; int tag; };
        static struct S s = {(long)&x, &x, 9};

        int main(void) {
            if (g != (long)&x || *(int *)g != 5) return 1;
            if (gs[0] != (long)&x || gs[1] != (long)&arr[2] || gs[2] != (long)arr) return 2;
            if (gu != (unsigned long)&arr[3] || *(int *)gu != 4) return 3;
            if (back != (long)&arr[1] || *(int *)back != 2) return 4;
            if (((int (*)(void))fn)() != 7) return 5;
            if (s.a != (long)&x || s.p != &x || s.tag != 9) return 6;
            return 0;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, (r.returncode, r.stderr)
