"""Restricted proof of the exact-False default route, not a general optimizer."""
import ast
import copy

FLAG = 'owned_matcher_only'
SCRATCH = {'sparse_positions', 'sparse_cursor', 'scan'}
# The optional necessary-window summary (7f919cd91). Its default None route
# must reduce to the frozen matcher: the mask is replaced by None, and its
# private retained-run and dirty-span locals must prove dead and vanish.
MASK = 'window_mask'
MASK_SCRATCH = ('retained_start', 'dirty_start')
# The native window scan (dc4d62d02) runs only with a mask: its route flag
# must start False on the default route and be rebound only to False.
NATIVE = 'native_sparse'

def _bool(node):
    return isinstance(node, ast.Constant) and type(node.value) is bool

def _none(node):
    return isinstance(node, ast.Constant) and node.value is None

class _DefaultFalse(ast.NodeTransformer):
    def visit_Name(self, node):
        if node.id == FLAG:
            assert isinstance(node.ctx, ast.Load), 'default flag is assigned'
            return ast.copy_location(ast.Constant(False), node)
        return node

    def visit_UnaryOp(self, node):
        node = self.generic_visit(node)
        if isinstance(node.op, ast.Not) and _bool(node.operand):
            return ast.copy_location(ast.Constant(not node.operand.value), node)
        return node

    def visit_Compare(self, node):
        node = self.generic_visit(node)
        if (len(node.ops) == 1 and isinstance(node.ops[0], ast.IsNot)
                and _bool(node.left) and _bool(node.comparators[0])):
            return ast.copy_location(ast.Constant(node.left.value is not node.comparators[0].value), node)
        if (len(node.ops) == 1 and isinstance(node.ops[0], (ast.Is, ast.IsNot))
                and _none(node.left) and _none(node.comparators[0])):
            return ast.copy_location(ast.Constant(isinstance(node.ops[0], ast.Is)), node)
        return node

    def visit_BoolOp(self, node):
        # Visit in source order. Never discard an unknown prefix: its calls,
        # comparisons and truth conversions must still execute.
        values = []
        for original in node.values:
            value = self.visit(original)
            if _bool(value):
                stopping = (isinstance(node.op, ast.And) and not value.value) or (
                    isinstance(node.op, ast.Or) and value.value)
                if stopping:
                    if not values:
                        return ast.copy_location(ast.Constant(value.value), node)
                    values.append(value)
                    break
                # A leading/intermediate neutral constant has no side effects.
                # A final neutral constant must remain: it determines the value.
                if original is node.values[-1]:
                    values.append(value)
            else:
                values.append(value)
        if not values:
            return ast.copy_location(ast.Constant(isinstance(node.op, ast.And)), node)
        if len(values) == 1:
            return ast.copy_location(values[0], node)
        node.values = values
        return node

    def visit_IfExp(self, node):
        test = self.visit(node.test)
        if _bool(test):
            return self.visit(node.body if test.value else node.orelse)
        node.test = test
        node.body = self.visit(node.body)
        node.orelse = self.visit(node.orelse)
        return node

    def visit_If(self, node):
        test = self.visit(node.test)
        if _bool(test):
            result = []
            for stmt in node.body if test.value else node.orelse:
                visited = self.visit(stmt)
                if isinstance(visited, list): result.extend(visited)
                elif visited is not None: result.append(visited)
            return result
        node.test = test
        # NodeTransformer handles flattening nested replacement statement lists.
        for field in ('body', 'orelse'):
            result = []
            for stmt in getattr(node, field):
                visited = self.visit(stmt)
                if isinstance(visited, list): result.extend(visited)
                elif visited is not None: result.append(visited)
            setattr(node, field, result)
        return node


class _MaskNone(_DefaultFalse):
    """Fold the window mask's None default; the flag stays symbolic."""

    def visit_Name(self, node):
        if node.id == MASK:
            assert isinstance(node.ctx, ast.Load), 'window mask is assigned'
            return ast.copy_location(ast.Constant(None), node)
        return node


class _RetainedNegative(ast.NodeTransformer):
    """retained_start starts at -1 and is rebound only under >= 0 guards."""

    def visit_Compare(self, node):
        node = self.generic_visit(node)
        if (len(node.ops) == 1 and isinstance(node.left, ast.Name)
                and node.left.id == MASK_SCRATCH[0]
                and isinstance(node.comparators[0], ast.Constant)
                and node.comparators[0].value == 0 and type(node.comparators[0].value) is int):
            if isinstance(node.ops[0], ast.GtE):
                return ast.copy_location(ast.Constant(False), node)
            if isinstance(node.ops[0], ast.Lt):
                return ast.copy_location(ast.Constant(True), node)
        return node


