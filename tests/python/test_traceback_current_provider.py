"""traceback.format_exc() and print_exc() in native programs: the exception that
a caller handles, names bound again, and options."""
from __future__ import annotations

import pytest

PROVIDER_PROGRAM = '''import traceback
import traceback as tb
from traceback import format_exc as report

def module_helper():
    return traceback.format_exc()

def imported_helper():
    return report()

def alias_helper():
    return tb.format_exc()

def local_helper():
    from traceback import format_exc as local_report
    return local_report()

def exercise():
    assert module_helper() == "NoneType: None\\n"
    assert imported_helper() == "NoneType: None\\n"
    try:
        raise ValueError("outer-dynamic-handler")
    except ValueError:
        assert "ValueError: outer-dynamic-handler" in module_helper()
        assert "ValueError: outer-dynamic-handler" in imported_helper()
        assert "ValueError: outer-dynamic-handler" in alias_helper()
        assert "ValueError: outer-dynamic-handler" in local_helper()
        try:
            raise TypeError("inner-dynamic-handler")
        except TypeError:
            assert "TypeError: inner-dynamic-handler" in module_helper()
            assert "TypeError: inner-dynamic-handler" in imported_helper()
        assert "ValueError: outer-dynamic-handler" in module_helper()
        assert "TypeError: inner-dynamic-handler" not in imported_helper()
    assert module_helper() == "NoneType: None\\n"
    assert traceback.format_exc(limit=None, chain=True) == "NoneType: None\\n"

exercise()
class Replacement:
    def format_exc(self):
        return "replacement-module"

def replacement():
    return "replacement-function"

traceback = Replacement()
report = replacement
assert module_helper() == "replacement-module"
assert imported_helper() == "replacement-function"
print("TRACEBACK_DYNAMIC_PROVIDER_OK")
'''


@pytest.mark.integration
def test_dynamic_provider_and_before_after_rebinding_native(tmp_path, pcc_runtime_archive):
    import subprocess
    import sys
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / 'provider.py'
    source.write_text(PROVIDER_PROGRAM)
    executable = tmp_path / 'provider.out'
    compile_python(str(source), str(executable), backend='self',
                   ir_scaffold_mode='on', runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert actual.returncode == expected.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout == 'TRACEBACK_DYNAMIC_PROVIDER_OK\n'
    assert actual.stderr == expected.stderr == ''


@pytest.mark.integration
def test_native_provider_print_defaults_and_options_match_cpython(tmp_path, pcc_runtime_archive):
    import subprocess
    import sys
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / 'options.py'
    source.write_text('''import traceback
import sys as system

def check_alias(module):
    assert module is module.modules["sys"]
    assert module.platform == system.platform
    assert module.executable == system.executable

def main():
    check_alias(system)
    assert str(getattr(system, "executable", "") or "") == system.executable
    assert system is system.modules["sys"]
    try:
        traceback.print_last()
    except ValueError as error:
        assert str(error) == "no last exception"
    else:
        raise AssertionError("unexpected last exception")
    system.last_exc = ValueError("last-provider")
    traceback.print_last(limit=0)
    try:
        raise ValueError("print-provider")
    except ValueError:
        assert traceback.print_exc(limit=None, file=None, chain=True) is None
        assert traceback.format_exc(limit=0) == "ValueError: print-provider\\n"
        assert traceback.format_exc(chain=False) == traceback.format_exc()
        traceback.print_exc(limit=0)
        failures = 0
        try:
            traceback.print_exc(file=42)
        except AttributeError:
            failures += 1
        assert failures == 1
    assert traceback.format_exception(None, None, None) == ["NoneType: None\\n"]
    print("TRACEBACK_OPTIONS_OK")
main()
''')
    executable = tmp_path / 'options.out'
    compile_python(str(source), str(executable), backend='self',
                   ir_scaffold_mode='on', runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert actual.returncode == expected.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout == 'TRACEBACK_OPTIONS_OK\n'
    assert expected.stderr.startswith('ValueError: last-provider\n')
    assert expected.stderr.count('Traceback (most recent call last):') == 1
    assert expected.stderr.endswith('ValueError: print-provider\nValueError: print-provider\n')
    assert actual.stderr == expected.stderr


@pytest.mark.integration
def test_local_traceback_provider_keeps_ordinary_module_semantics(tmp_path, pcc_runtime_archive):
    import subprocess
    import sys
    from pcc.frontends.python.pipeline import compile_python

    (tmp_path / 'traceback.py').write_text('def format_exc():\n    return "local-module"\n')
    source = tmp_path / 'entry.py'
    source.write_text('import traceback\ndef main():\n    print(traceback.format_exc())\nmain()\n')
    executable = tmp_path / 'entry.out'
    compile_python(str(source), str(executable), backend='self',
                   ir_scaffold_mode='on', runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(executable)], capture_output=True, text=True, timeout=30)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert actual.returncode == expected.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout == 'local-module\n'
    assert actual.stderr == expected.stderr == ''
