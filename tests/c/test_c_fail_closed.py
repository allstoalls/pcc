import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator, CodegenError, SemanticError
from pcc.frontends.c.parse.c_parser import CParser


def _generate(source: str) -> str:
    generator = CCodeGenerator()
    generator.generate_code(CParser().parse(source))
    return str(generator.module)


@pytest.mark.parametrize("operand", ["(void *)number", "(void *)(long)p", "make()"])
def test_pointer_slot_requires_addressable_pointer_storage(operand):
    source = f"""
        void *make(void);
        void **select_slot(void *p, long number) {{
            return __builtin_pcc_pointer_slot({operand});
        }}
    """
    with pytest.raises(CodegenError, match="pointer slot|address-only lvalue"):
        _generate(source)


def test_pointer_slot_does_not_change_c_address_of():
    with pytest.raises(CodegenError, match="address-only lvalue"):
        _generate("void **f(char *p) { return &((void *)p); }")


def test_slot_value_selects_read_or_storage_before_emission():
    declarations = "int read_item(void); int *array(void); int index(void);"
    expression = "__builtin_pcc_slot_value(read_item(), array()[index()])"
    read = _generate(declarations + "int f(void) { return " + expression + "; }")
    address = _generate(declarations + "int *f(void) { return &" + expression + "; }")
    def calls(ir, name):
        return sum("call " in line and name in line for line in ir.splitlines())
    assert [calls(read, f) for f in ("read_item", "array", "index")] == [1, 0, 0]
    assert [calls(address, f) for f in ("read_item", "array", "index")] == [0, 1, 1]
    with pytest.raises(CodegenError, match="address-only lvalue"):
        _generate("int g(void); int *f(void) { return &__builtin_pcc_slot_value(1, g()); }")
    with pytest.raises(CodegenError, match="read and a stored slot"):
        _generate("int f(void) { return __builtin_pcc_slot_value(1); }")


def test_static_assert_rejects_nonconstant_condition_instead_of_disappearing():
    source = """
        int runtime_value(void) { return 1; }
        _Static_assert(runtime_value(), "must be constant");
        int main(void) { return 0; }
    """

    with pytest.raises(SemanticError, match="_Static_assert condition"):
        _generate(source)


def test_global_array_rejects_nonconstant_element_instead_of_zero_filling():
    source = """
        int runtime_value(void) { return 1; }
        static int values[1] = {runtime_value()};
        int main(void) { return values[0]; }
    """

    with pytest.raises(ValueError, match="compile-time constant"):
        _generate(source)


def test_static_definition_settles_an_implicit_use_on_one_symbol():
    """A `static` helper used before its definition must keep call and body on
    the same symbol.

    pcc's own C inliner lowers a wrapper body at an earlier call site, so a
    `static` helper defined further down the file is used before its
    declaration is reached. Settling that fabricated record by renaming the
    definition to the internal symbol left the early calls pointing at an
    undefined external name (py_obj.c's
    pcc_gc_store_plan_commit_locked_impl made every pcc-C runtime archive
    unlinkable).
    """
    module = _generate(
        """
        int use(void) { return helper(1); }
        static int helper(int x) { return x + 1; }
        int main(void) { return use() == 2 ? 0 : 1; }
        """
    )

    assert "define internal i32 @helper(" in module
    assert "call i32 (i32) @helper(" in module
    assert "declare i32 @helper(" not in module


def test_extern_declaration_before_static_definition_conflicts():
    """An explicit declaration settles the name; a later `static` conflicts.

    Only a fabricated use may be settled. Once the source has declared the
    function with external linkage, a `static` definition is the same
    constraint violation cc reports.
    """
    with pytest.raises(SemanticError, match="conflicting linkage"):
        _generate(
            """
            int use(void) { return helper(1); }
            extern int helper(int);
            static int helper(int x) { return x + 1; }
            int main(void) { return use(); }
            """
        )


def test_static_definition_after_extern_declaration_conflicts():
    with pytest.raises(SemanticError, match="conflicting linkage"):
        _generate(
            """
            extern int helper(int);
            static int helper(int x) { return x + 1; }
            int main(void) { return helper(0); }
            """
        )
