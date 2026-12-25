"""Stores and loads that the block-local memory optimization must keep.

The optimization reuses stored values and drops overwritten stores. A read of
the whole aggregate, and a volatile, atomic or global access through another
name, has to see and to invalidate them. The expected values are the ones
Clang produces.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PROGRAMS = {
    "struct-copy": (
        'struct s{int a;};\n'
        'int h(int n){struct s v={1};struct s x=v;v.a+=n;return x.a*10+v.a;}\n'
        'int main(void){printf("%d\\n",h(2));return 0;}',
        '13\n'),
    "struct-copy2": (
        'struct s{int a,b;};\n'
        'int h(int n){struct s v={1,4};struct s x=v;v.a+=n;v.b=n;return x.a*1000+x.b*100+v.a*10+v.b;}\n'
        'int main(void){printf("%d\\n",h(2));return 0;}',
        '1432\n'),
    "struct-array": (
        'struct s{char a[3];};\n'
        'int h(int n){struct s v={{1,2,3}};struct s x=v;v.a[0]=n;\n'
        '    return x.a[0]*1000+x.a[2]*100+v.a[0]*10+v.a[1];}\n'
        'int main(void){printf("%d\\n",h(9));return 0;}',
        '1392\n'),
    "struct-return": (
        'struct s{int a;};\n'
        'struct s h(int n){struct s v={1},r;r=v;v.a=n;r.a+=v.a*10;return r;}\nint main(void){\n'
        '    printf("%d\\n",h(9).a);return 0;}',
        '91\n'),
    "union-pun": (
        'union u{int i;float f;unsigned char b[4];};\n'
        'int h(void){union u v;v.f=1.5f;int k=v.i;v.f=2.0f;union u w=v;v.f=0;\n'
        '    return (k>>16)+(w.i>>16)+v.b[0];}\n'
        'int main(void){printf("%d\\n",h());return 0;}',
        '32704\n'),
    "global-alias": (
        'int g;\n'
        'int f(int*p){*p=1;g=2;return *p;}\n'
        'int main(void){printf("%d\\n",f(&g));return 0;}',
        '2\n'),
    "global-alias2": (
        'int g;\n'
        'int f(int*p){int a=*p;g=7;return a*10+*p;}\n'
        'int main(void){printf("%d\\n",f(&g));return 0;}',
        '7\n'),
    "global-alias3": (
        'int g[3];\n'
        'int f(int*p){*p=1;g[0]=5;*p+=1;return *p;}\n'
        'int main(void){printf("%d\\n",f(g));return 0;}',
        '6\n'),
    "volatile-alias": (
        'int f(void){int x=1;volatile int*p=&x;x=2;*p=5;return x;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '5\n'),
    "volatile-read": (
        'int f(void){int x=1;volatile int*p=&x;x=2;int a=*p;x=3;return a*10+x;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '23\n'),
    "atomic-alias": (
        'int f(void){int x=1;x=2;__atomic_store_n(&x,9,5);int a=x;__atomic_fetch_add(&x,3,5);\n'
        '    return a*100+x;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '912\n'),
    "atomic-read": (
        'int f(void){int x=2;int a=__atomic_load_n(&x,5);x=3;int b=__atomic_exchange_n(&x,8,5);x+=1;\n'
        '    return a*100+b*10+x;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '239\n'),
    "sync-cas": (
        'int f(void){int x=2;int ok=__sync_bool_compare_and_swap(&x,2,7);int y=x;x=1;\n'
        '    return ok*100+y*10+x;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '171\n'),
    "struct-ptr": (
        'struct s{int a,b;};\n'
        'int f(struct s*p,struct s*q){p->a=1;*q=(struct s){5,6};return p->a*10+p->b;}\n'
        'int main(void){struct s v={0,0};printf("%d\\n",f(&v,&v));return 0;}',
        '56\n'),
    "struct-ptr2": (
        'struct s{int a,b;};\n'
        'int f(struct s*p,struct s*q){int a=p->a;*q=(struct s){5,6};p->a+=a;return p->a*10+p->b;}\n'
        'int main(void){struct s v={1,0};printf("%d\\n",f(&v,&v));return 0;}',
        '66\n'),
    "struct-ptr-read": (
        'struct s{int a,b;};\n'
        'int f(struct s*p){struct s c;p->a=1;c=*p;p->a=2;return c.a*10+p->a;}\n'
        'int main(void){struct s v={9,0};printf("%d\\n",f(&v));return 0;}',
        '12\n'),
    "one-ptr-read": (
        'struct s{int a;};\n'
        'int f(struct s*p){struct s c;p->a=1;c=*p;p->a=2;return c.a*10+p->a;}\n'
        'int main(void){struct s v={9};printf("%d\\n",f(&v));return 0;}',
        '12\n'),
    "ptr-reload": (
        'int f(int**pp,int*q){**pp=1;*pp=q;**pp=2;return **pp;}\n'
        'int main(void){int a=0,b=0;int*p=&a;int r=f(&p,&b);printf("%d %d %d\\n",r,a,b);return 0;}',
        '2 1 2\n'),
    "nested": (
        'struct i{int a;};\n'
        'struct o{struct i i;int z;};\n'
        'int f(int n){struct o v={{1},2};struct i c=v.i;v.i.a=n;return c.a*10+v.i.a+v.z*100;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '213\n'),
    "double-struct": (
        'struct s{double d;};\n'
        'int f(double n){struct s v={1.5};struct s x=v;v.d+=n;return (int)(x.d*100+v.d);}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '154\n'),
    "ptr-struct": (
        'struct s{char*p;};\n'
        'int f(char*q){struct s v={q};struct s x=v;v.p++;return *x.p*1000+*v.p;}\n'
        'int main(void){printf("%d\\n",f("AB"));return 0;}',
        '65066\n'),
    "bitfield": (
        'struct s{unsigned a:3,b:5;};\n'
        'int f(int n){struct s v={1,9};struct s x=v;v.a=n;return x.a*100+x.b*10+v.a;}\n'
        'int main(void){printf("%d\\n",f(6));return 0;}',
        '196\n'),
    "array-zero": (
        'int f(int n){int a[4];a[0]=7;int b=a[0];__builtin_memset(a,0,sizeof a);a[0]+=n;return b*10+a[0];\n'
        '    }\n'
        'int main(void){printf("%d\\n",f(6));return 0;}',
        '76\n'),
    "swap": (
        'struct s{int a;};\n'
        'int f(void){struct s x={1},y={2},t=x;x=y;y=t;return x.a*10+y.a;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '21\n'),
    "wide-array": (
        'struct s{long a[40];};\n'
        'long f(int n){struct s v={{1}};struct s x=v;v.a[0]=n;return x.a[0]*10+v.a[0];}\n'
        'int main(void){printf("%ld\\n",f(6));return 0;}',
        '16\n'),
    # The merge block of the outer conditional comes before the block that defines its second value.
    "value-of-a-later-block": (
        'static int pool[8];\n'
        'static int*take(unsigned long n){return n==5?pool:0;}\n'
        'int main(void){unsigned long n=5;int v=1;for(int i=0;i<2;i++){\n'
        '    int*p=i?&v:({int*kept=take(n>100?100:n);int*first=kept+2;first;});*p+=20+i;}\n'
        '    printf("%d %d\\n",pool[2],v);return 0;}',
        '20 22\n'),
    "good": (
        'int f(int n){int a=n,b;b=a;a=3;b+=a;return b*10+a;}\n'
        'int main(void){printf("%d\\n",f(6));return 0;}',
        '93\n'),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_memory_accesses_keep_their_order(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c("int printf(const char *, ...);\n" + program + "\n")
    assert (result.returncode, result.stdout) == (0, expected), result.stderr
