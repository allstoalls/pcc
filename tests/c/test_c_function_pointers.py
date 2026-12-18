"""Function pointers: declarators at any depth and the type of a call's result.

C11 6.5.2.2p5 gives a call the return type of the called function. How the
pointer was reached (typedef, member, element, parameter, cast, another call)
must not change it, so an unsigned result never becomes negative. The expected
values are the ones Clang and GCC produce.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PRELUDE = r"""
int printf(const char *, ...);
typedef unsigned char Byte;
typedef unsigned char (*Ptr)(int);
typedef unsigned char (Fn)(int);
typedef Byte (*Named)(int);
typedef Ptr Alias;
typedef Fn *FnPtr;
typedef Ptr Pair[2];
typedef Ptr (*Getter)(void);
typedef unsigned (*Word)(int);
typedef unsigned (*Old)();
typedef unsigned short (*Half)(int);
typedef signed char (*Signed)(int);
typedef _Bool (*Flag)(int);
typedef unsigned long long (*Long)(int);
typedef Byte (*Variadic)(const char *, ...);
typedef struct Node Node;
typedef Byte (*Visit)(Node *);
struct Node { Visit visit; Node *next; Byte (*(*pick)(int))(Node *); };

unsigned char wrap(int x) { return (unsigned char)(x * 100); }
unsigned big(int x) { return 4000000000u + x; }
unsigned old(a) int a; { return 4000000000u + a; }
unsigned short half(int x) { return (unsigned short)(x * 10000); }
signed char small(int x) { return (signed char)(x * 100); }
_Bool flag(int x) { return x > 1; }
unsigned long long wide(int x) { return (unsigned long long)-x; }
Byte variadic(const char *f, ...) { return (Byte)f[0]; }
Byte visit(Node *n) { return 244; }
Byte (*pick(int x))(Node *) { return x ? visit : 0; }
Ptr get(void) { return wrap; }
Fn *get_function(void) { return wrap; }
unsigned char (*get_plain(void))(int) { return wrap; }

