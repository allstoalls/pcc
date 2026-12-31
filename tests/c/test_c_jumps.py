"""goto past declarations and into blocks, loops and switch bodies.

C11 6.8.6.1 allows a jump into any block that does not enter the scope of a
variably modified type. A declaration that the jump passes is still in scope
at the label, and its initializer is not evaluated. The expected values are
the ones Clang and GCC produce.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PROGRAMS = {
    "declaration-hides-outer-name": (
        "int x=5; int f(void){goto l; int x; l: x=1; return x;}\n"
        "int run(void){int a=f(); return a*10+x;}", 15),
    "into-while": (
        "int f(int n){int s=0; goto in; while(n>0){s+=100; in: s++; n--;} return s;}\n"
        "int run(void){return f(2);}", 102),
    "into-if": (
        "int f(int n){int s=0; goto in; if(n>50){s=9; in: s+=2;} return s;}\n"
        "int run(void){return f(2);}", 2),
    "into-for": (
        "int f(int n){int s=0,i=0; goto in; for(i=5;i<7;i++){s+=10; in: s++;} return s;}\n"
        "int run(void){return f(2);}", 67),
    "into-do": (
        "int f(int n){int s=0; goto in; do{s+=10; in: s++;}while(--n); return s;}\n"
        "int run(void){return f(3);}", 23),
    "backward": (
        "int f(int n){int s=0; again: s+=n; if(--n) goto again; return s;}\n"
        "int run(void){return f(4);}", 10),
    "out-of-loops": (
        "int f(int n){for(int i=0;i<9;i++)for(int j=0;j<9;j++)if(i*j==n)goto done; return 99; done: return 7;}\n"
        "int run(void){return f(12);}", 7),
    "into-block": (
        "int f(int n){goto in; {int y; in: y=n; return y+1;}}\n"
        "int run(void){return f(12);}", 13),
    "into-block-hiding-a-name": (
        "int f(int n){int y=3; goto in; {int y; in: y=n; n=y+1;} return n+y;}\n"
        "int run(void){return f(12);}", 16),
    "into-else": (
        "int f(int n){if(n>3) goto e; if(n){return 1;} else {e: return 2;}}\n"
        "int run(void){return f(12)*10+f(1);}", 21),
    "into-unbraced-else": (
        "int f(int n){goto e; if(n){return 1;} else e: n+=2; return n;}\n"
        "int run(void){return f(12);}", 14),
    "into-switch": (
        "int f(int n){goto e; switch(n){case 1: return 1; e: return 5; default: return 6;}}\n"
        "int run(void){return f(12);}", 5),
    "unreachable-loop": (
        "int f(int n){return n; l: n=5; goto l;}\n"
        "int run(void){return f(12);}", 12),
    "fall-through-labels": (
        "int f(int n){if(n<3) goto a; n+=100; a: n++; b: n++; return n;}\n"
        "int run(void){return f(1)*10+(f(5)-100);}", 37),
    "into-nested-blocks": (
        "int f(int n){goto in; {{int y; y=5; in: n++;} n++;} return n;}\n"
        "int run(void){return f(12);}", 14),
    "past-array": (
        "int f(int n){goto in; int a[4]; in: a[2]=n; return a[2];}\n"
        "int run(void){return f(12);}", 12),
    "past-static": (
        "int f(int n){goto in; static int k=40; in: k+=n; return k;}\n"
        "int run(void){f(1);return f(1);}", 42),
    "inside-statement-expression": (
        "int f(int n){int r=({int q=n; if(n>3)goto a; q+=9; a: q++; q;}); return r;}\n"
        "int run(void){return f(12)*10+f(1);}", 141),
    "switch-into-loop": (
        "int f(int n){int s=0; switch(n%4){case 0: do{s+=1; case 3: s+=2; case 2: s+=3; "
        "case 1: s+=4;}while((n-=4)>0);} return s;}\n"
        "int run(void){return f(7);}", 19),
    "between-cases": (
        "int f(int n){switch(n){case 1: return 1; {int z; l: z=n; return z+3;} case 2: goto l; "
        "default: goto m; while(n){m: n-=3; if(n<0) break;} return n+50;} return n+90;}\n"
        "int run(void){return f(2)+f(1)+f(7);}", 54),
    "past-declaration-in-switch": (
        "int f(int n){switch(n){case 1: n=5; goto e; case 2: return 2; int q; e: q=n; return q*2; "
        "case 3: return 3;} return 0;}\n"
        "int run(void){return f(1)*10+f(2)+f(3);}", 105),
    "past-initializer": (
        "int f(int n){goto in; int y=7; y=8; in: if(n){y=n;} return y;}\n"
        "int run(void){return f(5);}", 5),
    "past-typedef": (
        "typedef long T; int f(int n){goto in; typedef char T; in: return sizeof(T);}\n"
        "int run(void){return f(5);}", 1),
    "past-structure": (
        "int f(int n){goto in; struct P{char a,b,c;} p; in: p.b=n; return p.b+sizeof(struct P);}\n"
        "int run(void){return f(5);}", 8),
    "past-enumeration": (
        "int f(int n){goto in; enum{Q=9}; in: return Q;}\n"
        "int run(void){return f(5);}", 9),
    "block-after-continue": (
        "int f(int n){int s=0; for(;;){ if(s>5) goto o; int k; k=s; s=k+2; continue; { int z=3; w: s+=z; } "
        "} o: return s;}\n"
        "int run(void){return f(5);}", 6),
    "inner-block-label": (
        "int f(int n){if(n){goto x; int w=1; {x: w=n; return w;}} return 3;}\n"
        "int run(void){return f(5)*10+f(0);}", 53),
    "past-prototype": (
        "int f(int n){goto in; int g(int); in: return g(n);} int g(int a){return a+1;}\n"
        "int run(void){return f(5);}", 6),
    "past-floating": (
        "double f(int n){goto in; double d=1.5; in: d=n/2.0; return d;}\n"
        "int run(void){return (int)(f(5)*10);}", 25),
}

# C11 6.8.4.2: The labels of a switch are labels of its body, wherever they are.
PROGRAMS["statements-before-the-first-case"] = ("""
enum { A = 1, B, C, D };
static int trail;
static int parse(const char *p, int limit) {
  int stack[16], depth = 0, r = 0;
  goto whole;
  for (; limit > 0 && depth > 0; --limit) {
    switch (stack[--depth]) {
      int kept;
      trail += 1000;
      whole:
        kept = r + 5;
        r = r * 3 + kept;
        if (*p == 0) return r;
        stack[depth++] = B;
        goto item;
        case B: r = r * 3 + 2;
      switch (*p) { case 'a': case 'b': return r * 2; }
      return r;
      item:
        if (*p == 'x') { ++p; do { if (depth == 16) return 1; stack[depth++] = A; goto item; case A: {} } while (0); r += 1; continue; }
        ++p; continue;
    }
  }
  return r;
}
static int only(int n) {
  goto inside;
  switch (n) { inside: n += 3; }
  switch (n) { int k; again: k = n * 2; return k; default: if (n < 100) { n += 50; goto again; } }
  return -1;
}
int run(void) { return (parse("aabxa", 20) * 7 + parse("b", 1) + parse("", 3) + parse("xxxb", 9) + only(2) + only(200) + trail) & 1023; }
""", 383)
PROGRAMS["case-labels-inside-other-statements"] = ("""
static int duff(int n) { int r = 0, k = (n + 3) / 4; switch (n % 4) { case 0: do { r += 1; case 3: r += 10; case 2: r += 100; case 1: r += 1000; } while (--k > 0); } return r; }
static int nested(int a, int b) {
  switch (a) {
    if (b) { case 1: b += 1; } else { case 2: b += 2; default: b += 4; }
    b *= 2; break;
    case 3: switch (b) { case 0: return 50; case 1: break; default: return 60; } return 70;
    case 4: { int q = b; while (q-- > 0) { b += 3; if (q == 1) break; } }
    /* fall */
    case 5: { b += 7; case 6: b += 9; break; }
  }
  return b;
}
static int scoped(int a) { switch (a) { case 1: return 1; int k; typedef int I; case 2: k = a * 3; { I m = k + 1; return m; } case 3: ; int z = 5; case 4: z = a; return z * 2; } return 0; }
static int single(int a) { switch (a) case 3: return 9; switch (a) default: a += 2; switch (a) { } switch (a) { a = 100; } switch (a); return a; }
static int loops(int n) { int r = 0; for (int i = 0; i < n; i++) { switch (i & 3) { case 0: continue; case 1: r += i; break; default: if (i > 9) goto out; r += 2; } r *= 2; } out: return r; }
static int jumps(int n) { switch (n) { case 1: again: n += 5; case 7: if (n < 20) goto again; return n; case 2: { goto inner; } case 3: while (n) { inner: n--; if (n == 1) return 77; } } return n; }
int run(void) {
  int total = 0;
  for (int i = 0; i < 9; i++) {
    int found[] = {duff(i + 1), nested(i, 0), nested(i, 1), nested(i, 3), scoped(i), single(i), loops(i * 3), jumps(i)};
    for (int k = 0; k < 8; k++) total = (total * 7 + found[k]) % 1000003;
  }
  return total;
}
""", 150250)


@pytest.mark.parametrize("name", PROGRAMS)
def test_jumps_keep_declarations_and_labels(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c("int printf(const char *, ...);\n" + program
                                     + '\nint main(void) { printf("%d\\n", run()); return 0; }\n')
    assert (result.returncode, result.stdout) == (0, str(expected) + "\n"), result.stderr