def _is_minus_one(node):
    return (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub)
            and isinstance(node.operand, ast.Constant) and node.operand.value == 1
            and type(node.operand.value) is int)


def _pure_dirty_value(node):
    # -1 or len(p.output): no call with effects, no other name.
    if _is_minus_one(node):
        return True
    return ast.dump(node, include_attributes=False) == ast.dump(
        ast.parse('len(p.output)', mode='eval').body, include_attributes=False)


def _assigns(stmt, name):
    if isinstance(stmt, ast.AnnAssign):
        return isinstance(stmt.target, ast.Name) and stmt.target.id == name
    return (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == name)


def _drop_statements(body, drop):
    result = []
    for stmt in body:
        if drop(stmt):
            continue
        for field in ('body', 'orelse', 'finalbody'):
            if isinstance(getattr(stmt, field, None), list):
                setattr(stmt, field, _drop_statements(getattr(stmt, field), drop))
        for handler in getattr(stmt, 'handlers', ()):
            handler.body = _drop_statements(handler.body, drop)
        result.append(stmt)
    return result


def _dead_dirty(stmt):
    name = MASK_SCRATCH[1]
    if _assigns(stmt, name):
        return stmt.value is not None and _pure_dirty_value(stmt.value)
    if isinstance(stmt, ast.If) and not stmt.orelse and stmt.body:
        test = stmt.test
        return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
                and test.left.id == name and len(test.ops) == 1
                and isinstance(test.ops[0], ast.Lt)
                and isinstance(test.comparators[0], ast.Constant)
                and test.comparators[0].value == 0
                and all(_assigns(s, name) and _pure_dirty_value(s.value) for s in stmt.body))
    return False


def _drop_false_local(function, name):
    """Fold a bool local that the default route binds only to False.

    Its one annotated initializer must already fold to False and every other
    binding must be ``name = False``; any other binding form (unpacking,
    augmented, walrus, loop or with target, del) is an assertion. Loads
    become False, the bindings vanish and the branches they guard fold away.
    """
    inits = [n for n in ast.walk(function) if isinstance(n, ast.AnnAssign)
             and isinstance(n.target, ast.Name) and n.target.id == name]
    if not inits:
        return function
    assert len(inits) == 1 and _bool(inits[0].value) and inits[0].value.value is False, \
        'native window route is not off by default'
    rebinds = [n for n in ast.walk(function) if isinstance(n, ast.Assign) and len(n.targets) == 1
               and isinstance(n.targets[0], ast.Name) and n.targets[0].id == name]
    assert all(_bool(n.value) and n.value.value is False for n in rebinds), \
        'native window route is rebound to a value other than False'
    stores = [n for n in ast.walk(function) if isinstance(n, ast.Name) and n.id == name
              and not isinstance(n.ctx, ast.Load)]
    assert len(stores) == 1 + len(rebinds), 'native window route has another binding'
    bindings = set(map(id, inits + rebinds))
    function.body = _drop_statements(function.body, lambda s: id(s) in bindings)

    class _Fold(_MaskNone):
        def visit_Name(self, node):
            if node.id == name:
                return ast.copy_location(ast.Constant(False), node)
            return super().visit_Name(node)

    return _Fold().visit(function)


def strip_window_mask(function):
    """Reduce an optional window-mask parameter to the frozen default route.

    Returns a copy without the parameter. Every trace of the mask and its two
    private locals must be removed by proof; any survivor is an assertion.
    """
    function = copy.deepcopy(function)
    args = function.args
    names = [a.arg for a in args.args]
    if MASK not in names:
        return function
    assert names[-1] == MASK and len(args.defaults) >= 1 and _none(args.defaults[-1])
    assert not any(isinstance(n, ast.Name) and n.id == MASK and not isinstance(n.ctx, ast.Load)
                   for n in ast.walk(function)), 'window mask is assigned'
    args.args.pop(); args.defaults.pop()
    function = _MaskNone().visit(function)
    retained = MASK_SCRATCH[0]
    inits = [n for n in ast.walk(function) if isinstance(n, ast.AnnAssign)
             and isinstance(n.target, ast.Name) and n.target.id == retained]
    assert len(inits) == 1 and _is_minus_one(inits[0].value), 'retained run is not off by default'
    function = _RetainedNegative().visit(function)
    function = _MaskNone().visit(function)
    function.body = _drop_statements(function.body, lambda s: s is inits[0])
    function.body = _drop_statements(function.body, _dead_dirty)
    function = _drop_false_local(function, NATIVE)
    assert not any(isinstance(n, ast.Name) and n.id in MASK_SCRATCH + (MASK, NATIVE)
                   for n in ast.walk(function)), 'default route retains window-mask machinery'
    return ast.fix_missing_locations(function)