struct Table {
    Ptr p; Alias a; FnPtr f; Fn *g; Ptr t[2]; Pair pair; Ptr *pp; Word w; Half h; Signed s;
    union { Ptr u; void *v; } un; unsigned char (*d)(int);
};
static Ptr file_ptr = wrap;
Alias file_alias = wrap;
Fn *file_function = wrap;
Ptr file_table[2] = {wrap, wrap};
static const Pair file_pair = {wrap, wrap};
Word file_word = big;
extern Ptr later;
Ptr later = wrap;
#define SHOW(e) printf("%lld %d %d\n", (long long)(e), (int)((e) > -1), (int)((e) / 3))
"""

# value, value > -1, value / 3 in the type the call has after promotion
BYTE, WORD, HALF = (244, 1, 81), (4000000005, 0, 1333333335), (50000, 1, 16666)
SIGNED, FLAG, LONG = (-12, 0, -4), (1, 1, 0), (-5, 0, 1431655763)

PARAMETERS = {
    "p(5)": BYTE, "a(5)": BYTE, "f(5)": BYTE, "g(5)": BYTE, "h(5)": BYTE, "t[1](5)": BYTE, "pair[1](5)": BYTE,
    "(*pp)(5)": BYTE, "pp[0](5)": BYTE, "cp(5)": BYTE, "d(5)": BYTE, "n(5)": BYTE, "w(5)": WORD, "hf(5)": HALF,
    "s(5)": SIGNED, "fl(5)": FLAG, "l(5)": LONG,
    "(*p)(5)": BYTE, "(**p)(5)": BYTE, "(*f)(5)": BYTE, "(p)(5)": BYTE, "(&*p)(5)": BYTE,
}
LOCALS = {
    "p(5)": BYTE, "a(5)": BYTE, "g(5)": BYTE, "h(5)": BYTE, "t[one](5)": BYTE, "pair[one](5)": BYTE,
    "(*pp)(5)": BYTE, "pp[0](5)": BYTE, "w(5)": WORD, "(*pw)(5)": WORD, "hf(5)": HALF, "s(5)": SIGNED,
    "kept(5)": BYTE, "cp(5)": BYTE, "vp(5)": BYTE, "o(5)": WORD, "v(\"\\xf4\", 1, 2)": BYTE,
    "m.p(5)": BYTE, "m.a(5)": BYTE, "m.f(5)": BYTE, "m.g(5)": BYTE, "m.t[1](5)": BYTE, "m.pair[1](5)": BYTE,
    "(*m.pp)(5)": BYTE, "m.w(5)": WORD, "m.h(5)": HALF, "m.s(5)": SIGNED, "m.un.u(5)": BYTE, "m.d(5)": BYTE,
    "q->p(5)": BYTE, "q->f(5)": BYTE, "q->t[1](5)": BYTE, "(*q->p)(5)": BYTE, "q->w(5)": WORD,
    "many[1].p(5)": BYTE, "many[1].t[0](5)": BYTE,
    "file_ptr(5)": BYTE, "file_alias(5)": BYTE, "file_function(5)": BYTE, "file_table[1](5)": BYTE,
    "file_pair[1](5)": BYTE, "file_word(5)": WORD, "later(5)": BYTE,
    "get()(5)": BYTE, "get_function()(5)": BYTE, "get_plain()(5)": BYTE, "getter()(5)": BYTE, "(*getter)()(5)": BYTE,
    "((Ptr)raw)(5)": BYTE, "((Fn *)raw)(5)": BYTE, "((unsigned char (*)(int))raw)(5)": BYTE, "(*(Ptr *)&raw)(5)": BYTE,
    "(one ? p : a)(5)": BYTE, "(one ? p : wrap)(5)": BYTE, "(one ? wrap : p)(5)": BYTE, "(one ? s : small)(5)": SIGNED,
    "(set = wrap)(5)": BYTE, "(set = p)(5)": BYTE, "(one, p)(5)": BYTE, "(&wrap)(5)": BYTE, "(*wrap)(5)": BYTE,
    "({ Ptr z = wrap; z; })(5)": BYTE,
    "head.visit(&head)": BYTE, "head.next->visit(&head)": BYTE, "head.pick(1)(&head)": BYTE,
    "(*head.next->pick(1))(&tail)": BYTE,
}


def _statements(cases):
    return "".join(f"    SHOW({expression});\n" for expression in cases)


def _run(program):
    result = compile_and_run_owned_c(program)
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_calls_keep_the_unsigned_result_type():
    program = (PRELUDE + "static void parameters(Ptr p, Alias a, Fn f, Fn *g, FnPtr h, Ptr t[], Pair pair, Ptr *pp,\n"
               "        const Ptr cp, unsigned char (*d)(int), Named n, Word w, Half hf, Signed s, Flag fl, Long l) {\n"
               + _statements(PARAMETERS) + r"""}
int main(int one, char **argv) {
    Ptr p = wrap, t[2] = {wrap, wrap}, *pp = &p, set; Alias a = wrap; Fn *g = wrap; FnPtr h = wrap; Pair pair;
    Word w = big, *pw = &w; Half hf = half; Signed s = small; static Ptr kept = wrap; const Ptr cp = wrap;
    volatile Ptr vp = wrap; Old o = old; Variadic v = variadic; Getter getter = get; void *raw = (void *)wrap;
    struct Table m = {wrap, wrap, wrap, wrap, {wrap, wrap}, {wrap, wrap}, &p, big, half, small, {wrap}, wrap};
    struct Table *q = &m, many[2] = {m, m};
    Node tail = {visit, 0, pick}, head = {visit, &tail, pick};
    pair[0] = wrap; pair[1] = wrap;
    parameters(wrap, wrap, wrap, wrap, wrap, t, pair, pp, wrap, wrap, wrap, big, half, small, flag, wide);
""" + _statements(LOCALS) + r"""    {
        typedef signed char (*Ptr)(int);
        Ptr shadow = small;
        SHOW(shadow(5));
        SHOW(p(5));
        { typedef unsigned (*Ptr)(int); Ptr inner = big; SHOW(inner(5)); SHOW(shadow(5)); }
    }
    { signed char (*p)(int) = small; SHOW(p(5)); }
    return 0;
}
""")
    expected = [*PARAMETERS.items(), *LOCALS.items(), ("typedef shadowed by a signed one", SIGNED),
                ("outer pointer under the shadow", BYTE), ("typedef shadowed twice", WORD),
                ("middle typedef", SIGNED), ("object shadowed by a signed one", SIGNED)]
    actual = [tuple(int(value) for value in line.split()) for line in _run(program).splitlines()]
    assert list(zip([name for name, _ in expected], actual)) == expected
    assert len(actual) == len(expected)


PROGRAMS = {
    "pointers-to-function-pointers": (r"""
