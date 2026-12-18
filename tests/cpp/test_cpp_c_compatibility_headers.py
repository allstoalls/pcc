"""The owned <stdalign.h>, <stdbool.h>, <wchar.h> and <cwchar>, compared with a reference compiler.

N4659 [support.c.headers], [cstdalign.syn], [cstdbool.syn], [cwchar.syn],
[wide.streams]; POSIX <limits.h>. `bool`, `true`, `false` and `alignas` are
keywords, so no header defines them as macros. wint_t and mbstate_t come from
the target's predefined macros and follow its C library, never host headers.
"""
import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.c.codegen.c_codegen import CCodeGenerator, postprocess_ir_text
from pcc.frontends.c.passes.context import PassContext
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

PROGRAM = '''
#include <stdalign.h>
#include <stdbool.h>
#include <wchar.h>
#include <cwchar>
#include <climits>
#include <stdint.h>
#include <stdio.h>
#include <ctime>
#if defined(bool) || defined(true) || defined(false) || defined(alignas) || defined(alignof)
#error a C++ keyword is a macro
#endif
#if !__bool_true_false_are_defined || !__alignas_is_defined || !__alignof_is_defined
#error the feature macros are missing
#endif
#if LONG_BIT != 64 || WORD_BIT != 32
#error wrong X/Open widths
#endif
int kind(int) { return 1; }
int kind(bool) { return 2; }
int kind(wchar_t) { return 3; }
struct Reader { std::mbstate_t state; wint_t last; };
int cpp_test_entry() {
    wchar_t text[8] = {1, 2, 3, 2, 0}, copy[8];
    const wchar_t *fixed = text;
    Reader reader = {};
    reader.last = WEOF;
    std::wmemcpy(copy, text, 5);
    *wcschr(copy, 2) = 9;                          // The writable overload.
    *std::wcsrchr(copy, 2) = 8;
    int total = wcslen(text) == 4 && std::wcscmp(fixed, text) == 0 && wcscmp(copy, text) > 0;
    total = total * 10 + (copy[1] == 9) + (copy[3] == 8);
    total = total * 10 + (wcschr(fixed, 3) - fixed) + (std::wmemchr(fixed, 2, 4) - fixed);
    total = total * 10 + (wcsstr(text, text + 2) == text + 2) + (wcspbrk(fixed, text + 3) == fixed + 1);
    total = total * 10 + (reader.last == WEOF) + (mbsinit(&reader.state) != 0) + (wmemcmp(text, copy, 1) == 0);
    total = total * 10 + (btowc(65) == 65) + (wctob(66) == 66) + (wcstol(text + 4, nullptr, 10) == 0);
    total = total * 10 + (WINT_MIN <= 0) + (sizeof(reader) > sizeof(wint_t)) + (WCHAR_MAX > 0);
    return total * 1000 + kind(true) * 100 + kind(text[0]) * 10 + kind(total > 0);
}
'''
EXPECTED = 1232333232
HEADERS = ('stdalign.h', 'stdbool.h', 'wchar.h', 'cwchar')
# target, wint_t, its mangled code, sizeof(mbstate_t) and its name, WORD_BIT and LONG_BIT.
TARGETS = (
    ('arm64-apple-darwin', 'int', 'i', 128, '11__mbstate_t', ('32', '64')),
    ('x86_64-unknown-linux-gnu', 'unsigned int', 'j', 8, '11__mbstate_t', ('32', '64')),
    ('aarch64-unknown-linux-gnu', 'unsigned int', 'j', 8, '11__mbstate_t', ('32', '64')),
    ('x86_64-pc-windows-msvc', 'unsigned short', 't', None, '11__mbstate_t', None),
)


def preprocessed(source, target='arm64-apple-darwin'):
    return preprocess_cpp(source, target_triple=target, source_name='headers.cpp')


def parsed(source, target):
    parser = CppParser(target_triple=target)
    parser.parse(preprocessed(source, target))
    return parser


@pytest.mark.parametrize('target', ('x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'))
def test_the_program_compiles_to_a_linux_object(owned_only, target):
    """Object emission only: the owned Linux C library has no wide string functions."""
    program = PROGRAM
    if target.startswith('aarch64'):
        program = program.replace('#include <stdio.h>', '')  # Its va_list is not implemented here.
    source = preprocessed(program, target)
    generator = CCodeGenerator(translation_unit_name='headers.cpp',
                               pass_ctx=PassContext(opt_level=0, target_triple=target))
    generator.generate_code(CppParser(target_triple=target).parse(source, 'headers.cpp'))
    assert emit_owned_object(postprocess_ir_text(str(generator.module)), target)[:4] == bytes([127, 69, 76, 70])


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_the_program_runs_natively_with_owned_compile_assemble_and_link(tmp_path, monkeypatch):
    assert run_owned_cpp((('headers.cpp', preprocessed(PROGRAM)),), tmp_path, monkeypatch) == EXPECTED


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_the_reference_compiler_returns_the_same_value(tmp_path):
    assert run_reference_cpp((('headers.cpp', PROGRAM),), tmp_path) == EXPECTED


@pytest.mark.parametrize('target', [row[0] for row in TARGETS])
@pytest.mark.parametrize('header', HEADERS)
def test_headers_leave_the_keywords_alone(target, header):
    source = '#include <' + header + '>\n#include <' + header + '>\n'
    for word in ('bool', 'true', 'false', 'alignas', 'alignof', 'wchar_t'):
        source += '#ifdef ' + word + '\n#error ' + word + ' is a macro\n#endif\n'
    parsed(source + 'bool f(){return true&&!false;}', target)


@pytest.mark.parametrize('target,wint,code,size,state,widths', TARGETS)
def test_types_follow_the_c_library_of_the_target(target, wint, code, size, state, widths):
    parser = parsed('#include <wchar.h>\n#include <stdint.h>\n'
                    'void state(mbstate_t*,wint_t){}const wint_t end=WEOF;', target)
    assert parser.scope.names['wint_t'].dtype == wint
    assert parser.scope.names['state'].overloads[0].c_name == '_Z5stateP' + state + code
    assert parser.scope.names['end'].constant_fact.value == {'int': -1, 'unsigned int': 2**32 - 1,
                                                             'unsigned short': 65535}[wint]
    if size is None:
        with pytest.raises(CppDiagnostic) as error:
            parsed('#include <wchar.h>\nint f(){return sizeof(mbstate_t);}', target)
        assert error.value.code == 'cpp.incomplete-class'
    else:
        parsed('#include <wchar.h>\ntemplate<bool b>struct Check;template<>struct Check<true>{};'
               'Check<sizeof(mbstate_t)==' + str(size) + '> *holds;int f(){return sizeof(*holds);}', target)


@pytest.mark.parametrize('target,widths', [(row[0], row[-1]) for row in TARGETS])
def test_x_open_widths_are_usable_in_conditions(target, widths):
    if widths is None:
        condition = 'defined(LONG_BIT) || defined(WORD_BIT)'
    else:
        condition = 'WORD_BIT != ' + widths[0] + ' || LONG_BIT != ' + widths[1]
    preprocessed('#include <climits>\n#include <limits.h>\n#if ' + condition + '\n#error wrong width\n#endif\n', target)


@pytest.mark.parametrize('target', [row[0] for row in TARGETS])
def test_the_writable_overloads_never_return_a_pointer_from_a_const_string(target):
    with pytest.raises(CppDiagnostic) as error:
        parsed('#include <wchar.h>\nwchar_t*f(const wchar_t*s){return wcschr(s,1);}', target)
    assert error.value.code == 'cpp.invalid-conversion'
