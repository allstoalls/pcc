"""N4659 [cmath.syn], [c.math], [depr.c.headers]: unary floating declarations.

The C++ types, object relocations, and default include search are mandatory
without a runtime.  A separate integration test admits the real PCC archive
and executes the original program against a separate C++17 system oracle.
This does not qualify all cmath operations, NumPy or a native pcc1 build.
"""
import math
import os
import shutil
import subprocess

import pytest

from pcc.backend.elf_x86_64 import _object_symbol_sets, parse_relocatable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.owned_execution import Execution, TARGET, run_executable

NAMES = ('fabs', 'floor', 'ceil', 'rint', 'sqrt', 'exp', 'log', 'log2',
         'log10', 'sin', 'cos', 'tan')
HEAD = '#include <math.h>\n#include <cmath>\n'
SOURCE = HEAD + '''int main(){
    double a=std::fabs(-1764.0);
    double b=::sqrt(a);
    if (b != 42.0) return 1;
    if (std::floor(-1.75) != -2.0 || ::ceil(-1.75) != -1.0) return 2;
    if (::sin(0.0) != 0.0 || std::cos(0.0) != 1.0 || std::tan(0.0) != 0.0) return 3;
    if (::exp(0.0) != 1.0 || std::log(1.0) != 0.0 ||
        ::log2(8.0) != 3.0 || ::log10(1.0) != 0.0) return 4;
    if (std::rint(2.5) != 2.0 || std::rint(3.5) != 4.0) return 5;
    return int(b);
}'''


def compile_unit(source, target=TARGET):
    return CEvaluator(backend='self', target_triple=target).compile_translation_units(
        [TranslationUnit('math.cpp', None, source)], use_system_cpp=False,
        use_compile_cache=False, frontend_opt_level=0,
    )


def object_symbols(source):
    ir = compile_unit(source)[0][1]
    return _object_symbol_sets(parse_relocatable(emit_owned_object(ir, TARGET)))


@pytest.mark.parametrize('headers', (HEAD, '#include <cmath>\n#include <math.h>\n',
                                     '#include <math.h>\n#include <math.h>\n'))
def test_cmath_global_and_std_floating_entities_are_identical(headers):
    p = CppParser(target_triple=TARGET)
    checks = ''.join('#ifdef '+name+'\n#error leaked math macro\n#endif\n'
                     for name in (*NAMES, '__PCC_CMATH_UNARY'))
    p.parse(preprocess_cpp(headers+checks, target_triple=TARGET))
    std = p.scope.names['std'].namespace_scope
    for name in NAMES:
        for key,expected in ((name, {('double','C'),('float','C++'),('long double','C++')}),
                             (name+'f', {('float','C')}), (name+'l', {('long double','C')})):
            globals_ = p.scope.names[key].overloads
            imported = std.names[key].overloads
            assert len(globals_) == len(imported)
            assert all(a is b for a,b in zip(globals_,imported))
            # [c.math]/2: one template takes the integral arguments of `name`.
            integral = [f for f in globals_ if f.template_parameters]
            assert len(integral) == (key == name)
            globals_ = [f for f in globals_ if not f.template_parameters]
            assert len(globals_) == len(expected)
            assert {(f.dtype,f.language_linkage) for f in globals_} == expected
            assert all(f.parameters == (f.dtype,) for f in globals_)
            assert all(f.defined == (f.language_linkage == 'C++') for f in globals_)
            assert all(f.c_name == key for f in globals_ if f.language_linkage == 'C')


@pytest.mark.parametrize('name', NAMES)
def test_cmath_real_objects_name_the_selected_abi_not_a_double_surrogate(name):
    tail = 'double probe(double x,float y){return std::'+name+'(x)+::'+name+'(y)+std::'+name+'f(y);}'
    defined, undefined = object_symbols(HEAD+tail)
    assert undefined == {name, name+'f'}
    assert '_Z'+str(len(name))+name+'f' in defined


def test_cmath_overloads_call_the_function_of_their_own_type():
    tail = ('long double probe(long double x,float y,int*n){return std::pow(x,x)+std::cos(x)+std::frexp(x,n)'
            '+std::ldexp(y,2)+std::hypot(y,y);}')
    assert object_symbols(HEAD+tail)[1] == {'powl', 'cosl', 'frexpl', 'ldexpf', 'hypotf'}


@pytest.mark.parametrize('header', ('math.h','cmath'))
def test_cmath_header_search_still_respects_nostdinc_and_explicit_include_dirs(header,tmp_path):
    with pytest.raises(RuntimeError,match='header not found:'):
        preprocess_cpp('#include <'+header+'>\n',cpp_args=['-nostdinc'])
    # An explicit user include still outranks the system search path.
    (tmp_path/header).write_text('int my_header;\n')
    text=preprocess_cpp('#include <'+header+'>\n', include_dirs=[str(tmp_path)])
    assert 'int my_header;' in text and 'double sqrt' not in text


