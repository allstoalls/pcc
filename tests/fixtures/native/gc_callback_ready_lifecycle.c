/* Every stop's owner waits on its own ready condition, which a peer readies
 * by parking at a safepoint, by entering a blocking call or by unregistering.
 * A peer that asks for a stop of its own parks until the owner resumes, then
 * holds its stop. Peers waiting for the world itself still need the final
 * resume. A readiness signal that is lost hangs this program; the runner's
 * timeout reports it. */
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_current_thread_id(void);
extern int64_t pcc_stop_the_world(void);
extern int64_t pcc_resume_world(void);
extern void pcc_thread_safepoint(void);
extern void pcc_thread_safepoint_turn(void);
extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern int64_t pcc_thread_world_stop_epoch_held(void);
extern int64_t pcc_thread_stop_requested_acquire(void);
extern int64_t pcc_thread_blocking_enter(void *);
extern void pcc_thread_blocking_leave(int64_t);
extern void *pcc_world_ready_cond_py;
extern void *pcc_world_active_ready_cond_py;

/* Peers 2 to 5 park; the last one parks, or on odd epochs contends. */
enum { PEERS = 7, EPOCHS = 32, BLOCKER = 0, DEPARTING = 1, PARKER = 2, CONTENDER = 6 };
static int started, leave_wait, entered_wait, left_wait, bad;

static void *peer(void *arg) {
    int role = (int)(uintptr_t)arg;
    if (pcc_current_thread_id() <= 0) {
        __atomic_store_n(&bad, 1, __ATOMIC_RELEASE);
        return NULL;
    }
    __atomic_add_fetch(&started, 1, __ATOMIC_RELEASE);
    if (role == BLOCKER || role == DEPARTING || role == CONTENDER) {
        while (!pcc_thread_stop_requested_acquire()) {}
        if (role == DEPARTING) return NULL;
        if (role == CONTENDER) {
            if (pcc_stop_the_world() != 0 || pcc_thread_world_stop_epoch_held() < 0
                    || pcc_world_active_ready_cond_py != pcc_world_ready_cond_py
                    || pcc_resume_world() != 0)
                __atomic_store_n(&bad, 1, __ATOMIC_RELEASE);
            return NULL;
        }
        int64_t entered = pcc_thread_blocking_enter(__builtin_frame_address(0));
        if (!entered) __atomic_store_n(&bad, 1, __ATOMIC_RELEASE);
        __atomic_store_n(&entered_wait, 1, __ATOMIC_RELEASE);
        while (!__atomic_load_n(&leave_wait, __ATOMIC_ACQUIRE)) {}
        pcc_thread_blocking_leave(entered);
        __atomic_store_n(&left_wait, 1, __ATOMIC_RELEASE);
    } else {
        while (!__atomic_load_n(&leave_wait, __ATOMIC_ACQUIRE)) pcc_thread_safepoint_turn();
    }
    return NULL;
}

int main(void) {
    if (pcc_current_thread_id() <= 0) return 1;
    for (int i = 0; i < EPOCHS; ++i) {
        started = leave_wait = entered_wait = left_wait = bad = 0;
        void *peers[PEERS];
        for (int j = 0; j < PEERS; ++j) {
            int role = j < PARKER ? j : (j == PEERS - 1 && i % 2 != 0) ? CONTENDER : PARKER;
            if (pcc_thread_start(&peers[j], peer, (void *)(uintptr_t)role)) return 2;
        }
        while (__atomic_load_n(&started, __ATOMIC_ACQUIRE) != PEERS) {
            if (__atomic_load_n(&bad, __ATOMIC_ACQUIRE)) return 3;
            pcc_thread_safepoint_turn();
        }
        if (pcc_stop_the_world() != 0) return 4;
        int64_t epoch = pcc_thread_world_stop_epoch_held();
        if (epoch < 0 || pcc_world_ready_cond_py == NULL
                || pcc_world_active_ready_cond_py != pcc_world_ready_cond_py) return 5;
        if (pcc_stop_the_world() != 0 || pcc_thread_world_stop_epoch_held() != epoch) return 6;
        if (pcc_resume_world() != 0 || pcc_thread_world_stop_epoch_held() != epoch) return 7;
        __atomic_store_n(&leave_wait, 1, __ATOMIC_RELEASE);
        if (__atomic_load_n(&left_wait, __ATOMIC_ACQUIRE)) return 8;
        if (pcc_resume_world() != 0 || pcc_thread_world_stop_epoch_held() >= 0) return 9;
        for (int j = 0; j < PEERS; ++j)
            if (pcc_thread_join(peers[j], NULL)) return 10;
        if (!entered_wait || !left_wait || bad || pcc_world_active_ready_cond_py != NULL)
            return 11;
    }
    printf("STOP_WORLD_READY_OK\n");
    return 0;
}
