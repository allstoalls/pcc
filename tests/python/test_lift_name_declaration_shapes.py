"""The owned parser/lift boundary must honor the typed AST's tuple fields."""
from pcc.frontends.python import py_ast as pa, py_parse as pp
from pcc.frontends.python.builtin_function_values import module_bound_names
from pcc.frontends.python.py_lift import lift_module


def test_global_and_nonlocal_names_are_immutable_tuples():
    source = '''\ndef outer():
    local = 1
    other = 2
    def inner():
        global shared, another
        nonlocal local, other
        local = shared
    return inner
'''
    module = lift_module(pp.parse(source, filename="bindings.py"), "bindings.py", "bindings")
    outer = module.body[0]
    assert isinstance(outer, pa.FuncDef)
    inner = next(stmt for stmt in outer.body if isinstance(stmt, pa.FuncDef))
    global_decl = inner.body[0]
    nonlocal_decl = inner.body[1]
    assert isinstance(global_decl, pa.Global)
    assert isinstance(nonlocal_decl, pa.Nonlocal)
    assert type(global_decl.names) is tuple
    assert type(nonlocal_decl.names) is tuple
    assert global_decl.names == ("shared", "another")
    assert nonlocal_decl.names == ("local", "other")
    assert module_bound_names(module.body) == {"outer", "shared", "another"}
