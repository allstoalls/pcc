"""The throw-only Java route against the real optional managed runtime object.

No stand-in allocator and no Java/JVM fallback. The source is identical to the
owned object observer test. A warm normal call is repeated and collected;
terminal calls must report and exit with the same already owned object.
"""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

from tests.java.test_source_frontend import forbid_bytecode_or_external_owner
from tests.java.test_source_java_throw_unwind import EXPECTED, compilation

ROOT = Path(__file__).resolve().parents[2]
TARGET = 'x86_64-unknown-linux-gnu'


@pytest.mark.integration
@pytest.mark.xdist_group(name='java-managed-reference')
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get('PCC_RUNTIME_ARCHIVE')) and
                      (os.environ.get('PCC_CI_REQUIRE_JAVA_MANAGED_INPUT') == '1' or bool(os.environ.get('PCC_JAVA_MANAGED_OBJECT')))
                      and sys.platform == 'linux' and platform.machine() == 'x86_64')
def test_java_throw_uses_real_managed_handles(tmp_path, monkeypatch):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.python.owned_runtime_build import runtime_build_config
    from pcc.tools import runtime_archive_provenance as provenance
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive = admitted_runtime()
    selected = Path(os.environ['PCC_JAVA_MANAGED_OBJECT']).resolve(strict=True)
    assert selected.name == 'py_shared_managed.o'
    payload = selected.read_bytes()
    record = json.loads(provenance.receipt_path_for_object(selected).read_text())
    assert provenance._validate_member_record(record, member=selected.name, member_bytes=payload,
           runtime_root=ROOT / 'pcc/runtime') == TARGET
    assert record['source'] == 'pcc/runtime/py/py_shared_managed.py'
    assert record['codegen_checksum'] == provenance.codegen_checksum()
    assert record['runtime_build_config'] == runtime_build_config()
    assert record['object_emitter'] == 'pcc-self-backend-object-writer'
    local = tmp_path / selected.name
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compilation()
        assert program.managed_runtime
        obj = tmp_path / 'throw.o'
        obj.write_bytes(program.emit_object())
        code = '''
        #include "pcc_shared_managed.h"
        extern void ENTRY(int);
        extern long pcc_gc_scheduler_root_count(void);
        extern long pcc_gc_backend(void);
        extern long pcc_current_thread_id(void);
        extern long pcc_thread_registered(void);
        int main(int argc, char **argv) {
            if (argc != 2 || pcc_gc_backend() != 0 || pcc_current_thread_id() <= 0 || !pcc_thread_registered()) return 70;
            int selector = argv[1][0] - '0';
            if (selector == 0) {
                ENTRY(0);
                long roots = pcc_gc_scheduler_root_count();
                for (int i = 0; i < 3; ++i) {
                    pcc_rt_managed_collect();
                    ENTRY(0);
                    if (pcc_gc_scheduler_root_count() != roots) return 71;
                }
                return 0;
            }
            pcc_rt_managed_collect();
            ENTRY(selector);
            return 72; /* An uncaught throw must never return to this caller. */
        }
        '''.replace('ENTRY', program.entry_symbol)
        evaluator = CEvaluator(backend='self', target_triple=TARGET)
        units = evaluator.compile_translation_units([TranslationUnit('throw-client.c', None, code)],
                    use_system_cpp=False, use_compile_cache=False,
                    include_dirs=[str(ROOT/'pcc/runtime/include'), str(ROOT/'utils/fake_libc_include')])
        executable = tmp_path / 'throw-client'
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    for selector, expected in enumerate(EXPECTED):
        run = subprocess.run([str(executable), str(selector)], capture_output=True, timeout=20, text=True)
        status, output, error = expected
        if selector == 0:
            output *= 4
        assert (run.returncode, run.stdout, run.stderr) == (status, output, error)


