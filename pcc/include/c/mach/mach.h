#ifndef _FAKE_MACH_MACH_H
#define _FAKE_MACH_MACH_H

#include "../_fake_defines.h"
#include "../_fake_typedefs.h"

/* Minimal Mach task-info surface for pcc-compiled runtime sources
 * (py_os_rss.c). Layouts and constants are locked against the macOS SDK
 * by tests/python/test_sdk_struct_helpers_pcc.py:
 *   sizeof(struct mach_task_basic_info) == 48
 *   offsetof(resident_size) == 8
 *   MACH_TASK_BASIC_INFO_COUNT == 12, MACH_TASK_BASIC_INFO == 20
 *   KERN_SUCCESS == 0
 */

typedef int kern_return_t;
typedef unsigned int natural_t;
typedef int integer_t;
typedef unsigned int mach_msg_type_number_t;
typedef unsigned int mach_port_t;
typedef mach_port_t task_t;
typedef mach_port_t semaphore_t;
typedef mach_port_t task_name_t;
typedef natural_t task_flavor_t;
typedef integer_t *task_info_t;
typedef unsigned long long mach_vm_size_t;
typedef int policy_t;
typedef unsigned long vm_size_t;
typedef unsigned long vm_address_t;
typedef mach_port_t host_t;
typedef mach_port_t mach_port_name_t;
typedef integer_t host_flavor_t;
typedef integer_t *host_info_t;
typedef integer_t processor_flavor_t;
typedef integer_t *processor_info_array_t;

typedef struct time_value {
    integer_t seconds;
    integer_t microseconds;
} time_value_t;

struct mach_task_basic_info {
    mach_vm_size_t virtual_size;
    mach_vm_size_t resident_size;
    mach_vm_size_t resident_size_max;
    time_value_t user_time;
    time_value_t system_time;
    policy_t policy;
    integer_t suspend_count;
};
typedef struct mach_task_basic_info *mach_task_basic_info_t;

struct vm_statistics {
    natural_t free_count;
    natural_t active_count;
    natural_t inactive_count;
    natural_t wire_count;
    natural_t zero_fill_count;
    natural_t reactivations;
    natural_t pageins;
    natural_t pageouts;
    natural_t faults;
    natural_t cow_faults;
    natural_t lookups;
    natural_t hits;
    natural_t purgeable_count;
    natural_t purges;
    natural_t speculative_count;
};
typedef struct vm_statistics *vm_statistics_t;
typedef struct vm_statistics vm_statistics_data_t;

#define CPU_STATE_USER 0
#define CPU_STATE_SYSTEM 1
#define CPU_STATE_IDLE 2
#define CPU_STATE_NICE 3
#define CPU_STATE_MAX 4
struct processor_cpu_load_info {
    unsigned int cpu_ticks[CPU_STATE_MAX];
};
typedef struct processor_cpu_load_info *processor_cpu_load_info_t;
typedef struct processor_cpu_load_info processor_cpu_load_info_data_t;

#pragma pack(4)
struct task_basic_info {
    integer_t suspend_count;
    vm_size_t virtual_size;
    vm_size_t resident_size;
    time_value_t user_time;
    time_value_t system_time;
    policy_t policy;
};
#pragma pack()
typedef struct task_basic_info *task_basic_info_t;
typedef struct task_basic_info task_basic_info_data_t;

#ifdef __aarch64__
#define TASK_BASIC_INFO 18
#else
#define TASK_BASIC_INFO 5
#endif
#define TASK_BASIC_INFO_COUNT 10
#define HOST_VM_INFO 2
#define HOST_VM_INFO_COUNT 15
#define HOST_CPU_LOAD_INFO 3
#define HOST_CPU_LOAD_INFO_COUNT 4
#define PROCESSOR_CPU_LOAD_INFO 2
#define MACH_PORT_NULL 0
#define MACH_TASK_BASIC_INFO 20
#define MACH_TASK_BASIC_INFO_COUNT 12
#define KERN_SUCCESS 0
#define KERN_INVALID_ARGUMENT 4
#define KERN_RESOURCE_SHORTAGE 6
#define KERN_ABORTED 14
#define KERN_OPERATION_TIMED_OUT 49

extern mach_port_t mach_task_self_;
#define mach_task_self() mach_task_self_

host_t mach_host_self(void);
kern_return_t mach_port_deallocate(task_t, mach_port_name_t);
kern_return_t vm_deallocate(task_t, vm_address_t, vm_size_t);
kern_return_t host_statistics(host_t, host_flavor_t, host_info_t, mach_msg_type_number_t *);
kern_return_t host_processor_info(host_t, processor_flavor_t, natural_t *, processor_info_array_t *,
                                  mach_msg_type_number_t *);
kern_return_t task_info(
    task_name_t target_task,
    task_flavor_t flavor,
    task_info_t task_info_out,
    mach_msg_type_number_t *task_info_outCnt
);

#endif