int printf(const char *, ...);
typedef int (**Table)(int);
static int twice(int x) { return 2 * x; }
static int next(int x) { return x + 1; }
static int (*globals[3])(int) = {twice, next, 0};
static int (**cursor)(int) = globals;
static int (***outer)(int) = &cursor;
static int (**none)(int);
struct Holder { int (**slots)(int); int (*pair[2])(int); };
static int (**pick(struct Holder *h))(int) { return h->slots + 1; }
static int walk(int (**p)(int), int (***q)(int)) {
    int total = 0;
    while (*p) total = total * 10 + (*p++)(3);
    return total + (**q)(7) + (*q)[1](8);
}
int main(void) {
    int (**t)(int) = globals;
    Table alias = t + 1;
    struct Holder h = {globals, {next, twice}};
    static int (**kept)(int) = globals;
    printf("%d %d %d %d %d %d ", t[0](4), (*t[1])(4), alias[0](9), (*alias)(10), (*pick(&h))(20), h.pair[1](6));
    printf("%d %d %d %d ", walk(globals, &cursor), (**outer)(5), none == 0, (*kept)(1));
    printf("%d %d\n", (int)(sizeof(t) + sizeof(*t) + (t + 2 - t)), ((int (**)(int))(void *)globals)[1](41));
    return 0;
}
""", "8 5 10 11 21 12 87 10 1 2 18 42\n"),
    "typedefs-of-deeper-pointers": (r"""
int printf(const char *, ...);
typedef int **IPP; typedef int (*Row)[3]; typedef double ***DPPP; typedef int (**Rows)[3];
typedef const char *const *Names; typedef void **Any;
int main(void) {
    int a = 5, *p = &a; IPP q = &p, *deep = &q; int m[2][3] = {{1, 2, 3}, {4, 5, 6}}; Row r = m; Rows rr = &r;
    double d = 2.5, *dp = &d, **dpp = &dp; DPPP x = &dpp;
    static const char *const names[] = {"x", "yz"}; Names n = names; void *v[2] = {&a, m}; Any y = v;
    printf("%d %d %d %.1f %d %d %s ", **q, r[1][2], (*(r + 1))[0], ***x, (int)sizeof(*r), (*rr)[1][1], n[1]);
    printf("%d %d %d\n", *(int *)y[0], ((Row)y[1])[1][0], ***deep);
    return 0;
}
""", "5 6 4 2.5 12 5 yz 5 4 5\n"),
    "file-scope-cast-initializers": (r"""
int printf(const char *, ...);
typedef int (*Fp)(int);
int seven(int x) { return x + 7; }
Fp a = (Fp)0, b = (Fp)(void *)0, d = 0, table[2] = {(Fp)0, (Fp)0};
int (*c)(int) = (int (*)(int))0;
struct S { Fp f; } s = {(Fp)0};
int (*e)(int) = (int (*)(int))seven;
int (*f)(int) = (Fp)(void *)seven;
void (*h)(void) = (void (*)(void))seven;
int main(void) {
    int nulls = (a == 0) + (b == 0) + (c == 0) + (d == 0) + (table[1] == 0) + (s.f == 0);
    printf("%d %d %d %d\n", nulls, e(1), f(2), ((Fp)h)(3));
    return 0;
}
""", "6 8 9 10\n"),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_nested_function_pointer_declarators(name):
    program, expected = PROGRAMS[name]
    assert _run(program) == expected
