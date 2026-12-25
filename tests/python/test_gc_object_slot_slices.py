"""A bounded slot slice continues the object's whole visit exactly.

pcc_gc_visit_object_slots_slice visits the slots of one object from a cursor,
at most ``limit`` positions at a time: the full collection's passes scan in
such slices and resume where the previous stop ended, and
pcc_gc_visit_object_slots is the one unbounded slice. For each layout family
the slices, at every limit, must visit the same slots with the same roles in
the same order as the whole visit, count every position (an absent dict entry
or a list without items included) and report the next cursor, or -1 at the
end. A visitor may empty the slot that it is given, as the collector's clearing
does, and must then still be given every other slot of the object.
"""

from __future__ import annotations

import hashlib
import json
import os

import pytest

from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS


def _source() -> str:
    a = ABI_CONSTANTS
    constants = {
        "TAG": a["object.header.type_tag_offset"],
        "T_INSTANCE": a["object.type.instance"],
        "T_USER": a["object.type.user_class_start"] + 3,
        "T_CLASS": a["object.type.class"],
        "T_LIST": a["object.type.list"],
        "T_TUPLE": a["object.type.tuple"],
        "T_DICT": a["object.type.dict"],
        "T_FUNC": a["object.type.func"],
        "T_FILE": a["object.type.file"],
        "CLS": a["object.instance.cls_offset"],
        "FIELDS": a["object.instance.fields_offset"],
        "N_FIELDS": a["object.class.n_fields_offset"],
        "INSTANCE_SIZE": a["object.class.instance_size_offset"],
        "LIST_LEN": a["object.list.length_offset"],
        "LIST_ITEMS": a["object.list.items_offset"],
        "TUPLE_LEN": a["object.tuple.length_offset"],
        "DICT_ENTRIES": a["object.dict.entries_offset"],
        "DICT_USED": a["object.dict.entries_used_offset"],
        "ENTRY_SIZE": a["object.dict_entry.size"],
        "ENTRY_KEY": a["object.dict_entry.key_offset"],
    }
    defines = "".join("#define %s %d\n" % item for item in constants.items())
    return defines + r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>

extern int64_t pcc_gc_visit_object_slots(void *, void *, void *);
extern int64_t pcc_gc_object_slots_visit_fixed_owner_slots(void *, void *, void *);
extern int64_t pcc_gc_visit_object_slots_slice(void *, int64_t, int64_t, void *, void *, void *);

static int64_t object_words[32];
static int64_t aux_words[32];
/* A definition descriptor is static raw storage, not a managed object. */
static int64_t definition_words[16];
static unsigned char *object_bytes;
static unsigned char *aux_bytes;
static void *seen_slot[64];
static int64_t seen_role[64];
static int seen;
static int failures;

static void visitor(void *slot, int64_t role, void *context) {
    (void)context;
    if (seen < 64) {
        seen_slot[seen] = slot;
        seen_role[seen] = role;
    }
    seen++;
}

static void emptying_visitor(void *slot, int64_t role, void *context) {
    visitor(slot, role, context);
    *(void **)slot = 0;
}

static void put32(unsigned char *base, int offset, int32_t value) {
    memcpy(base + offset, &value, 4);
}

static void put64(unsigned char *base, int offset, int64_t value) {
    memcpy(base + offset, &value, 8);
}

static void reset(void) {
    memset(object_words, 0, sizeof(object_words));
    memset(aux_words, 0, sizeof(aux_words));
}

static void name_slot(void *slot) {
    unsigned char *raw = (unsigned char *)slot;
    if (raw >= object_bytes && raw < object_bytes + sizeof(object_words)) {
        printf(" o%d", (int)(raw - object_bytes));
    } else if (raw >= aux_bytes && raw < aux_bytes + sizeof(aux_words)) {
        printf(" a%d", (int)(raw - aux_bytes));
    } else {
        printf(" x");
    }
}

/* The slots of a visit that empties each one are those of a visit that leaves them. */
static void check_emptying(const char *name, void **whole_slot, int whole) {
    static int64_t object_copy[32];
    static int64_t aux_copy[32];
    memcpy(object_copy, object_words, sizeof(object_words));
    memcpy(aux_copy, aux_words, sizeof(aux_words));
    seen = 0;
    pcc_gc_visit_object_slots(object_bytes, emptying_visitor, 0);
    int same = seen == whole;
    for (int i = 0; same && i < whole && i < 64; i++) same = seen_slot[i] == whole_slot[i];
    if (!same) {
        printf("%s emptied: %d of %d slots\n", name, seen, whole);
        failures++;
    }
    memcpy(object_words, object_copy, sizeof(object_words));
    memcpy(aux_words, aux_copy, sizeof(aux_words));
}