def specialize_default(function):
    function = strip_window_mask(function)
    args = function.args
    assert not args.posonlyargs and not args.kwonlyargs and args.vararg is None and args.kwarg is None
    assert [a.arg for a in args.args] == ['fragments', 'semantics', 'span', 'mode', FLAG]
    assert all(a.annotation is None for a in args.args[:4])
    assert isinstance(args.args[-1].annotation, ast.Name) and args.args[-1].annotation.id == 'bool'
    assert isinstance(args.args[-1].annotation.ctx, ast.Load)
    assert len(args.defaults) == 1 and _bool(args.defaults[0]) and args.defaults[0].value is False
    assert not function.decorator_list and function.returns is None
    assert not any(isinstance(n, ast.Name) and n.id == FLAG and not isinstance(n.ctx, ast.Load)
                   for n in ast.walk(function)), 'default flag is assigned'
    args.args.pop(); args.defaults.clear()
    function = _DefaultFalse().visit(function)
    assert not any(isinstance(n, ast.Name) and n.id in SCRATCH | {FLAG}
                   for n in ast.walk(function)), 'default route retains private machinery'
    return ast.fix_missing_locations(function)


def _same(node, source):
    return ast.dump(node, include_attributes=False) == ast.dump(ast.parse(source).body[0], include_attributes=False)

def _project_exact_flat_fallback(tree, function):
    scope = function.body[1]
    old = 'if not changed and fragments.spans.length(span) == len(p.ids):\n    result = fragments.new_fragment()\n    fragments.extend_fragment(result, span)\n    return result'
    if _same(scope.body[-2], old):
        return
    new = 'if not changed and _typed_span_length(fragments, span) == len(p.ids):\n    return _typed_unchanged_span(fragments, span)'
    assert _same(scope.body[-2], new)
    expected = {
        '_typed_span_length': """def _typed_span_length(fragments, span):
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_span_length
        return flat_span_length(fragments, span)
    return fragments.spans.length(span)""",
        '_typed_unchanged_span': """def _typed_unchanged_span(fragments, span):
    if sys.implementation.name == "cpython":
        from .self_backend_aarch64_host_flat_sequence import flat_alias
        return flat_alias(fragments, span)
    result = fragments.new_fragment()
    fragments.extend_fragment(result, span)
    return result""",
    }
    for name, body in expected.items():
        nodes = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name]
        assert len(nodes) == 1 and nodes[0] in tree.body and _same(nodes[0], body)
        assert not any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)) for n in ast.walk(tree))
        assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) and any((a.asname or a.name.split('.')[0]) == name for a in n.names) for n in ast.walk(tree))
    from pathlib import Path
    host_source = (Path(__file__).resolve().parents[2] / 'pcc/backend/self_backend_aarch64_host_flat_sequence.py').read_text()
    host_tree = ast.parse(host_source)
    guards = [n for n in host_tree.body if isinstance(n, ast.If) and ast.unparse(n.test) == "sys.implementation.name == 'cpython'"]
    assert len(guards) == 1 and not guards[0].orelse
    host_expected = {
        'flat_span_length': """def flat_span_length(fragments, span):
    if type(span) is FlatReference:
        span.owner._require(span)
        return span.length
    return fragments.spans.length(span)""",
        'flat_alias': """def flat_alias(fragments, span):
    if type(span) is FlatReference:
        return span.owner.alias(span)
    result = fragments.new_fragment()
    fragments.extend_fragment(result, span)
    return result""",
    }
    for name, body in host_expected.items():
        nodes = [n for n in ast.walk(host_tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.name == name]
        assert len(nodes) == 1 and nodes[0] in guards[0].body and _same(nodes[0], body)
        assert not any(isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del)) for n in ast.walk(host_tree))
    # Only the verified non-flat helper branches are projected; the historical
    # snapshot validator and full frozen AST comparison remain unchanged.
    scope.body[-2] = ast.parse(old).body[0]


