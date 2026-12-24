/* Observes one compiled Java entry against the shared managed ABI.
 *
 * This is a reference-counting stand-in for pcc_rt_managed_*, not the product
 * collector. Dropped memory is overwritten, stays unused until half of the
 * arena is gone and is then reused oldest first, so a use after the last drop,
 * a double drop and a root that the program forgot end the process or show up
 * in the output or the final counts.
 * tests/runtime_shared runs programs with the real runtime.
 * The startup in object_execution.py supplies observe_write and observe_exit.
 */
typedef long long word;
typedef struct Descriptor { word version, fixed, element, align, refs, element_refs; } Descriptor;
typedef struct Object {
    word live, count, uses, elements, slots;
    const Descriptor *descriptor;
    char *data;
    struct Object **children;
} Object;
typedef struct Handle { word live; Object *object; } Handle;

extern void observe_write(int descriptor, const char *text, word length);
extern void observe_exit(int status);

#define ARENA 50331648
#define LIVE 0x4a415641
static char arena[ARENA];
static word used, handles, objects, allocations;

static void report(const char *text)
{
    word length = 0;
    while (text[length]) length++;
    observe_write(2, text, length);
}

static void fail(const char *text)
{
    report("observer: ");
    report(text);
    report("\n");
    observe_exit(99);
}

static void number(word value)
{
    char text[24];
    int at = 24;
    unsigned long long rest = value < 0 ? 0ULL - (unsigned long long)value : (unsigned long long)value;
    do { text[--at] = (char)('0' + (int)(rest % 10)); rest /= 10; } while (rest);
    if (value < 0) text[--at] = '-';
    observe_write(2, text + at, 24 - at);
}

typedef struct Block { word size; struct Block *next; } Block;
#define CLASSES 64
static Block *oldest[CLASSES], *newest[CLASSES];

static void *fresh(word size)
{
    word class_of, i;
    Block *block;
    size = (size + 15) & ~(word)15;
    class_of = size / 16;
    if (used > ARENA / 2 && class_of < CLASSES && oldest[class_of]) {
        block = oldest[class_of];
        oldest[class_of] = block->next;
        for (i = 0; i < size / 8; i++) ((word *)(block + 1))[i] = 0;
        return block + 1;
    }
    if (used + size + 16 > ARENA) fail("arena exhausted");
    block = (Block *)(arena + used);
    block->size = size;
    used += size + 16;
    return block + 1;
}

static void retire(void *memory)
{
    Block *block = (Block *)memory - 1;
    word class_of = block->size / 16, i;
    /* Whatever still reads this memory sees neither its value nor a pointer. */
    for (i = 0; i < block->size / 8; i++) ((word *)memory)[i] = 0xDDDDDDDDDDDDDDDDLL;
    if (class_of >= CLASSES) return;
    block->next = 0;
    if (oldest[class_of]) newest[class_of]->next = block;
    else oldest[class_of] = block;
    newest[class_of] = block;
}

static Object *object_of(void *value)
{
    Handle *handle = (Handle *)value;
    if (handle->live != LIVE) fail("use of a dropped handle");
    if (handle->object->live != LIVE) fail("use of a freed object");
    return handle->object;
}

static void *handle_to(Object *object)
{
    Handle *handle = (Handle *)fresh(sizeof(Handle));
    handle->live = LIVE;
    handle->object = object;
    object->uses++;
    handles++;
    return handle;
}

static void release(Object *object)
{
    word i;
    if (object->live != LIVE || object->uses <= 0) fail("released a freed object");
    if (--object->uses) return;
    objects--;
    for (i = 0; i < object->slots; i++)
        if (object->children[i]) release(object->children[i]);
    retire(object->children);
    retire(object->data);
    retire(object);
}

int pcc_rt_managed_alloc(void *value, word count, void **result)
{
    const Descriptor *descriptor = (const Descriptor *)value;
    Object *object;
    if (descriptor->version != 1 || descriptor->align < 1 || descriptor->align > 16
        || (descriptor->align & (descriptor->align - 1)) || descriptor->fixed < 0 || descriptor->element < 0
        || descriptor->refs < 0 || descriptor->element_refs < 0) return 3;
    if (count < 0) return 2;
    object = (Object *)fresh(sizeof(Object));
    object->live = LIVE;
    object->descriptor = descriptor;
    object->elements = count;
    object->slots = descriptor->refs + count * descriptor->element_refs;
    object->data = (char *)fresh(descriptor->fixed + count * descriptor->element);
    object->children = (Object **)fresh(object->slots * (word)sizeof(Object *));
    objects++;
    allocations++;
    *result = handle_to(object);
    return 0;
}

int pcc_rt_managed_clone(void *value, void **result)
{
    *result = value ? handle_to(object_of(value)) : 0;
    return 0;
}

void pcc_rt_managed_drop(void *value)
{
    Object *object;
    if (!value) return;
    object = object_of(value);
    handles--;
    retire(value);
    release(object);
}

void *pcc_rt_managed_data(void *value) { return value ? object_of(value)->data : 0; }
void *pcc_rt_managed_descriptor(void *value) { return value ? (void *)object_of(value)->descriptor : 0; }
word pcc_rt_managed_element_count(void *value) { return value ? object_of(value)->elements : 0; }

int pcc_rt_managed_identity_equal(void *left, void *right)
{
    return (left ? object_of(left) : 0) == (right ? object_of(right) : 0);
}

int pcc_rt_managed_ref_store(void *value, word index, void *child)
{
    Object *object = value ? object_of(value) : 0, *next = child ? object_of(child) : 0, *previous;
    if (!object || index < 0 || index >= object->slots) return 3;
    if (next) next->uses++;
    previous = object->children[index];
    object->children[index] = next;
    if (previous) release(previous);
    return 0;
}

int pcc_rt_managed_ref_load(void *value, word index, void **result)
{
    Object *object = value ? object_of(value) : 0;
    if (!object || index < 0 || index >= object->slots) return 3;
    *result = object->children[index] ? handle_to(object->children[index]) : 0;
    return 0;
}

int pcc_rt_java_class_enter(word *state)
{
    if (*state == 0) { *state = 7; return 1; }
    return *state == -1 || *state == 7 ? 0 : -1;
}

int pcc_rt_java_class_publish(word *state, int succeeded)
{
    if (*state != 7) return -1;
    *state = succeeded ? -1 : -2;
    return 0;
}

void pcc_debug_fatal_py(const char *text) { fail(text); }

extern void observed_entry(int selector);

static int argument(const char *text)
{
    int result = 0;
    while (*text) result = result * 10 + *text++ - '0';
    return result;
}

/* Arguments: the selector passed to the entry, and the number of calls. */
int observe(int count, char **arguments)
{
    word held = 0, kept = 0;
    int selector = count > 1 ? argument(arguments[1]) : 0, rounds = count > 2 ? argument(arguments[2]) : 1;
    for (; rounds > 0; rounds--) {
        held = handles;
        kept = objects;
        observed_entry(selector);
    }
    report("observed allocations ");
    number(allocations);
    report(" growth ");
    number(handles - held);
    report(" ");
    number(objects - kept);
    report("\n");
    return 0;
}