static void check(const char *name, int64_t total) {
    void *whole_slot[64];
    int64_t whole_role[64];
    seen = 0;
    int64_t handled = pcc_gc_visit_object_slots(object_bytes, visitor, 0);
    int whole = seen;
    printf("%s h%d", name, (int)handled);
    for (int i = 0; i < whole && i < 64; i++) {
        whole_slot[i] = seen_slot[i];
        whole_role[i] = seen_role[i];
        name_slot(seen_slot[i]);
        printf("r%d", (int)seen_role[i]);
    }
    printf("\n");
    check_emptying(name, whole_slot, whole);
    static const int64_t limits[4] = {1, 2, 3, 1000};
    for (int l = 0; l < 4; l++) {
        int64_t limit = limits[l];
        int64_t cursor = 0;
        int collected = 0;
        for (int round = 0; round < 100; round++) {
            int64_t state[2] = {123, 456};
            seen = 0;
            int64_t result = pcc_gc_visit_object_slots_slice(
                object_bytes, cursor, limit, visitor, 0, state);
            if (result != handled) {
                printf("%s limit %d cursor %d: handled %d\n", name, (int)limit, (int)cursor, (int)result);
                failures++;
                return;
            }
            for (int i = 0; i < seen; i++) {
                if (collected + i >= whole || seen_slot[i] != whole_slot[collected + i]
                        || seen_role[i] != whole_role[collected + i]) {
                    printf("%s limit %d cursor %d: slot %d differs\n", name, (int)limit, (int)cursor, i);
                    failures++;
                    return;
                }
            }
            collected += seen;
            int64_t remaining = total - cursor;
            int64_t examined = remaining < limit ? remaining : limit;
            if (examined < 0) examined = 0;
            int64_t next = cursor + examined;
            int64_t expected_cursor = next < total ? next : -1;
            if (state[1] != examined || state[0] != expected_cursor) {
                printf("%s limit %d cursor %d: state %d %d\n", name, (int)limit, (int)cursor,
                       (int)state[0], (int)state[1]);
                failures++;
                return;
            }
            if (state[0] < 0) break;
            cursor = state[0];
        }
        if (collected != whole) {
            printf("%s limit %d: %d of %d slots\n", name, (int)limit, collected, whole);
            failures++;
            return;
        }
    }
}

/* The independent fixed-owner entry and the public full/sliced entry's
   exact addresses and roles must all match the documented ownership map.
   Check every valid cursor including end and beyond, plus rejected entry
   conditions. The source-checked theorem covers arbitrary positive budgets. */
static void check_fixed(const char *name, const int64_t *offsets, int64_t total) {
    seen = 0;
    int64_t handled = pcc_gc_object_slots_visit_fixed_owner_slots(object_bytes, visitor, 0);
    if (handled != 1 || seen != total) failures++;
    for (int64_t i = 0; i < total && i < seen; ++i) {
        if (seen_slot[i] != object_bytes + offsets[i] || seen_role[i] != 1) failures++;
    }
    for (int64_t cursor = 0; cursor <= total + 1; ++cursor) {
        for (int64_t limit = 1; limit <= total + 1; ++limit) {
            int64_t state[2] = {123, 456};
            int64_t remaining = cursor < total ? total - cursor : 0;
            int64_t count = remaining < limit ? remaining : limit;
            int64_t next = cursor + count < total ? cursor + count : -1;
            seen = 0;
            handled = pcc_gc_visit_object_slots_slice(object_bytes, cursor, limit, visitor, 0, state);
            if (handled != 1 || seen != count || state[0] != next || state[1] != count) failures++;
            for (int64_t i = 0; i < count && i < seen; ++i) {
                if (seen_slot[i] != object_bytes + offsets[cursor + i] || seen_role[i] != 1) failures++;
            }
        }
    }
    int64_t state[2] = {123, 456};
    seen = 0;
    if (pcc_gc_visit_object_slots_slice(object_bytes, -1, 1, visitor, 0, state) != 0
            || seen || state[0] != -1 || state[1] != 0) failures++;
    state[0] = 123; state[1] = 456;
    if (pcc_gc_visit_object_slots_slice(object_bytes, 0, 0, visitor, 0, state) != 0
            || seen || state[0] != -1 || state[1] != 0) failures++;
    printf("%s fixed exact\n", name);
}

