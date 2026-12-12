"""Static initializers that fill a flexible array member.

upb's generated enum tables are ``struct { uint32_t mask_limit; uint32_t
value_count; uint32_t data[]; }`` objects with the bitmask and values in
``data``.  pcc lowered the member to ``[0 x i32]`` and dropped its elements,
so the object ended after the two counts and ``data[i]`` read the next global:
protobuf's closed-enum checks rejected every Edition value and
``upb_DefPool_New`` failed.  GCC and Clang place the elements after the
other members, which this test checks member by member.
"""

import os
import sys

this_dir = os.path.dirname(os.path.abspath(__file__))
parent_dir = os.path.dirname(os.path.dirname(this_dir))
sys.path.insert(0, parent_dir)

from tests.owned_c_execution import compile_and_run_owned_c


def test_flexible_array_member_static_initializers():
    source = r"""
        #include <stdint.h>
        #include <string.h>

        struct E { uint32_t limit; uint32_t count; uint32_t data[]; };
        struct Text { int64_t id; char tag; char text[]; };
        typedef struct E E;

        const struct E e1 = { 64, 3, { 0x7, 0x0, 0x384 } };
        const E e2 = { .count = 2, .data = { [1] = 9, [0] = 5 }, .limit = 1 };
        static const struct E e3 = { 2, 1, };
        struct Text t1 = { 7, 'x', "hello" };
        const struct E *refs[] = { &e1, &e2 };
        uint32_t after = 0xdead;

        static uint32_t sum(const struct E *e) {
            uint32_t total = 0;
            for (uint32_t i = 0; i < e->count; i++) total += e->data[i];
            return total;
        }

        int main(void) {
            static const struct E local = { 9, 2, { 40, 2 } };
            if (e1.limit != 64 || e1.count != 3) return 1;
            if (e1.data[0] != 0x7 || e1.data[1] != 0 || e1.data[2] != 0x384) return 2;
            if (e2.limit != 1 || e2.data[0] != 5 || e2.data[1] != 9) return 3;
            if (e3.limit != 2 || e3.count != 1) return 4;
            if (t1.id != 7 || t1.tag != 'x' || strcmp(t1.text, "hello") != 0) return 5;
            if (sizeof(struct E) != 8 || sizeof(struct Text) != 16) return 6;
            if (sum(refs[0]) != 907 || sum(refs[1]) != 14 || sum(&local) != 42) return 7;
            if (after != 0xdead) return 8;
            return 0;
        }
    """

    r = compile_and_run_owned_c(source)
    assert r.returncode == 0, (r.returncode, r.stderr)
