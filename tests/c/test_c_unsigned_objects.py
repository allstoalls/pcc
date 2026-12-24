"""Unsigned objects reached through typedefs, results, arrays and assignments.

IR types have no signedness, so the C type of each read decides whether a
narrow value is zero-extended. The expected values are the ones Clang produces.
"""
import platform
import sys

import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PRELUDE = (
    "int printf(const char *, ...);\n"
    "typedef unsigned char UC;typedef unsigned short US;typedef unsigned char*B;\n"
    "typedef const unsigned char*CB;typedef US*H;typedef B*BB;\n"
    "unsigned char d[4]={250,200,3,255};unsigned short e[3]={65000,2,40000};unsigned u[2]={4000000000u,1};\n"
)

READS = {
    "typedef-deref": (
        'int main(void){B b=d;printf("%d %d\\n",*b,*b>>1);return 0;}',
        '250 125\n'),
    "typedef-index": (
        'int main(void){B b=d;printf("%d %d\\n",b[1],b[3]/2);return 0;}',
        '200 127\n'),
    "typedef-cdecl": (
        'int main(void){CB b=d;printf("%d %d %d\\n",*b,b[1],*(b+3));return 0;}',
        '250 200 255\n'),
    "typedef-short": (
        'int main(void){H h=e;printf("%d %d %d\\n",*h,h[2],*(h+2)%7);return 0;}',
        '65000 40000 2\n'),
    "typedef-ptrptr": (
        'int main(void){B b=d;BB q=&b;printf("%d %d %d\\n",**q,*q[0],(*q)[1]);return 0;}',
        '250 250 200\n'),
    "typedef-array-of": (
        'int main(void){B a[2]={d,d+1};printf("%d %d %d\\n",*a[0],*a[1],a[1][2]);return 0;}',
        '250 200 255\n'),
    "call-deref": (
        'unsigned char*g(void){return d;}\n'
        'int main(void){printf("%d %d\\n",*g(),*g()/3);return 0;}',
        '250 83\n'),
    "call-index": (
        'unsigned char*g(void){return d;}\n'
        'int main(void){printf("%d %d\\n",g()[1],g()[3]);return 0;}',
        '200 255\n'),
    "call-td": (
        'B g(void){return d;}\n'
        'int main(void){printf("%d %d %d\\n",*g(),g()[1],*(g()+3));return 0;}',
        '250 200 255\n'),
    "call-short": (
        'US*g(void){return e;}\n'
        'int main(void){printf("%d %d\\n",*g(),g()[2]);return 0;}',
        '65000 40000\n'),
    "call-ptrptr": (
        'B gb=d;B*g(void){return &gb;}\n'
        'int main(void){printf("%d %d\\n",**g(),*g()[0]);return 0;}',
        '250 250\n'),
    "fp-call": (
        'unsigned char*g(void){return d;}typedef unsigned char*(*F)(void);\n'
        'int main(void){F f=g;printf("%d %d %d\\n",*f(),f()[1],*(*f)());return 0;}',
        '250 200 250\n'),
    "fp-call-td": (
        'B g(void){return d;}typedef B(*F)(void);\n'
        'int main(void){F f=g;printf("%d %d\\n",*f(),f()[1]);return 0;}',
        '250 200\n'),
    "call-arrow": (
        'struct s{unsigned char c;B p;}v={251,d};struct s*g(void){return &v;}\n'
        'int main(void){printf("%d %d %d\\n",g()->c,g()->p[1],*g()->p);return 0;}',
        '251 200 250\n'),
    "call-member": (
        'struct s{unsigned char c;B p;}v={251,d};struct s g(void){return v;}\n'
        'int main(void){printf("%d %d %d\\n",g().c,g().p[1],*g().p);return 0;}',
        '251 200 250\n'),
    "member-arr": (
        'typedef unsigned char A4[4];struct s{int z;A4 a;}v={1,{250,199,3,4}};\n'
        'int main(void){printf("%d %d %d\\n",v.a[0],*v.a,(&v)->a[1]);return 0;}',
        '250 250 199\n'),
    "member-arr2": (
        'typedef unsigned char A2[2];struct s{int z;A2 a[2];}v={1,{{250,199},{201,4}}};\n'
        'int main(void){printf("%d %d\\n",v.a[1][0],*v.a[0]);return 0;}',
        '201 250\n'),
    "member-ptr": (
        'struct s{B b;}v={d};\n'
        'int main(void){printf("%d %d %d\\n",v.b[0],*v.b,*(&v)->b);return 0;}',
        '250 250 250\n'),
    "ptr-to-array": (
        'unsigned char(*g(void))[4]{return &d;}\n'
        'int main(void){printf("%d %d\\n",(*g())[1],(*g())[0]/2);return 0;}',
        '200 125\n'),
    "ptr-to-array-td": (
        'typedef unsigned char A4[4];A4*g(void){return &d;}\n'
        'int main(void){printf("%d %d %d\\n",(*g())[1],*(*g()),g()[0][3]);return 0;}',
        '200 250 255\n'),
    "ptr-to-array-var": (
        'typedef unsigned char A4[4];\n'
        'int main(void){A4*p=&d;unsigned char(*q)[4]=&d;printf("%d %d %d %d\\n",(*p)[1],p[0][3],(*q)[0],'
        '**q);return 0;}',
        '200 255 250 250\n'),
    "unsigned-int": (
        'typedef unsigned*U;\n'
        'int main(void){U p=u;printf("%d %d %u\\n",*p>5,*p/2>0,*p/2);return 0;}',
        '1 1 2000000000\n'),
    "unsigned-wide": (
        'typedef unsigned*U;\n'
        'int main(void){U p=u;long long x=*p;long long y=p[0];printf("%lld %lld\\n",x,y);return 0;}',
        '4000000000 4000000000\n'),
    "unsigned-call": (
        'unsigned*g(void){return u;}\n'
        'int main(void){long long x=*g();double q=*g();printf("%lld %.0f %d\\n",x,q,*g()>5);return 0;}',
        '4000000000 4000000000 1\n'),
    "cast-td": (
        'int main(void){void*v=d;printf("%d %d %d\\n",*(B)v,((B)v)[1],*(UC*)v);return 0;}',
        '250 200 250\n'),
    "incr": (
        'int main(void){B b=d;int x=*b++;int y=*++b;printf("%d %d %d\\n",x,y,*--b);return 0;}',
        '250 3 200\n'),
    "incr-call": (
        'B g(int i){return d+i;}\n'
        'int main(void){int n=0;while(*g(n)&&n<3)n++;printf("%d %d\\n",n,(*g(0))++);return 0;}',
        '3 250\n'),
    "compare": (
        'B g(void){return d;}\n'
        'int main(void){B b=d;printf("%d %d %d\\n",*b==250,*g()==250,*b>*g());return 0;}',
        '1 1 0\n'),
    "ternary": (
        'B g(void){return d;}\n'
        'int main(void){B b=d;printf("%d %d %d\\n",*(b?b:g()),*(1?g():b),(1?b:g())[1]);return 0;}',
        '250 250 200\n'),
    "comma": (
        'B g(void){return d;}\n'
        'int main(void){B b=d;printf("%d %d\\n",*(0,b),*(0,g()));return 0;}',
        '250 250\n'),
    "stmt-expr": (
        'B g(void){return d;}\n'
        'int main(void){B b=d;printf("%d %d\\n",*({b;}),({g();})[1]);return 0;}',
        '250 200\n'),
    "static-local": (
        'typedef unsigned char B4[2];\n'
        'int main(void){static unsigned char b[2]={250,200},one=251;static B p[2];static B4 m[2]={{1,2},{3,248}};\n'
        'p[1]=b;one++;printf("%d %d %d %d %d\\n",b[0],one,p[1][1],*p[1],m[1][1]);return 0;}',
        '250 252 200 250 248\n'),
    "static-local-wide": (
        'unsigned g(void){return 4000000001u;}\n'
        'int main(void){static unsigned v=4000000000u;static unsigned(*f)(void)=g;static unsigned short h=65000;\n'
        'long long x=v,y=f();h++;printf("%lld %lld %d %d %d\\n",x,y,h,h/2,v>5);return 0;}',
        '4000000000 4000000001 65001 32500 1\n'),
    "signed-stay": (
        'signed char s[2]={-5,7};typedef signed char*SB;SB g(void){return s;}\n'
        'int main(void){SB b=s;printf("%d %d %d %d\\n",*b,b[1],*g(),g()[1]);return 0;}',
        '-5 7 -5 7\n'),
    "plain-char": (
        'char s[2]={-5,7};typedef char*CB2;CB2 g(void){return s;}\n'
        'int main(void){CB2 b=s;printf("%d %d %d\\n",*b,b[1],*g());return 0;}',
        # char is unsigned on Linux arm64.
        '251 7 251\n' if sys.platform == "linux" and platform.machine() == "aarch64" else '-5 7 -5\n'),
    "bool-ptr": (
        '_Bool x[2]={1,0};typedef _Bool*BP;BP g(void){return x;}\n'
        'int main(void){BP b=x;printf("%d %d %d\\n",*b,b[1],*g()+1);return 0;}',
        '1 0 2\n'),
    "param-td": (
        'typedef unsigned char A4[4];int f(A4 a,A4*b){return a[0]*1000+(*b)[1];}\n'
        'int main(void){printf("%d\\n",f(d,&d));return 0;}',
        '250200\n'),
    "param-arr": (
        'int f(UC a[],US b[3]){return a[0]+b[0]+*b;}\n'
        'int main(void){printf("%d\\n",f(d,e));return 0;}',
        '130250\n'),
    "nested-td": (
        'typedef B B2;typedef B2*P2;B2 b0=d;\n'
        'int main(void){P2 p=&b0;printf("%d %d\\n",**p,p[0][1]);return 0;}',
        '250 200\n'),
    "fn-table": (
        'B g(void){return d;}B(*t[1])(void)={g};\n'
        'int main(void){printf("%d %d\\n",*t[0](),(*t[0])()[1]);return 0;}',
        '250 200\n'),
    "returns-fp": (
        'B g(void){return d;}B(*h(void))(void){return g;}\n'
        'int main(void){printf("%d %d\\n",*h()(),h()()[1]);return 0;}',
        '250 200\n'),
    "va": (
        '#include <stdarg.h>\n'
        'int f(int n,...){va_list a;va_start(a,n);int r=*va_arg(a,unsigned char*);va_end(a);return r;}\n'
        'int main(void){printf("%d\\n",f(1,d));return 0;}',
        '250\n'),
    "union-m": (
        'typedef unsigned char A4[4];union x{unsigned i;A4 b;};\n'
        'int main(void){union x v;v.i=0xFFFEFDFC;printf("%d %d\\n",v.b[0],*v.b);return 0;}',
        '252 252\n'),
    "addr-deref": (
        'int main(void){UC x=250;printf("%d %d\\n",*&x,*&d[1]);return 0;}',
        '250 200\n'),
    "longlong": (
        'unsigned long x=~0ul;typedef unsigned long*P;P g(void){return &x;}\n'
        'int main(void){P p=&x;printf("%d %d\\n",*p>5,(int)(*g()>>60));return 0;}',
        '1 15\n'),
    "plain-add": (
        'int main(void){UC*b=d;unsigned char*q=d+1;printf("%d %d %d %d\\n",*(b+3),*(3+q-1),*(q-1),*(d+3));'
        'return 0;}',
        '255 255 250 255\n'),
    "plain-inc": (
        'int main(void){unsigned char*q=d;int a=*++q;int b=*(q+=2);int e=*(q-=3);q++;'
        'printf("%d %d %d %d\\n",a,b,e,*q--);return 0;}',
        '200 255 250 200\n'),
    "shadow-td": (
        'int main(void){{typedef signed char UC;B b=d;UC*z=(UC*)d;printf("%d %d\\n",*b,*z);}{'
        'typedef signed char*B;B b=(B)d;printf("%d\\n",*b);}B b=d;printf("%d\\n",*b);return 0;}',
        '250 -6\n-6\n250\n'),
    "fn-td": (
        'typedef B F(void);F g;B g(void){return d;}\n'
        'int main(void){F*p=g;printf("%d %d\\n",*g(),*p());return 0;}',
        '250 250\n'),
    "static-fn": (
        'static B g(void);static B g(void){static unsigned char z[2]={251,252};return z;}\n'
        'int main(void){printf("%d %d\\n",*g(),g()[1]);return 0;}',
        '251 252\n'),
    "ext-var": (
        'B xb=d;unsigned char xa[2]={254};\n'
        'int main(void){extern B xb;extern unsigned char xa[];printf("%d %d\\n",*xb,xa[0]);return 0;}',
        '250 254\n'),
    "ptr-sub": (
        'int main(void){B b=d+3;printf("%d %d\\n",*(b-1-2),b[-2]);return 0;}',
        '250 200\n'),
    "while-copy": (
        'int main(void){B p=d;int s=0,n=0;while(n<4){s=s*3+*p++;n++;}printf("%d\\n",s);return 0;}',
        '8814\n'),
    "struct-walk": (
        'struct s{unsigned char c;}v[2]={{250},{251}};\n'
        'int main(void){struct s*p=v;p++;printf("%d %d\\n",p->c,(p-1)->c);return 0;}',
        '251 250\n'),
    "int-typedef-member": (
        'struct s{US w;US h[2];}v={65000,{65001,65002}};\n'
        'int main(void){struct s*p=&v;printf("%d %d %d\\n",p->w>>1,p->h[1],*p->h);return 0;}',
        '32500 65002 65001\n'),
    "literal-index": (
        'int main(void){printf("%d %d\\n",(UC)"\\xff"[0],((B)"\\xfe")[0]);return 0;}',
        '255 254\n'),
    "va-scalar": (
        '#include <stdarg.h>\n'
        'int f(int n,...){va_list a;va_start(a,n);int r=va_arg(a,unsigned)>5;r=r*2+(va_arg(a,'
        'unsigned)/2>0);B b=va_arg(a,B);r=r*1000+*b;r=r*2+(va_arg(a,unsigned long)>>1>0);va_end(a);'
        'return r;}\n'
        'int main(void){printf("%d\\n",f(1,4000000000u,4000000000u,d,~0ul));return 0;}',
        '6501\n'),
}