def test_cmath_integral_arguments_convert_to_double():
    tail = ('double probe(long n,float y){return std::sqrt(n)+std::floor(true)+std::pow(y,2)+std::fmax(n,y)'
            '+std::ldexp(3,2)+std::atan2(1,2);}')
    assert object_symbols(HEAD+tail)[1] == {'sqrt', 'floor', 'pow', 'fmax', 'ldexp', 'atan2'}


@pytest.mark.parametrize('header', ('math.h', 'cmath'))
def test_cmath_constants_are_the_nearest_doubles(header):
    values = {'M_E': math.e, 'M_LOG2E': 1 / math.log(2), 'M_LOG10E': math.log10(math.e), 'M_LN2': math.log(2),
              'M_LN10': math.log(10), 'M_PI': math.pi, 'M_PI_2': math.pi / 2, 'M_PI_4': math.pi / 4,
              'M_1_PI': 1 / math.pi, 'M_2_PI': 2 / math.pi, 'M_2_SQRTPI': 2 / math.sqrt(math.pi),
              'M_SQRT2': math.sqrt(2), 'M_SQRT1_2': math.sqrt(0.5)}
    text = preprocess_cpp('#include <%s>\n' % header + ''.join('@%s %s\n' % (name.lower(), name) for name in values),
                          target_triple=TARGET)
    found = dict(line[1:].split() for line in text.splitlines() if line.startswith('@m_'))
    assert {name.upper(): float(value) for name, value in found.items()} == values


def test_windows_declares_the_constants_on_request():
    source = '#include <cmath>\n@pi M_PI\n'
    windows = 'x86_64-pc-windows-msvc'
    assert '@pi M_PI' in preprocess_cpp(source, target_triple=windows)
    assert '@pi 3.14' in preprocess_cpp('#define _USE_MATH_DEFINES\n' + source, target_triple=windows)


@pytest.mark.parametrize('source', ('enum class E {a};int main(){return int(std::sqrt(E::a));}',
                                    'int main(){int x=0;return int(std::pow(&x,2));}'))
def test_cmath_integral_overloads_take_arithmetic_types_only(source):
    with pytest.raises(CppDiagnostic) as failure:
        compile_unit(HEAD+source)
    assert failure.value.code == 'cpp.no-viable-overload'


@pytest.mark.parametrize('operand,code', (('nullptr','cpp.no-viable-overload'),
    ('0.5L','cpp.unsupported.extended-float')))
def test_cmath_unsupported_calls_do_not_fall_back_to_a_double_abi(operand,code):
    with pytest.raises(CppDiagnostic) as failure:
        target = 'aarch64-unknown-linux-gnu' if code == 'cpp.unsupported.extended-float' else TARGET
        compile_unit(HEAD+'int main(){return int(std::sqrt('+operand+'));}', target)
    assert failure.value.code == code


@pytest.mark.integration
@pytest.mark.pcc_gate(env='PCC_RUNTIME_ARCHIVE',platforms=('linux',),machines=('x86_64',))
def test_cmath_double_functions_execute_from_admitted_owned_archive(tmp_path,monkeypatch):
    from tests.owned_runtime_c_fixture import admitted_runtime
    archive=admitted_runtime()
    assert object_symbols(SOURCE)[1] == set(NAMES)
    with monkeypatch.context() as guard:
        def forbidden(*args, **kwargs):
            raise AssertionError('external process in PCC owned compile, object emission or link')
        guard.setattr(subprocess,'Popen',forbidden)
        units=compile_unit(SOURCE)
        CEvaluator(backend='self',target_triple=TARGET).emit_executable(
            units, str(tmp_path/'owned'), link_args=[str(archive)])
    expected=Execution(42,b'',b'')
    assert run_executable(tmp_path/'owned') == expected


@pytest.mark.integration
# The Windows reference compiler follows the Microsoft C++ ABI and dialect.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cmath_unmodified_program_against_actual_cpp17_system_headers(tmp_path):
    source=tmp_path/'original.cpp'; source.write_text(SOURCE)
    compiler=shutil.which(os.environ.get('PCC_CPP_ORACLE', 'clang++'))
    assert compiler, 'C++17 reference compiler required for the integration lane'
    subprocess.run([compiler,'-std=c++17','-pedantic-errors','-O0','-fno-builtin',
                    str(source),'-lm','-o',str(tmp_path/'reference')],check=True)
    assert run_executable(tmp_path/'reference') == Execution(42,b'',b'')