def _validate_snapshot_projection(function):
    # The historical stripper is intentionally retained, but its broader
    # matching rules must never erase unrelated statements or side effects.
    writes = [n for n in ast.walk(function) if isinstance(n, ast.Name)
              and n.id == 'changed' and isinstance(n.ctx, (ast.Store, ast.Del))]
    assert len(writes) == 2
    assert len(function.body) == 2 and isinstance(function.body[1], ast.Try)
    scope = function.body[1]
    assert _same(scope.body[0], 'changed = False')
    loops = [n for n in scope.body if isinstance(n, ast.While)
             and ast.dump(n.test) == ast.dump(ast.parse('index < len(p.ids)', mode='eval').body)]
    assert len(loops) == 1
    commits = [n for n in loops[0].body if isinstance(n, ast.If)
               and isinstance(n.test, ast.Name) and n.test.id == 'consumed']
    assert len(commits) == 1 and _same(commits[0].body[0], 'changed = True')
    expected = ast.parse('if not changed and fragments.spans.length(span) == len(p.ids):\n    result = fragments.new_fragment()\n    fragments.extend_fragment(result, span)\n    return result').body[0]
    assert ast.dump(scope.body[-2], include_attributes=False) == ast.dump(expected, include_attributes=False)
    assert _same(scope.body[-1], 'return p.finish()')


def _reject_rebinding(tree):
    assert not any(isinstance(n, ast.Name) and n.id == '_run'
                   and isinstance(n.ctx, (ast.Store, ast.Del)) for n in ast.walk(tree))
    assert sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
               and n.name == '_run' for n in ast.walk(tree)) == 1
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            assert all((alias.asname or alias.name.split('.')[0]) != '_run' for alias in node.names)
            assert all(alias.name != '*' for alias in node.names)


def assert_frozen_default(source_text, frozen_test_text, *, corrected=False, runtime_function=None):
    tree = ast.parse(source_text)
    _reject_rebinding(tree)
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_run']
    assert len(functions) == 1
    if runtime_function is not None:
        import inspect
        assert inspect.isfunction(runtime_function) and runtime_function.__name__ == '_run'
        assert runtime_function.__code__.co_firstlineno == functions[0].lineno
        assert type(runtime_function.__defaults__) is tuple and len(runtime_function.__defaults__) in (1, 2)
        assert runtime_function.__defaults__[0] is False and runtime_function.__kwdefaults__ is None
        assert len(runtime_function.__defaults__) == 1 or runtime_function.__defaults__[1] is None
        from types import CodeType
        module_code = compile(source_text, runtime_function.__code__.co_filename, 'exec', dont_inherit=True)
        expected_codes = [value for value in module_code.co_consts
                          if isinstance(value, CodeType) and value.co_name == '_run']
        assert len(expected_codes) == 1 and runtime_function.__code__ == expected_codes[0]
    restored = specialize_default(functions[0])
    _project_exact_flat_fallback(tree, restored)
    _validate_snapshot_projection(restored)
    frozen = ast.parse(frozen_test_text)
    original_test = next(n for n in frozen.body if isinstance(n, ast.FunctionDef)
                         and n.name == 'test_frozen_oracle_is_exact_except_for_noop_publication')
    strip = next(n for n in original_test.body if isinstance(n, ast.ClassDef) and n.name == 'StripSnapshot')
    namespace = {'ast': ast}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[copy.deepcopy(strip)], type_ignores=[])),
                 '<unchanged frozen StripSnapshot>', 'exec'), namespace)
    restored = namespace['StripSnapshot']().visit(restored)
    restored.name = '_legacy_run'
    legacy_source = next(ast.literal_eval(n.value) for n in frozen.body if isinstance(n, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == '_LEGACY_RUN_SOURCE' for t in n.targets))
    expected = ast.parse(legacy_source).body[0]
    if corrected:
        from tests.python.frozen_safety_deltas import corrected_frozen
        expected = corrected_frozen(legacy_source)
    assert ast.dump(restored, include_attributes=False) == ast.dump(expected, include_attributes=False)
