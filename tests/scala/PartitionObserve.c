#include "pcc_shared_managed.h"

extern int partition_value(int);
extern long partition_stats(int);
extern long pcc_gc_scheduler_root_count(void);

int main(void) {
    if (partition_value(42) != 42) return 1;
    if (partition_stats(42) != 42) return 5;
    long roots = pcc_gc_scheduler_root_count();
    for (int i = 0; i < 4; i++) {
        if (pcc_rt_managed_collect() < 0) return 2;
        if (partition_value(i) != i) return 3;
        if (partition_stats(i) != 42) return 6;
        if (pcc_gc_scheduler_root_count() != roots) return 4;
    }
    return 0;
}
