"""Actual public CLI object emission and owned native execution (host compiler).

No pcc1/bootstrap or full-runtime final-link qualification is implied. A tiny
owned ELF adapter or Darwin LC_MAIN calls main and returns its exit status.
"""
import subprocess

import pytest

from tests.cpp.owned_execution import Execution, assert_exact, run_executable
from tests.cpp.platform_execution import (
    link_main_object, linux_x86_main_object as link_object, native_target,
)

pytestmark = pytest.mark.integration

CASES = [
    ("original-destructor-declaration", "namespace detail { struct Guard { ~Guard(); }; } int main(){return 0;}", 0),
    ("original-inline-destructor-definition", "namespace detail { struct Guard { ~Guard(){} }; } int main(){return 0;}", 0),
    ("if-character", "#if U'a' < -1\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("if-unsigned", "#if -1 < 1U\nint main(){return 9;}\n#else\nint main(){return 42;}\n#endif", 42),
    ("if-ternary-type", "#if (true ? -1 : 1U) > 0\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("if-integer-division", "#if (-9223372036854775807 / 3) == -3074457345618258602 and (-9223372036854775807 % 3) == -1\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("if-wrap", "#if (18446744073709551615U + 1) == 0\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("if-true", "#if true\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("if-false", "#if false\nint main(){return 9;}\n#else\nint main(){return 42;}\n#endif", 42),
    ("if-alternative", "#define YES true\n#if YES and not false and ((3 bitand 1) not_eq 0)\nint main(){return 42;}\n#else\nint main(){return 9;}\n#endif", 42),
    ("overload", "int pick(int x){return x+1;} int pick(double x){return 9;} int main(){return pick(41);}", 42),
    ("template-loop", "template<typename T> T count(T x){T n=0;while(x>0){x=x-1;if(x==2)continue;n=n+1;}return n;} int main(){return count(8);}", 7),
    ("bool", "bool truth(double x){return bool(x);} int main(){return int(truth(0.5))+int(truth(-0.0))*2;}", 1),
    ("pointer", "int *id(int *p){return p;} int main(){int x=4;int *p=&x;*id(p)=42;return x;}", 42),
    ("pointer-qualification", "int pick(const int *p){return *p;}int pick(void *p){return 9;}"
     "int main(){int x=42;int *const p=&x;return pick(p);}", 42),
    ("fallthrough", "int main(){}", 0),
]


@pytest.mark.parametrize("name,source,expected", CASES)
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_public_cli_emits_stable_owned_cpp_object_and_executes(tmp_path, monkeypatch, name, source, expected):
    from pcc.driver.cli_core import cli_main
    unit = tmp_path / (name + ".cpp")
    unit.write_text(source)
    target = native_target()
    objects = []
    for index in range(2):
        output = tmp_path / (str(index) + ".o")
        with monkeypatch.context() as patch:
            def forbidden(*args, **kwargs):
                pytest.fail("public object emission spawned an external tool")
            patch.setattr(subprocess, "Popen", forbidden)
            assert cli_main([str(unit), "--emit-obj", str(output),
                             "--no-cache", "-O0", "--target=" + target]) == 0
        objects.append(output.read_bytes())
    assert objects[0] == objects[1]
    executable = tmp_path / "owned"
    executable.write_bytes(link_main_object(objects[0], target))
    executable.chmod(0o700)
    actual = run_executable(executable)
    assert_exact(actual, Execution(expected, b"", b""))
    # Explicit external oracle; it is never an owned-build fallback.
    oracle = tmp_path / "oracle"
    result = subprocess.run(["g++", "-std=c++17", "-O0", str(unit), "-o", str(oracle)],
                            capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert_exact(actual, run_executable(oracle))


def test_public_cli_diagnostic_keeps_unsupported_cpp_unpublished(tmp_path, capsys):
    from pcc.driver.cli_core import cli_main
    unit = tmp_path / "unsupported.cpp"
    # C++14's dynamic exception specification.
    unit.write_text("int f() throw(int);int main(){return 0;}")
    output = tmp_path / "unsupported.o"
    assert cli_main([str(unit), "--emit-obj", str(output), "--no-cache", "-O0"]) == 1
    assert not output.exists()
    assert "cpp.unsupported.exceptions" in capsys.readouterr().err


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_cpp_dependency_public_route_never_uses_system_cpp(tmp_path, monkeypatch):
    from pcc.driver.cli_core import cli_main
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    main = tmp_path / 'main.cpp'
    helper = tmp_path / 'helper.cpp'
    main.write_text('int helper(int x); int main(){return helper(41);}')
    helper.write_text('int helper(int x){return x+1;}')
    output = tmp_path / 'combined.o'
    target = native_target()
    with monkeypatch.context() as patch:
        def forbidden(*args, **kwargs):
            pytest.fail('C++ dependency path invoked an external tool')
        patch.setattr(CEvaluator, '_system_cpp', forbidden)
        patch.setattr(subprocess, 'Popen', forbidden)
        assert cli_main([str(main), '--depends-on', str(helper), '--jobs', '1',
                         '--emit-obj', str(output), '--no-cache', '-O0', '--target=' + target]) == 0
    executable = tmp_path / 'owned-dependency'
    executable.write_bytes(link_main_object(output.read_bytes(), target))
    executable.chmod(0o700)
    actual = run_executable(executable)
    assert_exact(actual, Execution(42, b'', b''))
    oracle = tmp_path / 'oracle-dependency'
    result = subprocess.run(['g++', '-std=c++17', '-O0', str(main), str(helper), '-o', str(oracle)],
                            capture_output=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert_exact(actual, run_executable(oracle))