int main(void) {
    object_bytes = (unsigned char *)object_words;
    aux_bytes = (unsigned char *)aux_words;

    /* An instance whose class reserves five field slots for two fields. */
    reset();
    put32(object_bytes, TAG, T_INSTANCE);
    put64(object_bytes, CLS, (int64_t)(intptr_t)aux_bytes);
    put32(aux_bytes, TAG, T_CLASS);
    put32(aux_bytes, N_FIELDS, 2);
    put32(aux_bytes, INSTANCE_SIZE, FIELDS + 5 * 8);
    check("instance", 6);

    /* A user-class instance: at least n_fields + 1 field slots. */
    reset();
    put32(object_bytes, TAG, T_USER);
    put64(object_bytes, CLS, (int64_t)(intptr_t)aux_bytes);
    put32(aux_bytes, TAG, T_CLASS);
    put32(aux_bytes, N_FIELDS, 1);
    check("user", 3);

    /* An instance without a class has nothing to visit. */
    reset();
    put32(object_bytes, TAG, T_INSTANCE);
    check("classless", 0);

    reset();
    put32(object_bytes, TAG, T_LIST);
    put64(object_bytes, LIST_LEN, 3);
    put64(object_bytes, LIST_ITEMS, (int64_t)(intptr_t)aux_bytes);
    check("list", 3);

    /* A list without items still counts every position. */
    reset();
    put32(object_bytes, TAG, T_LIST);
    put64(object_bytes, LIST_LEN, 3);
    check("itemless", 3);

    reset();
    put32(object_bytes, TAG, T_TUPLE);
    put64(object_bytes, TUPLE_LEN, 3);
    check("tuple", 3);

    /* Three dict entries, the middle one deleted (no key). */
    reset();
    put32(object_bytes, TAG, T_DICT);
    put64(object_bytes, DICT_ENTRIES, (int64_t)(intptr_t)aux_bytes);
    put64(object_bytes, DICT_USED, 3);
    put64(aux_bytes, ENTRY_KEY, 1);
    put64(aux_bytes, 2 * ENTRY_SIZE + ENTRY_KEY, 1);
    check("dict", 6);

    reset();
    put32(object_bytes, TAG, T_FUNC);
    put64(object_bytes, 40, (int64_t)(intptr_t)definition_words);
    const int64_t func_offsets[5] = {24, 32, 64, 80, 88};
    for (int i = 0; i < 5; ++i) put64(object_bytes, func_offsets[i], 1 + i * 4);
    check("func", 5);
    check_fixed("func", func_offsets, 5);
    if (*(void **)(object_bytes + 40) != (void *)definition_words) failures++;

    reset();
    put32(object_bytes, TAG, T_FILE);
    const int64_t file_offsets[2] = {56, 64};
    put64(object_bytes, 56, 1);
    put64(object_bytes, 64, 5);
    check("file", 2);
    check_fixed("file", file_offsets, 2);

    printf("failures %d\n", failures);
    return failures != 0;
}
'''


@pytest.mark.integration
def test_slices_continue_the_whole_visit(tmp_path, pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    from tests.python.process_timeout import run_process_group_timeout

    source = tmp_path / "slot_slices.c"
    source.write_text(_source())
    binary = tmp_path / "slot_slices"
    compile_owned_c_with_runtime(source, binary, runtime_archive=pcc_runtime_archive)
    result = run_process_group_timeout([str(binary)], timeout=60, env=dict(os.environ))
    receipt = {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
    }
    (tmp_path / "slot-slices.json").write_text(json.dumps(receipt, indent=2) + "\n")
    assert (result.returncode, result.stderr) == (0, ""), result.stdout
    assert result.stdout == (
        "instance h1 o16r2 o24r1 o32r1 o40r1 o48r1 o56r1\n"
        "user h1 o16r2 o24r1 o32r1\n"
        "classless h1\n"
        "list h1 a0r1 a8r1 a16r1\n"
        "itemless h1\n"
        "tuple h1 o24r1 o32r1 o40r1\n"
        "dict h1 a16r1 a8r1 a64r1 a56r1\n"
        "func h1 o24r1 o32r1 o64r1 o80r1 o88r1\n"
        "func fixed exact\n"
        "file h1 o56r1 o64r1\n"
        "file fixed exact\n"
        "failures 0\n"
    )
