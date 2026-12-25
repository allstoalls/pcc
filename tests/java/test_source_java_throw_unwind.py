"""Owned Java no-handler unwinding. Catch and cleanup remain separate gates."""
from collections import Counter
from dataclasses import replace
import re

import pytest

from pcc.frontends.java import UnsupportedJava, compile_sources
from pcc.frontends.java.artifact import method_body_symbol, method_symbol
from tests.java.object_execution import HOST, UNAVAILABLE, compile_and_link, run_call
from tests.java.test_source_frontend import forbid_bytecode_or_external_owner


SOURCE = {"ThrowProbe.java": """public class ThrowProbe {
    static void leaf(RuntimeException error) { throw error; }
    static void middle(RuntimeException error) { leaf(error); }
    public static void run(int which) {
        if (which == 0) { System.out.println(42); return; }
        if (which == 1) { middle(new IllegalArgumentException("nested")); return; }
        if (which == 2) { throw null; }
        if (which == 3) { int[] a = new int[1]; System.out.println(a[2]); return; }
        if (which == 4) { Object[] a = new String[1]; a[0] = new Object(); return; }
        Object missing = null;
        missing.hashCode();
    }
}"""}
PREFIX = 'Exception in thread "main" '
EXPECTED = ((0, '42\n', ''),
            (1, '', PREFIX + 'java.lang.IllegalArgumentException: nested\n'),
            (1, '', PREFIX + 'java.lang.NullPointerException\n'),
            (1, '', PREFIX + 'java.lang.ArrayIndexOutOfBoundsException: Index 2 out of bounds for length 1\n'),
            (1, '', PREFIX + 'java.lang.ArrayStoreException: java.lang.Object\n'),
            (1, '', PREFIX + 'java.lang.NullPointerException\n'))


def compilation():
    return compile_sources(SOURCE, entry_class="ThrowProbe", descriptor="(I)V")


