"""Published name keys: one per distinct name, alive across races and collection.

The cache finds a name by its bytes, not by the C string's address: a
compiled image keeps a private copy of each name literal per function, so an
address-keyed table of 4096 slots filled in native pcc1 and most module
global and attribute reads fell back to building a str per lookup. The probe
checks that equal bytes share a key at any address, that a rewritten buffer
gets the key of its current bytes, that the hash spreads single-byte
differences into the slot-index bits, that the length cap holds, and that
names inserted from four threads while the table grows keep one key each and
are no roots of the collector.
"""
import os
import subprocess

from tests.owned_c_execution import compile_owned_c_with_runtime


PROBE = r'''
#include "py_runtime.h"
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern PyObject *pcc_cached_name_key(const char *text);
extern int64_t pcc_name_bytes_hash(const char *text, int64_t length);
extern int64_t pcc_gc_scheduler_root_count(void);
#define THREADS 4
#define PER_THREAD 3000
struct Worker { int index; PyObject *shared; PyObject *keys[PER_THREAD]; int failed; };
static void name_of(char *out, int thread, int value) {
    const char *prefix = "worker_";
    int n = 0;
    while (prefix[n]) { out[n] = prefix[n]; n++; }
    out[n++] = (char)('a' + thread);
    out[n++] = '_';
    char digits[12];
    int count = 0;
    do { digits[count++] = (char)('0' + value % 10); value /= 10; } while (value);
    while (count) out[n++] = digits[--count];
    out[n] = 0;
}
static void *worker(void *raw) {
    struct Worker *state = (struct Worker *)raw;
    char buffer[48];
    if (pcc_current_thread_id() <= 0) { state->failed = 1; return NULL; }
    for (int i = 0; i < PER_THREAD; i++) {
        name_of(buffer, state->index, i);
        PyObject *key = pcc_cached_name_key(buffer);
        if (!key || strcmp(py_str_utf8(key), buffer) != 0) { state->failed = 2; break; }
        state->keys[i] = key;
        /* A name every worker reads keeps one key while the table grows. */
        PyObject *shared = pcc_cached_name_key("parallel_name");
        if (!shared || strcmp(py_str_utf8(shared), "parallel_name") != 0) { state->failed = 3; break; }
        if (state->shared && state->shared != shared) { state->failed = 4; break; }
        state->shared = shared;
        if ((i & 63) == 0) pcc_thread_safepoint();
    }
    pcc_thread_unregister_current();
    return NULL;
}
/* Distinct low 12 bits over 255 names that differ only in the byte at
   `position` of a 24-byte name. */
static int spread_at(int position) {
    static unsigned char seen[4096];
    char name[25];
    int distinct = 0;
    memset(seen, 0, sizeof(seen));
    for (int value = 1; value < 256; value++) {
        memset(name, 'n', 24);
        name[24] = 0;
        name[position] = (char)value;
        unsigned slot = (unsigned)(pcc_name_bytes_hash(name, 24) & 4095);
        if (!seen[slot]) { seen[slot] = 1; distinct++; }
    }
    return distinct;
}
int main(int argc, char **argv) {
    if (sizeof(pthread_t) != sizeof(void *)) return 21;
    (void)argc;
    (void)argv;
    if (pcc_current_thread_id() <= 0) return 2;
    char *names = (char *)malloc(8192);
    if (!names) return 3;
    strcpy(names, "alpha");
    PyObject *first = pcc_cached_name_key(names);
    if (!first || strcmp(py_str_utf8(first), "alpha") != 0) return 4;
    if (pcc_cached_name_key(names) != first) return 5;
    /* Entries are found by bytes: another buffer holding the name shares
       its key, as the per-function literal copies of a compiled image do. */
    strcpy(names + 4096, "alpha");
    if (pcc_cached_name_key(names + 4096) != first) return 6;
    if (pcc_name_bytes_hash(names, 5) != pcc_name_bytes_hash(names + 4096, 5)) return 22;
    /* A rewritten buffer finds the key of its current bytes. */
    strcpy(names, "beta");
    PyObject *second = pcc_cached_name_key(names);
    if (!second || second == first || strcmp(py_str_utf8(second), "beta") != 0) return 7;
    if (strcmp(py_str_utf8(first), "alpha") != 0) return 8;
    strcpy(names, "alpha");
    if (pcc_cached_name_key(names) != first) return 9;
    /* One differing byte at either end of any 8-byte word reaches the low
       bits a slot index uses (255 random slots of 4096 give about 247). */
    int positions[5] = {0, 7, 8, 15, 23};
    for (int i = 0; i < 5; i++) {
        if (spread_at(positions[i]) < 230) return 30 + i;
    }
    /* Names up to 256 bytes are cached; longer ones use per-call keys. */
    memset(names, 'x', 257);
    names[256] = 0;
    PyObject *longest = pcc_cached_name_key(names);
    if (!longest || pcc_cached_name_key(names) != longest) return 15;
    names[256] = 'x';
    names[257] = 0;
    if (pcc_cached_name_key(names) != NULL) return 16;
    /* 12000 names from four threads grow the 1024-slot table four times. */
    pthread_t threads[THREADS];
    struct Worker *states = (struct Worker *)calloc(THREADS, sizeof(struct Worker));
    if (!states) return 17;
    int64_t roots = pcc_gc_scheduler_root_count();
    for (int i = 0; i < THREADS; i++) {
        states[i].index = i;
        if (pthread_create(&threads[i], NULL, worker, &states[i]) != 0) return 10;
    }
    int64_t entered = pcc_thread_blocking_enter(__builtin_frame_address(0));
    for (int i = 0; i < THREADS; i++) {
        if (pthread_join(threads[i], NULL) != 0) return 20;
    }
    pcc_thread_blocking_leave(entered);
    char buffer[48];
    for (int t = 0; t < THREADS; t++) {
        if (states[t].failed) return 40 + states[t].failed;
        if (states[t].shared != states[0].shared) return 11;
        for (int i = 0; i < PER_THREAD; i++) {
            name_of(buffer, t, i);
            if (pcc_cached_name_key(buffer) != states[t].keys[i]) return 12;
        }
    }
    /* No collection has to look at the names: a str is in no cycle. */
    if (pcc_gc_scheduler_root_count() != roots) return 19;
    pcc_gc_collect(1);
    if (pcc_cached_name_key("parallel_name") != states[0].shared) return 13;
    if (strcmp(py_str_utf8(first), "alpha") != 0) return 14;
    name_of(buffer, 3, PER_THREAD - 1);
    if (strcmp(py_str_utf8(states[3].keys[PER_THREAD - 1]), buffer) != 0) return 18;
    free(states);
    free(names);
    puts("THREADED_NAME_CACHE_OK");
    return 0;
}
'''


def test_owned_c_cache_race_buffer_reuse_and_root_lifetime(tmp_path, pcc_runtime_archive):
    source = tmp_path / "name_cache.c"
    source.write_text(PROBE)
    binary = tmp_path / "name_cache"
    compile_owned_c_with_runtime(source, binary, runtime_archive=pcc_runtime_archive)
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ, PATH="/nonexistent"))
    (tmp_path / "probe.stdout").write_text(result.stdout)
    (tmp_path / "probe.stderr").write_text(result.stderr)
    assert (result.returncode, result.stdout, result.stderr) == (0, "THREADED_NAME_CACHE_OK\n", "")
