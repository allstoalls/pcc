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


@pytest.mark.parametrize("name", PROGRAMS)
def test_jumps_keep_declarations_and_labels(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c("int printf(const char *, ...);\n" + program
                                     + '\nint main(void) { printf("%d\\n", run()); return 0; }\n')
    assert (result.returncode, result.stdout) == (0, str(expected) + "\n"), result.stderr