ARRAYS = {
    "global-typedef-arr": (
        'typedef unsigned char A4[4];A4 ga={250,199,3,4};A4 m[2]={{1},{2,222}};\n'
        'int main(void){printf("%d %d %d\\n",ga[0],*ga,m[1][1]);return 0;}',
        '250 250 222\n'),
    "local-typedef-arr": (
        'typedef unsigned char A4[4];\n'
        'int main(void){A4 a={250,199,3,4};printf("%d %d %d %d\\n",a[0],a[1],a[2],a[3]);return 0;}',
        '250 199 3 4\n'),
    "local-typedef-int": (
        'typedef int A[3];\n'
        'int main(void){A a={1,2,3};A b[2]={{4},{5,6}};printf("%d %d %d %d %d %d\\n",a[0],a[2],b[0][0],'
        'b[1][1],b[0][2],(int)sizeof b);return 0;}',
        '1 3 4 6 0 24\n'),
    "local-typedef-str": (
        'typedef char S[8];typedef char U[];\n'
        'int main(void){S s="hi";U t="yo";printf("%s %d %s %d\\n",s,(int)sizeof s,t,(int)sizeof t);'
        'return 0;}',
        'hi 8 yo 3\n'),
    "local-typedef-open": (
        'typedef int A[];\n'
        'int main(void){A a={7,8,9};A b={1};printf("%d %d %d %d\\n",a[2],(int)sizeof a,b[0],'
        '(int)sizeof b);return 0;}',
        '9 12 1 4\n'),
    "local-typedef-desig": (
        'typedef int A[3];\n'
        'int main(void){A a={[2]=9,[0]=4};printf("%d %d %d\\n",a[0],a[1],a[2]);return 0;}',
        '4 0 9\n'),
    "local-typedef-struct": (
        'struct p{int x,y;};typedef struct p A[2];\n'
        'int main(void){A a={{1,2},{3,4}};printf("%d %d\\n",a[1].x,a[1].y);return 0;}',
        '3 4\n'),
    "local-typedef-td": (
        'typedef int A[2];typedef A C[2];\n'
        'int main(void){C a={{1,2},{3,4}};printf("%d %d %d\\n",a[1][0],a[0][1],(int)sizeof a);return 0;}',
        '3 2 16\n'),
    "local-typedef-static": (
        'typedef int A[3];\n'
        'int main(void){static A a={1,2,3};a[1]++;printf("%d %d\\n",a[1],a[2]);return 0;}',
        '3 3\n'),
    "local-typedef-const": (
        'typedef int A[3];\n'
        'int main(void){const A a={1,2,3};printf("%d %d\\n",a[1],a[2]);return 0;}',
        '2 3\n'),
    "local-typedef-ptrs": (
        'typedef unsigned char*A[2];\n'
        'int main(void){A a={d,d+1};printf("%d %d\\n",*a[1],a[0][3]);return 0;}',
        '200 255\n'),
    "local-typedef-vals": (
        'typedef int A[3];\n'
        'int main(void){int n=4;A a={n,n*2};A z={0};printf("%d %d %d\\n",a[0],a[1],a[2]+z[2]);return 0;}',
        '4 8 0\n'),
    "compound-td": (
        'typedef int A[3];\n'
        'int main(void){int*p=(A){4,5,6};printf("%d %d\\n",p[1],(int)sizeof(A));return 0;}',
        '5 12\n'),
    "array-param-2d": (
        'unsigned char m[2][2]={{1,2},{3,244}};int f(unsigned char(*p)[2]){'
        'return p[1][1]+*p[1]+(*(p+1))[1];}\n'
        'int main(void){printf("%d\\n",f(m));return 0;}',
        '491\n'),
    "global-open": (
        'typedef int A[];A ga={1,2,3};typedef int T[][2];T gb={{1,2},{3,4}};\n'
        'int main(void){printf("%d %d %d\\n",ga[2],(int)sizeof ga,gb[0][1]);return 0;}',
        '3 12 2\n'),
    "local-open2": (
        'typedef int T[][2];\n'
        'int main(void){T a={{1,2},{3,4}};T b={5,6,7};printf("%d %d %d %d\\n",a[1][0],(int)sizeof a,'
        'b[1][0],(int)sizeof b);return 0;}',
        '3 16 7 16\n'),
    "array-fn-result": (
        'typedef unsigned char A4[4];A4*g(void){return &d;}\n'
        'int main(void){printf("%d %d\\n",sizeof(*g())==4,(*g())[3]);return 0;}',
        '1 255\n'),
    "array-ptr-walk": (
        'unsigned char m[2][2]={{1,2},{203,244}};\n'
        'int main(void){unsigned char(*p)[2]=m;p++;printf("%d %d %d %d\\n",**p,(*p)[1],*(*p+1),'
        '(int)(p-m));return 0;}',
        '203 244 244 1\n'),
    "array-ptr-vla": (
        'unsigned char m[2][2]={{1,2},{203,244}};int f(int n,unsigned char(*p)[2]){'
        'return p[1][0]+*(*(p+1)+1)+sizeof*p;}\n'
        'int main(void){printf("%d\\n",f(2,m));return 0;}',
        '449\n'),
    "array-3d": (
        'short t[2][2][2]={{{1,2},{3,4}},{{5,6},{7,8}}};\n'
        'int main(void){printf("%d %d %d\\n",***t,**t[1],*t[1][1]);return 0;}',
        '1 5 7\n'),
    "array-row-sizeof": (
        'short t[2][3][4];\n'
        'int main(void){printf("%d %d %d\\n",(int)sizeof*t,(int)sizeof**t,(int)sizeof t[0][0]);return 0;}',
        '24 8 8\n'),
}

