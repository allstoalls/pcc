"""py_class.py and the four modules split off it stay one unit.

Runtime modules cannot import each other: a function of another module is an
extern declaration and a shared constant is written out again. These checks
keep both in step with their definitions.
"""
import ast

from py_class_sources import PY_CLASS_MODULES, RUNTIME_PY

from pcc.frontends.python.owned_runtime_build import runtime_modules


def _trees():
    return {name: ast.parse((RUNTIME_PY / (name + ".py")).read_text(encoding="utf-8")) for name in PY_CLASS_MODULES}


def _assignments(tree):
    return {node.targets[0].id: node.value for node in tree.body if isinstance(node, ast.Assign)}


def _is_call(node, name):
    return isinstance(node, ast.Call) and getattr(node.func, "id", None) == name


def test_the_archive_builds_every_module():
    assert set(PY_CLASS_MODULES) <= set(runtime_modules(str(RUNTIME_PY.parent), "arm64-apple-darwin"))


def test_repeated_constants_agree():
    values = {}
    for name, tree in _trees().items():
        for constant, value in _assignments(tree).items():
            if not _is_call(value, "extern"):
                values.setdefault(constant, {})[name] = ast.unparse(value)
    different = {constant: found for constant, found in values.items() if len(set(found.values())) > 1}
    assert not different


def test_each_function_has_one_definition_and_matching_declarations():
    trees = _trees()
    definitions = {}
    for name, tree in trees.items():
        for node in tree.body:
            if isinstance(node, ast.FunctionDef):
                assert node.name not in definitions, f"{node.name} is in {definitions.get(node.name)} and {name}"
                symbols = [ast.literal_eval(d.args[0]) for d in node.decorator_list if _is_call(d, "c_abi_export")]
                definitions[node.name] = (name, symbols, node.args)
    checked = 0
    for name, tree in trees.items():
        for declared, value in _assignments(tree).items():
            if not _is_call(value, "extern") or declared not in definitions:
                continue
            home, symbols, arguments = definitions[declared]
            assert home != name, f"{name} declares its own {declared}"
            assert ast.literal_eval(value.args[0]) in symbols
            assert len(value.args[1].elts) == len(arguments.args), declared
            checked += 1
    assert checked > 100
