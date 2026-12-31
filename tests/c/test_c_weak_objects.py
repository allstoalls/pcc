"""GNU weak object definitions in the owned C path.

GCC manual, "Common Variable Attributes" (weak): the object is a weak symbol
that a strong definition elsewhere overrides, so no use may read the value of
its initializer at compile time. The IR carries ``weak``; the self backend
lowers it to the same weak symbol as C++'s ``weak_odr`` objects.
Undefined weak references remain an explicit gap.
"""
import itertools
import os
import re
import shutil
import subprocess
import sys

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

WEAK = r'''
#define WEAK __attribute__((weak))
struct s { int a, b; const char *n; };
WEAK int plain = 1; int WEAK tentative; WEAK const int fixed = 5; __attribute__((weak, used)) int zeros[4];
extern int later WEAK; int later = 7; int earlier = 8; extern int earlier WEAK; WEAK struct s rec = {1, 2, "weak"};
WEAK int *address = &plain; WEAK _Thread_local int each = 3; WEAK double real = 1.5; WEAK _Alignas(32) char wide[3] = "ab";
int kept WEAK = 11; WEAK const char *const names[2] = {"x", "y"};
int here(void) { return plain + tentative * 2 + fixed * 3 + zeros[3] + later + earlier + rec.a + rec.b * 4 + rec.n[0] + *address + each + (int)(real * 2) + wide[1] + kept + names[1][0]; }
'''
STRONG = r'''
#include <stdio.h>
struct s { int a, b; const char *n; };
int plain = 100, tentative = 200; const int fixed = 300; int zeros[4] = {1, 2, 3, 4}; int later = 400; __attribute__((weak)) int earlier = 8;
struct s rec = {10, 20, "Strong"}; _Thread_local int each = 30; double real = 2.5; const char *const names[2] = {"p", "q"};
extern int kept;
int here(void);
int main(void) { printf("%d %d\n", here(), kept); return 0; }
'''
# upb's linker array (upb/port/def.inc): each unit has the same weak empty element.
ARRAY = r'''
typedef struct { int number; int tag; } item;
#define APPEND __attribute__((retain, used, section("__DATA,__wa_items")))
extern const item start __asm("section$start$__DATA$__wa_items");
extern const item stop __asm("section$end$__DATA$__wa_items");
APPEND __attribute__((weak, used)) item empty_item[1];
APPEND static item mine = {3, 30};
int items(void) { int n = 0; for (const item *p = &start; p < &stop; p++) n += p->number * 100 + p->tag; return n; }
'''
OTHER_ELEMENTS = r'''
typedef struct { int number; int tag; } item;
__attribute__((used, section("__DATA,__wa_items"))) __attribute__((weak, used)) item empty_item[1];
__attribute__((used, section("__DATA,__wa_items"))) static item second = {4, 50};
int printf(const char *, ...);
int items(void);
int main(void) { printf("%d\n", items()); return 0; }
'''
TARGETS = ("arm64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu")


def reference_compiler():
    return shutil.which(os.environ.get("PCC_C_REFERENCE", "cc"))


def _units(source, target=None):
    evaluator = CEvaluator(backend="self", target_triple=target) if target else CEvaluator(backend="self")
    return evaluator.compile_translation_units([TranslationUnit("weak.c", "", source)], use_system_cpp=False,
                                               use_compile_cache=False, frontend_opt_level=2)[0]


def _outputs(sources, tmp_path):
    """What each mix of the reference compiler's objects and pcc's prints."""
    for index, source in enumerate(sources):
        unit = tmp_path / f"unit{index}.c"
        unit.write_text(source)
        for name, command in (
            ("reference", [reference_compiler(), "-std=gnu11", "-w", "-c", str(unit)]),
            ("pcc", [sys.executable, "-m", "pcc", "--backend=self", "--emit-obj"]),
        ):
            output = str(tmp_path / f"{name}{index}.o")
            command += ["-o", output] if name == "reference" else [output, str(unit)]
            built = subprocess.run(command, capture_output=True, text=True, timeout=600)
            assert built.returncode == 0, built.stderr
    printed = {}
    for mix in itertools.product(("reference", "pcc"), repeat=len(sources)):
        binary = tmp_path / "-".join(mix)
        linked = subprocess.run([reference_compiler(), *[str(tmp_path / f"{name}{index}.o")
                                                         for index, name in enumerate(mix)], "-o", str(binary)],
                                capture_output=True, text=True, timeout=60)
        assert linked.returncode == 0, linked.stderr
        printed[mix] = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30).stdout
    return set(printed.values())


@pytest.mark.integration
# pcc writes an object for the platform's own linker on Darwin.
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
# no reference C compiler
@pytest.mark.pcc_gate(probe=lambda: reference_compiler() is not None)
@pytest.mark.parametrize("sources,expected", [((WEAK, STRONG), "2342 11\n"), ((ARRAY, OTHER_ELEMENTS), "780\n")],
                         ids=["objects", "linker-array"])
def test_strong_definitions_win_in_every_mix_of_objects(sources, expected, tmp_path):
    assert _outputs(sources, tmp_path) == {expected}


@pytest.mark.parametrize("target", TARGETS)
def test_weak_objects_are_weak_definitions_of_the_target(target):
    source = WEAK if "apple" in target else re.sub("WEAK _Thread_local", "_Thread_local", WEAK)
    _name, ir_text, _return_type, definitions = _units(source, target)
    rows = {line.split(" = ")[0][1:]: line for line in ir_text.splitlines() if re.match(r"@\w+ = ", line)}
    for name in ("plain", "tentative", "fixed", "zeros", "later", "earlier", "rec", "address", "real", "wide", "kept", "names"):
        assert " = weak " in rows[name], rows[name]
        assert ("weak object", name, name) in definitions


@pytest.mark.parametrize("source,message", [
    ("extern int maybe __attribute__((weak)); int main(void) { return &maybe != 0; }", "weak reference"),
    ("static int s __attribute__((weak)) = 1; int main(void) { return s; }", "must be public"),
    ("int main(void) { static int s __attribute__((weak)) = 1; return s; }", "GNU attribute 'weak'"),
    ("struct s { int m __attribute__((weak)); }; int main(void) { return 0; }", "GNU attribute 'weak'"),
], ids=["undefined", "static", "local", "member"])
def test_other_uses_of_weak_on_an_object_are_rejected(source, message):
    with pytest.raises(CodegenError, match=message):
        _units(source)
