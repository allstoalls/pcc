"""Loops whose rewrite must not change what the program computes.

Unswitching, hoisting, unrolling and deleting a loop move or copy code. Each
program has a write, a scope, a trap or an entry point that one of these
rewrites has to respect. The expected values are the ones Clang produces.
"""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c

PROGRAMS = {
    "ptr-inc": (
        'int f(int n){int i=0,c=0,*p=&i;for(int k=0;k<9;k++){if(i==n)c++;else (*p)++;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(3),f(20));return 0;}',
        '6 0\n'),
    "ptr-store": (
        'int f(int n){int x=0,c=0,*p=&x;for(int k=0;k<9;k++){if(x==n)c+=10;else *p=k;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(3),f(20));return 0;}',
        '50 0\n'),
    "call-global": (
        'int g;\n'
        'void bump(void){g++;}\n'
        'int f(int n){int c=0;for(int k=0;k<9;k++){if(g==n)c++;else bump();}return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '6\n'),
    "next-call": (
        'int g;\n'
        'int bump(void){return ++g;}\n'
        'int f(int n){int c=0;for(int k=0;k<9;k+=1,bump()){if(g==n)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '1\n'),
    "init-assign": (
        'int f(int n){int k=0,c=0,i;for(k=3,i=0;i<4;i++){if(k==n)c++;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(3),f(0));return 0;}',
        '4 0\n'),
    "init-decl": (
        'int f(int n){int c=0;for(int i=0,k=3;i<4;i++){if(k==n)c++;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(3),f(0));return 0;}',
        '4 0\n'),
    "init-shadow": (
        'int f(int n){int c=0,k=9;for(int i=0,k=3;i<4;i++){if(k==n)c++;}return c+k;}\n'
        'int main(void){printf("%d %d\\n",f(3),f(9));return 0;}',
        '13 9\n'),
    "zero-deref": (
        'int f(int*p,int n){int c=0;for(int i=0;i<n;i++){if(*p)c++;}return c;}\n'
        'int main(void){int v=2;printf("%d %d\\n",f(0,0),f(&v,3));return 0;}',
        '0 3\n'),
    "zero-div": (
        'int f(int a,int b,int n){int c=0;for(int i=0;i<n;i++){if(a%b)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f(7,2,3)+f(7,0,0));return 0;}',
        '3\n'),
    "deref-store": (
        'int f(int*p,int*q){int c=0;for(int i=0;i<5;i++){if(*p==3)c++;else q[0]=i;}return c;}\n'
        'int main(void){int v=0;printf("%d\\n",f(&v,&v));return 0;}',
        '1\n'),
    "member": (
        'struct s{int a;};\n'
        'int f(int n){struct s v={0};int c=0;int *p=&v.a;for(int i=0;i<9;i++){if(v.a==n)c++;else *p+=1;}\n'
        '    return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '6\n'),
    "unroll-statement-expr": (
        'int f(void){int p=0,i=100;for(int i=0;i<2;i++){p+=({i;});}return p;}\n'
        'int g(void){int p=0;for(int i=0;i<7;i++){p+=({int k=i;k*k;});}return p;}\n'
        'int main(void){printf("%d %d\\n",f(),g());return 0;}',
        '1 91\n'),
    "unroll-literal-and-generic": (
        'struct s{int i;};\n'
        'int f(void){int p=0,i=9;for(int i=0;i<3;i++){p+=((struct s){.i=i+1}).i;}return p;}\n'
        'int g(void){int p=0,i=9;for(int i=0;i<3;i++){p+=_Generic(i,int:i,default:50);}return p;}\n'
        'int main(void){printf("%d %d\\n",f(),g());return 0;}',
        '6 3\n'),
    "licm-zero": (
        'int f(int n){int x=1,y=5;for(int i=0;i<n;i++){x=y;}return x;}\n'
        'int main(void){printf("%d %d\\n",f(0),f(2));return 0;}',
        '1 5\n'),
    "licm-cond": (
        'int f(int y){int x=1,c=0;for(;x<5;){x=y;c++;if(c>3)break;}return x*10+c;}\n'
        'int main(void){printf("%d %d\\n",f(7),f(2));return 0;}',
        '71 24\n'),
    "licm-next": (
        'int f(int y){int x=1,s=0;for(int i=0;i<3;i++,s+=x){x=y;}return s;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '21\n'),
    "licm-init": (
        'int f(int n){int x=1,y,i;for(i=0,y=n;i<3;i++){x=y;}return x;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '7\n'),
    "licm-init2": (
        'int f(int n){int x=1,y=4,i;for(i=0,y=x;i<3;i++){x=n;}return x*10+y;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '71\n'),
    "licm-ptr": (
        'int f(int n){int x=1,s=0,*p=&x;for(int i=0;i<3;i++){x=n;s+=*p;*p=0;}return s;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '21\n'),
    "licm-ptr2": (
        'int f(int n){int y=1,x=0,s=0,*p=&y;for(int i=0;i<3;i++){x=y;s+=x;*p+=1;}return s;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '6\n'),
    "licm-break": (
        'int f(int n){int x=1,y=5;for(int i=0;;i++){if(i>=n)break;x=y;}return x;}\n'
        'int main(void){printf("%d\\n",f(0));return 0;}',
        '1\n'),
    "licm-deref": (
        'int f(int*p,int n){int x=1;for(int i=0;i<n;i++){x=*p;}return x;}\n'
        'int main(void){int v=3;printf("%d %d\\n",f(0,0),f(&v,2));return 0;}',
        '1 3\n'),
    "unroll-ptr": (
        'int f(int n){int s=0;for(int i=0;i<4;i++){int *q=&i;s+=*q;}return s;}\n'
        'int main(void){printf("%d\\n",f(7));return 0;}',
        '6\n'),
    "unroll-mod": (
        'int f(void){int s=0;for(int i=0;i<4;i++){s+=i;i+=1;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '2\n'),
    "unroll-mod2": (
        'int f(void){int s=0;for(int i=0;i<4;i++){s+=i++;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '2\n'),
    "unroll-addr": (
        'int get(int*p){return (*p)++;}\n'
        'int f(void){int s=0;for(int i=0;i<4;i++){s+=get(&i);}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '2\n'),
    "unroll-shadow": (
        'int f(void){int s=0;for(int i=0;i<3;i++){{int i=10;s+=i;}}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '30\n'),
    "unroll-sizeof": (
        'int f(void){int s=0;for(char i=0;i<3;i++){s+=sizeof(i);}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '3\n'),
    "unroll-type": (
        'int f(void){int s=0;for(unsigned i=1;i<4;i++){s+=(i-2>0);s+=(i-3)/2>100;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '4\n'),
    "unroll-uchar": (
        'int f(void){int s=0;for(unsigned char i=254;i<300;i+=40){s+=i;if(s>900)return s;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '1082\n'),
    "unroll-long": (
        'long long f(void){long long s=0;for(long long i=1;i<4;i++){s+=i<<33;}return s;}\n'
        'int main(void){printf("%lld\\n",f());return 0;}',
        '51539607552\n'),
    "del-empty": (
        'int f(void){for(unsigned char i=0;i<200;i++){}return 4;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '4\n'),
    "rotate": (
        'int f(int n){int s=0;while(n-->0){if(n==3)continue;s+=n;}return s;}\n'
        'int main(void){printf("%d\\n",f(6));return 0;}',
        '12\n'),
    "nested-loop": (
        'int f(int n){int c=0,j=0;for(int i=0;i<3;i++){if(j==n)c++;else for(j=0;j<i;j++)c+=100;}return c;\n'
        '    }\n'
        'int main(void){printf("%d %d\\n",f(0),f(1));return 0;}',
        '3 101\n'),
    "volatile": (
        'volatile int flag=1;\n'
        'int f(void){int c=0;for(int i=0;i<3;i++){if(flag)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '3\n'),
    "stmt-expr": (
        'int f(int n){int c=0;for(int i=0;i<9;({int*p=&i;(*p)++;})){if(i==n)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '1\n'),
    "outer-stmt-expr": (
        'int f(int n){int c=0,i;for(i=0;i<9;({int*p=&i;(*p)++;})){if(i==n)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '1\n'),
    "unroll-field": (
        'struct s{int i;int k;};\n'
        'int f(struct s v){int t=0;for(int i=0;i<3;i++){t+=v.i*i+v.k;}return t;}\n'
        'int main(void){struct s v={5,2};printf("%d\\n",f(v));return 0;}',
        '21\n'),
    "unroll-static": (
        'int f(void){int s=0;for(int i=0;i<3;i++){{static int k;k++;s+=k;}}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '6\n'),
    "unswitch-static": (
        'int f(int n){int s=0;for(int i=0;i<3;({static int k;i++;k++;s+=k;})){if(n)s+=1;}return s;}\n'
        'int main(void){printf("%d %d\\n",f(1),f(0));return 0;}',
        '9 15\n'),
    "enter-body": (
        'int f(int n){int s=0,i=0;if(n==0)goto in;for(;i<4;i++){if(n){s+=10;in:s+=1;}else s+=100;}\n'
        '    return s;}\n'
        'int main(void){printf("%d %d\\n",f(1),f(0));return 0;}',
        '44 301\n'),
    "enter-case": (
        'int f(int n){int s=0,i=0;switch(n){case 0:for(;i<4;i++){if(n>5){s+=10;case 1:s+=1;}else s+=100;}\n'
        '    }return s;}\n'
        'int main(void){printf("%d %d %d\\n",f(1),f(0),f(9));return 0;}',
        '301 400 0\n'),
    "enum-mode": (
        'enum m{A,B=4};\n'
        'int f(enum m v){int c=0;for(int i=0;i<3;i++){if(v==B)c+=i;else c+=10;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(A),f(B));return 0;}',
        '30 3\n'),
    "shadow-enum": (
        'enum m{A,B=4};\n'
        'int f(int v){int c=0;for(int i=0,B=7;i<3;i++){if(v==B)c+=i;else c+=10;}return c;}\n'
        'int main(void){printf("%d %d\\n",f(7),f(4));return 0;}',
        '3 30\n'),
    "member-struct": (
        'struct s{int a;};\n'
        'int f(int n){struct s v={1},x={0};int t=0;for(int i=0;i<3;i++){x=v;v.a+=n;t=t*10+x.a;}return t;}\n'
        'int main(void){printf("%d\\n",f(2));return 0;}',
        '135\n'),
    "countdown": (
        'int f(void){int s=0;for(int i=3;i>=0;i--){s=s*10+i;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '3210\n'),
    "size-iv": (
        '#include <stddef.h>\n'
        'int f(void){int s=0;for(size_t i=0;i<3;i++){s+=sizeof(i)+(i-1>5);}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '25\n'),
    "short-iv": (
        'int f(void){int s=0;for(short i=100;i<104;i++){s+=i*2+sizeof(i);}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '820\n'),
    "char-wrap": (
        'int f(void){int s=0,n=0;for(unsigned char i=250;i<=252;i+=1){s+=i;if(++n>9)break;}return s;}\n'
        'int main(void){printf("%d\\n",f());return 0;}',
        '753\n'),
    "fn-shadow": (
        'int f(int n){int c=0;{int t=n;for(int i=0;i<3;i++){if(t)c++;}}{int t=0;int*p=&t;for(int i=0;i<4;\n'
        '    i++){if(t)c+=10;else *p=i;}}return c;}\n'
        'int main(void){printf("%d %d\\n",f(1),f(0));return 0;}',
        '23 20\n'),
    "condition-write": (
        'int f(int n){int c=0,x=0;for(int i=0;(x=i)<5;i++){if(x==n)c++;}return c;}\n'
        'int main(void){printf("%d\\n",f(3));return 0;}',
        '1\n'),
    "ptr-param": (
        'int f(int n,int*p){int c=0;for(int i=0;i<5;i++){if(n>2)c+=*p;else (*p)++;}return c;}\n'
        'int main(void){int v=2;printf("%d\\n",f(1,&v)+f(4,&v));return 0;}',
        '35\n'),
    "good": (
        'int f(int n,int m){int c=0;for(int i=0;i<m;i++){if(n>2)c+=i;else c-=i;}return c;}\n'
        'int main(void){printf("%d %d %d\\n",f(3,5),f(1,5),f(3,0));return 0;}',
        '10 -10 0\n'),
    "two-declarations": (
        'int k=5;\n'
        'int f(int n){int c=0,k=9;for(int i=0,k=3;i<4;i++){if(k==n)c++;}return c*100+k;}\n'
        'int g(void){for(int k=0;k<3;k++);return k;}\n'
        'int main(void){printf("%d %d %d\\n",f(3),f(9),g());return 0;}',
        '409 9 5\n'),
    "nested-same-name": (
        'int h(int n){int s=0;for(int i=0;i<2;i++)for(int i=0;i<3;i++)s+=i;for(long long i=0;i<3;\n'
        '    i++)s+=sizeof i;return s+n;}\n'
        'int main(void){printf("%d\\n",h(1));return 0;}',
        '31\n'),
    "hides-parameter": (
        'int p(int i){for(int i=7;i<9;i++);return i;}\n'
        'int main(void){printf("%d\\n",p(4));return 0;}',
        '4\n'),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_loops_keep_their_meaning(name):
    program, expected = PROGRAMS[name]
    result = compile_and_run_owned_c("int printf(const char *, ...);\n" + program + "\n")
    assert (result.returncode, result.stdout) == (0, expected), result.stderr