ASSIGNMENTS = {
    "assign-expr": (
        'int main(void){B b;printf("%d %d\\n",*(b=d),(b=d+1)[0]);return 0;}',
        '250 200\n'),
    "assign-sign": (
        'int main(void){int i;unsigned x=4000000000u;unsigned y;int n=-5;printf("%d %d %d\\n",(i=x)<0,'
        '(y=n)>5,(i=x)/2);return 0;}',
        '1 1 -147483648\n'),
    "assign-narrow": (
        'int main(void){signed char k;unsigned char m;unsigned short w;printf("%d %d %d %d\\n",(k=250),'
        '(m=-1),(w=-1)>>4,(m=k=200));return 0;}',
        '-6 255 4095 200\n'),
    "compound-value": (
        'int main(void){unsigned char k=255;signed char m=127;unsigned short w=1;printf("%d %d %d\\n",'
        '(k+=1),(m+=1),(w-=2));int x=(k-=1);printf("%d %d\\n",x,(k*=2));return 0;}',
        '0 -128 65535\n255 254\n'),
    "compound-sign": (
        'int main(void){unsigned x=3;int i=3;printf("%d %d %d\\n",(x-=5)>0,(i-=5)>0,(i+=0u)<0);return 0;}',
        '1 0 1\n'),
    "compound-float": (
        'int main(void){int i=7;unsigned char k=9;float f=1;printf("%d %d %g\\n",(i*=1.5),(k/=2.0),'
        '(f+=0.1)-(double)1.1f);return 0;}',
        '10 4 0\n'),
    "assign-void": (
        'typedef signed char*SB;\n'
        'int main(void){void*v=d;B b;SB q;printf("%d %d\\n",*(b=v),*(q=v));return 0;}',
        '250 -6\n'),
    "assign-chain": (
        'typedef signed char*SB;\n'
        'int main(void){B b;SB q;void*v;v=q=(SB)(b=d);printf("%d %d %d\\n",*b,*q,*(B)v);return 0;}',
        '250 -6 250\n'),
    "compound-bool": (
        'int main(void){_Bool b=0;int x=(b+=2);int y=(b-=1);int z=(b=8);printf("%d %d %d %d\\n",x,y,z,b);'
        'return 0;}',
        '1 0 1 1\n'),
    "compound-member": (
        'int main(void){struct{unsigned char c;short h;}v={250,-5};printf("%d %d %d %d\\n",(v.c+=10),v.c,'
        '(v.h*=20000),v.h);return 0;}',
        '4 4 31072 31072\n'),
    "compound-wide": (
        'int main(void){long long l=1;int i=-1;unsigned long long m=0;'
        'printf("%lld %lld %llu\\n",(l+=i),(l-=u[0]),'
        '(m+=i));return 0;}',
        '0 -4000000000 18446744073709551615\n'),
    "compound-ptr": (
        'int main(void){B b=d;int k=1;printf("%d %d %d\\n",*(b+=2),*(b-=k),(b+=1)[1]);return 0;}',
        '3 200 255\n'),
    "assign-used": (
        'int main(void){int i;unsigned char k;if((k=-1)==255)i=1;else i=2;while((k=k-100)>100);'
        'printf("%d %d\\n",i,k);return 0;}',
        '1 55\n'),
    "assign-float": (
        'int main(void){int i;float f;double g;printf("%d %g %g\\n",(i=3.9),(f=0.1),(g=f=0.1));return 0;}',
        '3 0.1 0.1\n'),
    "assign-const": (
        'int main(void){unsigned a;int b;printf("%d %d %d\\n",(a=5)-6>0,(b=5u)-6>0,(a=b=-1)>0);return 0;}',
        '1 0 1\n'),
    "assign-ptr-null": (
        'int main(void){B b;if((b=0)==0)printf("null\\n");if((b=d)!=0)printf("%d\\n",*b);return 0;}',
        'null\n250\n'),
    "assign-func": (
        'typedef B(*F)(void);B g(void){return d;}\n'
        'int main(void){F f;printf("%d\\n",*(f=g)());return 0;}',
        '250\n'),
}

PROGRAMS = {**READS, **ARRAYS, **ASSIGNMENTS}


@pytest.mark.parametrize("name", PROGRAMS)
def test_reads_have_the_declared_c_type(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c(PRELUDE + program + "\n")
    assert (result.returncode, result.stdout) == (0, expected), result.stderr