def test_actual_java_calls_have_pass_marks_and_terminal_handle_route(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    program = compilation()
    text = str(program.module)
    exports = {method_symbol(*key) for key in program.emitted_class_methods
               if method_body_symbol(*key) in program.module.globals}
    assert len(exports) == 4
    assert "@llvm.pcc.unwind.landing" not in text
    lines = text.splitlines()
    report = method_symbol("java/lang/PccRuntime", "uncaught", "(Ljava/lang/Throwable;)V")
    leaf = method_body_symbol("ThrowProbe", "leaf", "(Ljava/lang/RuntimeException;)V")
    middle = method_body_symbol("ThrowProbe", "middle", "(Ljava/lang/RuntimeException;)V")
    marked = terminal = boundaries = 0
    caller = None
    for i, line in enumerate(lines):
        definition = re.search(r'^define .*@(pcc_java_[A-Za-z0-9_]+)\(', line)
        if definition:
            caller = definition.group(1)
        elif line.startswith('define '):
            caller = None
        if 'call ' not in line:
            continue
        target = re.search(r'@(pcc_java_[A-Za-z0-9_]+|__pcc_java_(?:component|store_check))\(', line)
        if not target:
            continue
        name = target.group(1)
        assert name not in exports, "internal Java call used a public ABI thunk"
        if name == report:
            assert '@__pcc_unwind(' in lines[i - 1]
            assert 'unreachable' in lines[i + 1]
            terminal += 1
        elif caller is not None and name == caller + '_body':
            assert '@llvm.pcc.unwind.site(i32 -1)' in lines[i - 1]
            assert 'tail call' not in line
            boundaries += 1
        else:
            assert '@llvm.pcc.unwind.site(i32 0)' in lines[i - 1], (line, lines[i - 1])
            marked += 1
    assert marked > 10 and terminal > 3 and boundaries == 4
    for name in (leaf, middle, '__pcc_java_component', '__pcc_java_store_check'):
        assert any('@' + name + '(' in line and 'call ' in line for line in lines)
    # Borrowed error receives a separate owned handle. The exact SSA owner is
    # passed both to the neutral walk and to the terminal report (never drop).
    leaf_body = text.split('define internal void @' + leaf + '(', 1)[1].split('\n}', 1)[0]
    walker = re.search(r'@__pcc_unwind\(ptr ([^,]+), ptr ([^)]+)\)', leaf_body)
    assert walker and '@__pcc_java_clone(' in leaf_body
    assert '@' + report + '(ptr ' + walker.group(1) + ')' in leaf_body
    assert '@llvm.frameaddress.p0(i32 0)' in leaf_body


def test_virtual_tables_and_internal_calls_name_private_bodies(monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    source = {'Dispatch.java': """class Root {
        int answer(){ return 1; }
    }
    class Child extends Root {
        int answer(){ return 42; }
    }
    class Dispatch {
        static int run(){ Root value = new Child(); return value.answer(); }
    }"""}
    program = compile_sources(source, entry_class='Dispatch')
    text = str(program.module)
    body = method_body_symbol('Child', 'answer', '()I')
    public = method_symbol('Child', 'answer', '()I')
    assert body in program.module.globals and public in program.module.globals
    assert program.module.globals[body].linkage == 'internal'
    assert program.module.globals[public].linkage != 'internal'
    # The vtable holds the private implementation, never the exported thunk.
    tables = [line for line in text.splitlines() if ' = private constant ' in line and '@' + body in line]
    assert tables and all('@' + public + ',' not in line and '@' + public + ']' not in line for line in tables)
    # Every published ABI retains exactly the same argument/result signature.
    for key in program.emitted_class_methods:
        private, exported = method_body_symbol(*key), method_symbol(*key)
        if private in program.module.globals:
            a, b = program.module.globals[private], program.module.globals[exported]
            assert a.function_type == b.function_type and a.linkage == 'internal' and b.linkage != 'internal'
            wrapper = b.render()
            assert '@llvm.pcc.unwind.site(i32 -1)' in wrapper and '@' + private + '(' in wrapper
            assert 'tail call' not in wrapper and 'pcc_rt_managed_' not in wrapper


@pytest.mark.parametrize('statement,message', [
    ('try { middle(new IllegalArgumentException()); } catch (Exception e) {}', 'checked catch'),
    ('try { middle(new IllegalArgumentException()); } finally {}', 'finally'),
    ('synchronized (new Object()) {}', 'shared exception unwinding or monitors'),
])
def test_unimplemented_exception_domains_stay_rejected(statement, message, monkeypatch):
    forbid_bytecode_or_external_owner(monkeypatch)
    text = {'Reject.java': 'class Reject { static Object object = new Object(); static void middle(RuntimeException e){throw e;} static int run(){'
            + statement + 'return 42;} }'}
    with pytest.raises(UnsupportedJava, match=message):
        compile_sources(text, entry_class='Reject')


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_actual_no_handler_throw_output_and_normal_ownership(tmp_path):
    executable = compile_and_link(SOURCE, 'ThrowProbe', tmp_path)
    for selector, expected in enumerate(EXPECTED):
        outcome = run_call(executable, selector)
        assert (outcome.status, outcome.output, outcome.errors) == expected
    repeated = run_call(executable, 0, rounds=3)
    assert repeated.status == 0 and repeated.growth == (0, 0)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if HOST == 'x86_64-unknown-linux-gnu' else 'requires Linux x86-64 for ELF marks')
def test_merged_weak_walker_and_real_return_address_marks(monkeypatch):
    from pcc.backend.elf_x86_64 import STB_WEAK, emit_relocatable, parse_relocatable
    from pcc.backend.relocatable_merge import merge_elf_objects
    from pcc.ir.unwinding import support_object

    forbid_bytecode_or_external_owner(monkeypatch)
    program = compilation()
    obj = parse_relocatable(program.emit_object())
    walker = [s for s in obj.symbols if s.name == '__pcc_unwind' and s.section_index != 0]
    assert len(walker) == 1 and walker[0].binding == STB_WEAK
    # Match exact per-caller/target multiplicities, including public ABI
    # thunks whose call must be unmarked and must physically return.
    report = method_symbol('java/lang/PccRuntime', 'uncaught', '(Ljava/lang/Throwable;)V')
    expected = Counter()
    caller = None
    for i, line in enumerate(str(program.module).splitlines()):
        definition = re.search(r'^define .*@([A-Za-z0-9_]+)\(', line)
        if definition:
            caller = definition.group(1)
        if 'call ' in line and caller:
            target = re.search(r'@(pcc_java_[A-Za-z0-9_]+|__pcc_java_(?:component|store_check))\(', line)
            if target:
                name = target.group(1)
                kind = 'terminal' if name == report else 'boundary' if name == caller + '_body' else 'pass'
                expected[caller, name, kind] += 1
    def logical(name):
        scoped = re.fullmatch(r'__pccmod_[0-9a-f]+_(.*)', name)
        return scoped.group(1) if scoped else name

    def marks(artifact):
        actual = Counter()
        addresses = []
        for index, section in enumerate(artifact.sections, 1):
            if section.name != '.text':
                continue
            relocations = {r.offset for r in section.relocations}
            functions = [(s.value, s.value + s.size, logical(s.name)) for s in artifact.symbols
                         if s.section_index == index and s.type == 2 and s.size]
            targets = {start: name for start, _, name in functions}
            def check(name, insn, at, mark, relocation=False):
                name = logical(name)
                caller = next((n for start, end, n in functions if start <= insn < end), None)
                if caller is None:
                    return
                kind = 'terminal' if name == report else 'boundary' if name == caller + '_body' else 'pass'
                key = caller, name, kind
                if key not in expected:
                    return
                correct = (mark[:2] == bytes.fromhex('0f0b') if kind == 'terminal' else
                           not mark.startswith(bytes.fromhex('85e4')) if kind == 'boundary' else
                           mark == bytes.fromhex('85e490'))
                if relocation:
                    assert correct, (key, mark.hex())
                if correct:
                    actual[key] += 1
                    addresses.append((key, index, at))
            for relocation in section.relocations:
                at = relocation.offset
                if at > 0 and section.data[at - 1] == 0xe8:
                    check(artifact.symbols[relocation.symbol_index].name, at - 1, at + 4,
                          section.data[at + 4:at + 7], True)
            for at in range(len(section.data) - 5):
                if section.data[at] != 0xe8 or at + 1 in relocations:
                    continue
                target = at + 5 + int.from_bytes(section.data[at + 1:at + 5], 'little', signed=True)
                if target in targets:
                    check(targets[target], at, at + 5, section.data[at + 5:at + 8])
        assert actual == expected, (expected - actual, actual - expected)
        return addresses
    addresses = marks(obj)
    assert sum(expected.values()) > 100
    leaf = method_body_symbol('ThrowProbe', 'leaf', '(Ljava/lang/RuntimeException;)V')
    assert any(name == leaf and kind == 'pass' for _, name, kind in expected)
    assert any(name == report and kind == 'terminal' for _, name, kind in expected)
    assert sum(count for (_, _, kind), count in expected.items() if kind == 'boundary') == 4
    assert any(name == '__pcc_java_component' for _, name, _ in expected)
    assert any(name == '__pcc_java_store_check' for _, name, _ in expected)
    # Negative controls mutate already proven real machine return addresses:
    # lost pass, accidentally marked terminal report, or marked ABI boundary.
    for kind, marker in (('pass', bytes.fromhex('85e4cc')), ('terminal', bytes.fromhex('85e490')),
                         ('boundary', bytes.fromhex('85e490'))):
        _, index, at = next(row for row in addresses if row[0][2] == kind)
        sections = list(obj.sections)
        original = sections[index - 1]
        sections[index - 1] = replace(original, data=original.data[:at] + marker + original.data[at + len(marker):])
        with pytest.raises(AssertionError):
            marks(replace(obj, sections=tuple(sections)))
    # Duplicate copies of the neutral weak owner resolve without a second
    # strong definition or a host tool; the merged symbol remains weak.
    merged = parse_relocatable(emit_relocatable(merge_elf_objects([obj, parse_relocatable(support_object('x86_64-unknown-linux-gnu'))])))
    selected = [s for s in merged.symbols if s.name == '__pcc_unwind' and s.section_index != 0]
    assert len(selected) == 1 and selected[0].binding == STB_WEAK