@pytest.mark.integration
@pytest.mark.xdist_group(name='java-managed-reference')
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get('PCC_RUNTIME_ARCHIVE')) and
                      (os.environ.get('PCC_CI_REQUIRE_JAVA_MANAGED_INPUT') == '1' or bool(os.environ.get('PCC_JAVA_MANAGED_OBJECT')))
                      and sys.platform == 'linux' and platform.machine() == 'x86_64')
def test_marked_cpp_caller_cannot_receive_a_java_handle(tmp_path, monkeypatch):
    """An actual C++ catch region calls the original public Java ABI symbol.

    An ordinary return runs the C++ destructor; a C++ throw still lands in
    its own handler. The Java throw must end in Java's report before entering
    either the marked foreign handler or its cleanup. No unsafe old binary
    is executed as a negative control.
    """
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.runtime.shared_managed_build import admit_managed_runtime_artifacts
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive, digest, payload = admit_managed_runtime_artifacts(
        ROOT / 'pcc/runtime', admitted_runtime(), os.environ['PCC_JAVA_MANAGED_OBJECT'], TARGET)
    assert len(digest) == 64
    local = tmp_path / 'py_shared_managed.o'
    local.write_bytes(payload)
    with monkeypatch.context() as patch:
        forbid_bytecode_or_external_owner(patch)
        program = compilation()
        assert program.managed_runtime
        obj = tmp_path / 'throw.o'
        obj.write_bytes(program.emit_object())
        code = '''
        extern "C" void ENTRY(int);
        extern "C" long write(int,const void*,unsigned long);
        struct Guard {
            ~Guard(){ write(2,"foreign-cleanup\\n",16); }
        };
        extern "C" int foreign_client(int n){
            if(n==6){
                try{ Guard guard; throw 7; }
                catch(int x){ write(2,"cpp-catch\\n",10); return x==7?0:73; }
                return 74;
            }
            try {
                Guard guard;
                ENTRY(n);
                return n==0?0:72;
            } catch(...) {
                write(2,"foreign-handler\\n",16);
                return 99;
            }
        }
        '''.replace('ENTRY', program.entry_symbol)
        evaluator = CEvaluator(backend='self', target_triple=TARGET)
        # The owned C++ frontend's main only accepts void. Keep command-line
        # selection in an independent owned C entrypoint; the real C++ region
        # remains compiled, marked, and linked with the original Java symbol.
        client = """
        extern int foreign_client(int);
        extern long pcc_gc_backend(void);
        int main(int argc,char**argv){
            if(argc!=2 || pcc_gc_backend()!=0) return 70;
            return foreign_client(argv[1][0]-'0');
        }
        """
        units = evaluator.compile_translation_units([TranslationUnit('foreign-client.cpp', None, code),
                    TranslationUnit('foreign-main.c', None, client)],
                    use_system_cpp=False, use_compile_cache=False, frontend_opt_level=0)
        lines = units[0][1].splitlines()
        sites = [i for i, line in enumerate(lines) if 'call ' in line and '@' + program.entry_symbol + '(' in line]
        assert len(sites) == 1
        import re
        i = sites[0]
        site = re.search(r'@llvm.pcc.unwind.site\(i32 ([1-9][0-9]*)\)', lines[i - 1])
        assert site and '@llvm.pcc.unwind.landing(i32 ' + site.group(1) + ')' in lines[i + 1]
        executable = tmp_path / 'foreign-client'
        evaluator.emit_executable(units, str(executable), link_args=[str(obj), str(local), str(archive)])
    for selector, expected in enumerate(EXPECTED):
        status, output, error = expected
        if selector == 0:
            error += 'foreign-cleanup\n'
        run = subprocess.run([str(executable), str(selector)], capture_output=True, timeout=20, text=True)
        assert (run.returncode, run.stdout, run.stderr) == (status, output, error)
    run = subprocess.run([str(executable), '6'], capture_output=True, timeout=20, text=True)
    assert (run.returncode, run.stdout, run.stderr) == (0, '', 'foreign-cleanup\ncpp-catch\n')
