/* Runs the function `run` on the runtime of pcc and reports what it left.
 *
 * The function belongs to a library, so that many programs share one linked
 * runtime, or with LINKED to this program.
 * Arguments: the library, the number of calls, and after how many new objects
 * the runtime starts a collection. A small number makes it collect at many
 * allocations of the program. A cycle that the program drops is garbage, so
 * after a collection the last call must have left nothing.
 */
typedef long long word;

#ifdef LINKED
extern void run(int selector);
#else
extern void *dlopen(const char *path, int mode);
extern void *dlsym(void *library, const char *name);
extern char *dlerror(void);
#endif
extern void py_gc_init(void);
extern void py_gc_set_threshold(word young, word middle, word old);
extern word py_gc_collect(void);
extern word py_gc_get_count(word generation);
extern word py_gc_get_stat(word generation, word field);
extern word pcc_allocator_live_requested_bytes(void);
extern word write(int descriptor, const void *text, word length);

static void report(const char *text)
{
    word length = 0;
    while (text[length]) length++;
    write(2, text, length);
}

static void number(word value)
{
    char text[24];
    int at = 24;
    unsigned long long rest = value < 0 ? 0ULL - (unsigned long long)value : (unsigned long long)value;
    do { text[--at] = (char)('0' + (int)(rest % 10)); rest /= 10; } while (rest);
    if (value < 0) text[--at] = '-';
    write(2, text + at, 24 - at);
}

static word argument(const char *text)
{
    word result = 0;
    while (*text) result = result * 10 + *text++ - '0';
    return result;
}

static word collect(void)
{
    word found, all = 0;
    while ((found = py_gc_collect())) all += found;
    return all;
}

int main(int count, char **arguments)
{
    /* The caller always gives three arguments. */
    word rounds = argument(arguments[2]), objects = 0, bytes = 0, runs = 0, cycles = 0;
#ifndef LINKED
    void *library = dlopen(arguments[1], 2);
    void (*run)(int selector) = library ? (void (*)(int))dlsym(library, "run") : 0;
    if (!run) {
        report(dlerror());
        return 98;
    }
#endif
    py_gc_init();
    py_gc_set_threshold(argument(arguments[3]), 10, 10);
    for (; rounds > 0; rounds--) {
        objects = py_gc_get_count(0);
        bytes = pcc_allocator_live_requested_bytes();
        run(0);
        runs = py_gc_get_stat(0, 0) + py_gc_get_stat(2, 0);
        cycles = py_gc_get_stat(0, 1) + py_gc_get_stat(2, 1) + collect();
    }
    report("runtime collections ");
    number(runs);
    report(" cyclic ");
    number(cycles);
    report(" growth ");
    number(py_gc_get_count(0) - objects);
    report(" ");
    number(pcc_allocator_live_requested_bytes() - bytes);
    report("\n");
    return 0;
}
