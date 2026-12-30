/* What isolated index harnesses link besides the index itself: index invariant
 * failures must remain fatal. No index storage, membership algorithms,
 * allocator or collector behavior.
 */
#include "gc_index_native_dependencies.h"
#include <stdlib.h>

_Noreturn void pcc_platform_abort(void) { abort(); }
