"""C++17 return-object admission and explicitly bounded non-owning contexts."""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser

H = '''struct H {
    int n; H(int v):n(v){} H(const H& h):n(h.n){} int get(){return n;}
}; H f(){return H(42);}'''
TARGET = 'x86_64-unknown-linux-gnu'


def parse(source):
    return CppParser(TARGET).parse(H + source, 'class-result.cpp')


@pytest.mark.parametrize('source', [
    'H g(){return H(42);}', 'H g(){return (H(42));}', 'H g(){return f();}',
    'int g(){H x=f();return x.n;}', 'void g(){f();}',
    'const H g(){return f();}', 'const H a(){return H(42);} H b(){return a();}',
    'H g(int n){if(n)return H(41);else return H(42);}',
    'H g(int n){if(n)return H(41);return H(42);}',
    'H g(){H x(4);return x;}', 'H g(int n){H x(4);if(n)return x;H y(5);return y;}',
    'int g(){return f().get();}',
    'int g(){return f().n;}',
    'int g(){const H& x=f();return x.n;}',
    'int use(const H&); int g(){return use(f());}',
    'H g(){return H(f());}',
    'H g(){return H(H(42));}',
    'H g(){return H(1).get();}',
    'void g(){H x(1);x=f();}',
    'void g(){for(int i=0;i<1;f()){i+=1;}}',
])
def test_result_has_a_complete_destination(source):
    parse(source)


@pytest.mark.parametrize('source,code', [
    ('H g(int n){return n?f():f();}', 'class-result-context'),
    ('int g(){return f()?1:2;}', 'class-result-context'),
    ('int g(){return (f(),42);}', 'class-result-context'),
    ('H g(){return (0,f());}', 'class-result-context'),
    ('int g(){return f()+1;}', 'class-operators'),
    ('int use(H); int g(){return use(f());}', 'class-value-abi'),
    ('H g(int n){return n?H(1):H(2);}', 'class-result-context'),
    ('H g(){return (H(1),H(2));}', 'class-result-context'),
    ('void g(){&f();}', 'class-result-context'),
    ('H g(int n){if(n)return H(n);}', 'class-result-fallthrough'),
    ('H g(){goto e;e:return H(42);}', 'class-result-control-flow'),
    ('H g(){while(true){return H(42);}}', 'class-result-fallthrough'),
])
def test_missing_owner_is_a_typed_diagnostic(source, code):
    with pytest.raises(CppDiagnostic) as error:
        parse(source)
    assert error.value.code == 'cpp.unsupported.' + code


def test_class_result_of_an_external_noexcept_function():
    parse('H external() noexcept; H g(){return external();}')
