// Loaded into a program by step_instructions.py: STEP_WAIT milliseconds after the start
// it takes the main thread through STEP_COUNT instructions one at a time, writes the
// load address and each program counter to STEP_OUT, and ends the process.
#include <mach/mach.h>
#include <mach-o/dyld.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
static thread_act_t target;
static mach_port_t port;
typedef struct { mach_msg_header_t h; mach_msg_body_t b; mach_msg_port_descriptor_t thread, task; NDR_record_t ndr; exception_type_t exception; mach_msg_type_number_t count; int64_t code[2]; char pad[512]; } request_t;
typedef struct { mach_msg_header_t h; NDR_record_t ndr; kern_return_t ret; } reply_t;
static kern_return_t step(int on) {
    arm_debug_state64_t d; mach_msg_type_number_t n = ARM_DEBUG_STATE64_COUNT;
    kern_return_t k = thread_get_state(target, ARM_DEBUG_STATE64, (thread_state_t)&d, &n);
    if (k) return k;
    d.__mdscr_el1 = on ? (d.__mdscr_el1 | 1) : (d.__mdscr_el1 & ~1ull);
    return thread_set_state(target, ARM_DEBUG_STATE64, (thread_state_t)&d, n);
}
static void *watch(void *unused) {
    long wanted = atol(getenv("STEP_COUNT")), got = 0;
    uint64_t *pcs = malloc(wanted * 8);
    usleep(atoi(getenv("STEP_WAIT")) * 1000);
    thread_suspend(target);
    kern_return_t k = step(1);
    if (k) { fprintf(stderr, "stepper: %s\n", mach_error_string(k)); _exit(3); }
    thread_resume(target);
    while (got < wanted) {
        request_t m;
        k = mach_msg(&m.h, MACH_RCV_MSG | MACH_RCV_TIMEOUT, 0, sizeof m, port, 3000, 0);
        if (k) { fprintf(stderr, "stepper: receive %s after %ld\n", mach_error_string(k), got); break; }
        arm_thread_state64_t s; mach_msg_type_number_t n = ARM_THREAD_STATE64_COUNT;
        thread_get_state(target, ARM_THREAD_STATE64, (thread_state_t)&s, &n);
        pcs[got++] = arm_thread_state64_get_pc(s);
        step(got < wanted);
        reply_t r = {0};
        r.h.msgh_bits = MACH_MSGH_BITS(MACH_MSGH_BITS_REMOTE(m.h.msgh_bits), 0);
        r.h.msgh_size = sizeof r; r.h.msgh_remote_port = m.h.msgh_remote_port; r.h.msgh_id = m.h.msgh_id + 100;
        r.ndr = NDR_record; r.ret = KERN_SUCCESS;
        mach_msg(&r.h, MACH_SEND_MSG, sizeof r, 0, 0, 0, 0);
        mach_port_deallocate(mach_task_self(), m.thread.name); mach_port_deallocate(mach_task_self(), m.task.name);
    }
    uint32_t image = 0;
    while (_dyld_get_image_header(image)->filetype != 2) image++;
    FILE *f = fopen(getenv("STEP_OUT"), "w");
    fprintf(f, "%llx\n", (unsigned long long)_dyld_get_image_vmaddr_slide(image));
    for (long i = 0; i < got; i++) fprintf(f, "%llx\n", (unsigned long long)pcs[i]);
    fclose(f);
    _exit(0);
}
__attribute__((constructor)) static void start(void) {
    if (!getenv("STEP_OUT")) return;
    target = mach_thread_self();
    mach_port_allocate(mach_task_self(), MACH_PORT_RIGHT_RECEIVE, &port);
    mach_port_insert_right(mach_task_self(), port, port, MACH_MSG_TYPE_MAKE_SEND);
    kern_return_t k = thread_set_exception_ports(target, EXC_MASK_BREAKPOINT, port, EXCEPTION_DEFAULT | MACH_EXCEPTION_CODES, ARM_THREAD_STATE64);
    if (k) fprintf(stderr, "stepper: ports %s\n", mach_error_string(k));
    pthread_t t; pthread_create(&t, 0, watch, 0);
}
