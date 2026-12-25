"""One unit can include every C++ standard header that pcc owns, on each target.

A header can hold a type or a call that only one target does not implement, and
the test programs of the headers run on the host.
"""
from pathlib import Path

import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp

INCLUDE = Path(__file__).resolve().parents[2] / 'pcc' / 'frontends' / 'cpp' / 'include'
HEADERS = tuple(sorted(path.name for path in INCLUDE.iterdir()
                       if path.is_file() and not path.name.startswith('__pcc_')))
# <variant> passes std::monostate by value, which arm64 Linux does not implement.
# <arm_neon.h> has an #error for other architectures.
MISSING = {'aarch64-unknown-linux-gnu': ('variant',), 'x86_64-unknown-linux-gnu': ('arm_neon.h',)}


def parse(names, target, standard):
    source = ''.join('#include <%s>\n' % name for name in names) + 'int main() { return 0; }\n'
    CppParser(target).parse(preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                           cpp_args=['-std=' + standard]))


@pytest.mark.parametrize('standard', ('c++17', 'c++20'))
@pytest.mark.parametrize('target', ('arm64-apple-darwin', 'x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu'))
def test_every_header_is_accepted_together(target, standard):
    parse([name for name in HEADERS if name not in MISSING.get(target, ())], target, standard)


def test_missing_headers_stay_diagnosed():
    for target, names in MISSING.items():
        for name in names:
            with pytest.raises((CppDiagnostic, RuntimeError)):
                parse([name], target, 'c++20')
