"""scripts/pytorch_c10_tests.py on a small source tree of its own.

The script needs a PyTorch tree to say something about c10. This tree has the
same directories, one source with an error, and a program whose tests pass, fail and skip.
"""
import os
from pathlib import Path
import subprocess
import sys

import pytest

from tests.cpp.darwin_execution import UNAVAILABLE

ROOT = Path(__file__).resolve().parents[2]
FILES = {
    'c10/core/Size.cpp': '#include <c10/core/Size.h>\nint c10::area(int a, int b) { return a * b; }\n',
    'c10/core/Size.h': '#pragma once\nnamespace c10 { int area(int a, int b); }\n',
    'c10/core/impl/Name.cpp': '#include <fmt/format.h>\nstd::string name(int n) { return fmt::format("size {}", n); }\n',
    'c10/util/broken.cpp': 'int broken() { return missing; }\n',
    'c10/test/core/Size_test.cpp': '''#include <c10/core/Size.h>
#include <gtest/gtest.h>
#include <string>
std::string name(int n);
TEST(SizeTest, Area) { EXPECT_EQ(c10::area(2, 3), 6); ASSERT_TRUE(name(4) == "size 4") << name(4); }
TEST(SizeTest, Throws) { EXPECT_THROW(throw std::runtime_error("x"), std::runtime_error); }
TEST(SizeTest, Skips) { GTEST_SKIP() << "no size"; }
TEST(SizeTest, Fails) { EXPECT_EQ(c10::area(1, 1), 3); }
''',
}


def run(archive, tree, out, *arguments):
    command = [sys.executable, str(ROOT / 'scripts/pytorch_c10_tests.py'), '--source', str(tree), '--config', str(tree),
               '--out', str(out), *arguments]
    return subprocess.run(command, capture_output=True, text=True, timeout=120,
                          env=dict(os.environ, PCC_NO_AUTO_PCC1='1', PCC_RUNTIME_ARCHIVE=str(archive)))


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_the_script_builds_and_runs_the_tests_of_a_tree(tmp_path, pcc_runtime_archive):
    tree = tmp_path / 'tree'
    for name, text in FILES.items():
        (tree / name).parent.mkdir(parents=True, exist_ok=True)
        (tree / name).write_text(text)
    done = run(pcc_runtime_archive, tree, tmp_path / 'tests')
    lines = done.stdout.splitlines()
    assert done.returncode == 1 and done.stderr == '', done
    assert lines[0].startswith('FAIL c10_util_broken ') and 'cpp.undeclared' in lines[0]
    assert lines[1:] == ['pcc: 2 of 3 c10 sources', 'pcc: 1 of 1 test sources',
                         'FAIL c10_test_core_Size_test 2 passed, 1 failed, 1 skipped', '0 of 1 test programs pass']
    done = run(pcc_runtime_archive, tree, tmp_path / 'count', '--no-stand-ins')
    lines = done.stdout.splitlines()
    assert done.returncode == 0 and lines[-1] == 'pcc: 1 of 3 c10 sources', done
    assert lines[0].startswith('FAIL c10_core_impl_Name ') and 'fmt/format.h' in lines[0]
    done = run(pcc_runtime_archive, tree, tmp_path / 'linux', '--target', 'x86_64-unknown-linux-gnu')
    assert done.returncode == 0 and done.stdout.splitlines()[1:] == [
        'pcc: 2 of 3 c10 sources', 'pcc: 1 of 1 test sources'], done
