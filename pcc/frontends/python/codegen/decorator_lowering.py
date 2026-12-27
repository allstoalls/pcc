"""Decorator helper lowering for Layer-1 Python codegen."""
from __future__ import annotations

from pcc.frontends.python.py_ast import Assign, Attr, Call, Name, StrLit, TupleExpr
from pcc.frontends.python.pipeline_exports import module_import_origins


_NOOP_DECORATOR_QUALIFIED = frozenset(
    {
        "click.command",
        "click.option",
        "click.argument",
        "click.pass_context",
        "click.group",
        "click.pass_obj",
        "dataclasses.dataclass",
        "pytest.fixture",
        "pytest.mark.parametrize",
        "pytest.mark.integration",
        "pytest.mark.skip",
        "pytest.mark.skipif",
        "pcc.test_runner.fixture",
        "pcc.test_runner.parametrize",
    }
)

_NOOP_DECORATOR_BARE = frozenset(
    {
        "dataclass",
        "fixture",
        "parametrize",
    }
)


# The decorators _decorator_c_abi_export_symbol reads: compile-time ABI
# markers, never applied at run time.
C_ABI_EXPORT_DECORATORS = frozenset(
    {
        "c_abi_export",
        "pcc.extern.c_abi_export",
        "extern.c_abi_export",
        "c_abi_variadic_export",
        "pcc.extern.c_abi_variadic_export",
        "extern.c_abi_variadic_export",
        "c_abi_typed_export",
        "pcc.extern.c_abi_typed_export",
        "extern.c_abi_typed_export",
    }
)


def names_another_module(name: str, body) -> bool:
    """Whether the module ``body`` imports the no-op decorator ``name`` from
    elsewhere, as ``import my_pytest as pytest`` does.

    Such a name is an ordinary decorator, which runs.
    """
    root = name.split(".", 1)[0]
    if root == name and name not in ("fixture", "parametrize"):
        return False
    origin = module_import_origins(body).get(root)
    if origin is None:
        return False
    if root == name:
        return origin[0] not in ("pytest", "pcc.test_runner")
    return origin[0] != root or origin[1] != ""


def lowered_at_declaration(name: str, body) -> bool:
    """Whether function declaration lowers an imported or builtin decorator.

    ``name`` is its dotted spelling in a module with the statements ``body``.
    These are the C-ABI exports, pcc's continuation factory and
    transparent-call marker, and the names _decorator_is_noop_whitelist
    compiles as no-ops. Hoisting applies every other decorator of a nested def
    where the def executes.
    """
    return (
        name in C_ABI_EXPORT_DECORATORS
        or name.endswith("continuation_factory")
        or name.endswith("transparent_call")
        or ((name in _NOOP_DECORATOR_QUALIFIED or name in _NOOP_DECORATOR_BARE)
            and not names_another_module(name, body))
    )


class DecoratorLoweringMixin:
    def _decorator_root_name(self, dec) -> str | None:
        if isinstance(dec, Name):
            return dec.ident
        if isinstance(dec, Attr):
            try:
                cur = dec.obj
            except AttributeError:
                return None
            while isinstance(cur, Attr):
                try:
                    cur = cur.obj
                except AttributeError:
                    return None
            if isinstance(cur, Name):
                return cur.ident
            return None
        if isinstance(dec, Call):
            try:
                func = dec.func
            except AttributeError:
                return None
            return self._decorator_root_name(func)
        return None

    def _decorator_c_abi_export_symbol(self, dec) -> str | None:
        """Return the literal symbol from a C-ABI export decorator."""
        if not isinstance(dec, Call):
            return None
        try:
            func = dec.func
            args = dec.args
        except AttributeError:
            return None
        qn = self._decorator_qualname(func)
        if qn not in C_ABI_EXPORT_DECORATORS:
            return None
        if qn in (
            "c_abi_typed_export",
            "pcc.extern.c_abi_typed_export",
            "extern.c_abi_typed_export",
        ):
            if len(args) != 3:
                return None
        elif len(args) != 1:
            return None
        arg = args[0]
        if not isinstance(arg, StrLit):
            return None
        try:
            return arg.value
        except AttributeError:
            return None

    def _decorator_c_abi_typed_signature(self, dec):
        """Return ``(result, args)`` from a typed export decorator."""
        if not isinstance(dec, Call):
            return None
        try:
            func = dec.func
            args = dec.args
        except AttributeError:
            return None
        qn = self._decorator_qualname(func)
        if qn not in (
            "c_abi_typed_export",
            "pcc.extern.c_abi_typed_export",
            "extern.c_abi_typed_export",
        ) or len(args) != 3:
            return None
        result_expr = args[1]
        arg_exprs = args[2]
        if not isinstance(result_expr, StrLit) or not isinstance(
            arg_exprs, TupleExpr
        ):
            return None
        names: list[str] = []
        for expr in arg_exprs.elems:
            if not isinstance(expr, StrLit):
                return None
            names.append(expr.value)
        return (result_expr.value, tuple(names))

    def _decorator_is_c_abi_variadic_export(self, dec) -> bool:
        if not isinstance(dec, Call):
            return False
        try:
            func = dec.func
            args = dec.args
        except AttributeError:
            return False
        qn = self._decorator_qualname(func)
        return (
            qn
            in (
                "c_abi_variadic_export",
                "pcc.extern.c_abi_variadic_export",
                "extern.c_abi_variadic_export",
            )
            and len(args) == 1
            and isinstance(args[0], StrLit)
        )

    def _decorator_qualname(self, dec):
        """Return a dotted identifier for a decorator expression or
        ``None`` if the decorator isn't a simple Name / Attr chain."""
        # ``@foo`` — bare Name
        if isinstance(dec, Name):
            return dec.ident
        # ``@foo.bar`` or deeper
        if isinstance(dec, Attr):
            parts: list[str] = [dec.name]
            try:
                cur = dec.obj
            except AttributeError:
                return None
            while isinstance(cur, Attr):
                parts.append(cur.name)
                try:
                    cur = cur.obj
                except AttributeError:
                    return None
            if isinstance(cur, Name):
                parts.append(cur.ident)
                return self._join_reversed_strs(parts)
            return None
        # ``@foo(args)`` or ``@foo.bar(args)`` — Call wrapping a name chain
        if isinstance(dec, Call):
            try:
                func = dec.func
            except AttributeError:
                return None
            return self._decorator_qualname(func)
        return None

    def _decorator_is_noop_whitelist(self, dec) -> bool:
        if self._native_builtin_value_kind_for_expr(dec) in (
                "pcc.virtual_thread.continuation_factory", "pcc.virtual_thread.transparent_call"):
            return True
        qn = self._decorator_qualname(dec)
        if qn is None:
            return False
        if qn in ("contextmanager", "contextlib.contextmanager"):
            # The compiled provider creates a callable that must survive
            # imports, aliases and storage. Only a standalone declaration
            # without the provider uses the static generator protocol.
            return (not self._native_export_module_in_program("contextlib")
                    and "contextlib" not in getattr(self, "_sibling_module_inits", ())
                    and self._decorator_root_name(dec) not in self.functions)
        if (qn in _NOOP_DECORATOR_QUALIFIED or qn in _NOOP_DECORATOR_BARE and qn not in self.functions) and (
                not names_another_module(qn, self.ast_module.body)):
            return True
        return self._decorator_returns_its_argument(dec)

    def _decorator_is_user_factory_call(self, dec) -> bool:
        """``@factory(...)`` where ``factory`` is a module-level function.

        The call returns the decorator; like any decorator it is applied once,
        when the definition executes, and the result is the bound function.
        """
        return (
            isinstance(dec, Call)
            and isinstance(dec.func, Name)
            and dec.func.ident in self.functions
        )

    def _decorator_is_runtime_value(self, dec) -> bool:
        """Any other decorator expression of a module-level def.

        ``@cython.cfunc``, ``@registry.add``, ``@Table().column`` or an
        imported callable object: as in CPython, the definition evaluates the
        expression, calls the result with the function and binds what that
        returns. A module function named by a bare name is called directly,
        and the compile-time markers (C-ABI exports, the no-op list) are not
        applied.
        """
        if self._decorator_c_abi_export_symbol(dec) is not None:
            return False
        if self._decorator_is_noop_whitelist(dec):
            return False
        if isinstance(dec, Name) and dec.ident in self.functions:
            return False
        return not (
            self._decorator_is_runtime_partial_factory(dec)
            or self._decorator_is_user_factory_call(dec)
            or self._decorator_is_functools_applied(dec)
            or self._decorator_reads_decorated_binding(dec)
        )

    def _decorator_reads_decorated_binding(self, dec) -> bool:
        """``@show.register(int)`` or ``@show.register``: an attribute of a
        module-level def that binds its decorators' result (a singledispatch
        function, say), or a call of one.

        The expression reads that binding when the definition executes, and
        its value is applied like any other decorator.
        """
        target = dec.func if isinstance(dec, Call) else dec
        if not isinstance(target, Attr):
            return False
        root = self._decorator_root_name(target)
        if root is None or root not in self.functions:
            return False
        if not hasattr(self, "_decorated_binding_checks"):
            self._decorated_binding_checks = set()
        # A def decorated by an attribute of its own name reads the earlier
        # binding; stop the walk instead of recursing through it.
        if root in self._decorated_binding_checks:
            return False
        self._decorated_binding_checks.add(root)
        try:
            return self._module_def_binds_decorated_value(root)
        finally:
            self._decorated_binding_checks.discard(root)

    def _decorator_is_runtime_partial_factory(self, dec) -> bool:
        """Whether ``dec`` calls a module-global ``functools.partial`` value.

        Package dispatch layers commonly bind a decorator factory with
        ``factory = functools.partial(...)`` and then use ``@factory(...)``.
        That call can replace the decorated function.  Recognize the
        generic assignment shape so call lowering executes both factory calls.
        """
        if not isinstance(dec, Call):
            return False
        root = self._decorator_root_name(dec.func)
        if root is None:
            return False
        for stmt in self.ast_module.body:
            if not isinstance(stmt, Assign) or len(stmt.targets) != 1:
                continue
            target = stmt.targets[0]
            if not isinstance(target, Name) or target.ident != root:
                continue
            value = stmt.value
            if not isinstance(value, Call):
                return False
            origins = module_import_origins(self.ast_module.body)
            partial_func = value.func
            if isinstance(partial_func, Attr) and isinstance(partial_func.obj, Name):
                return partial_func.name == "partial" and origins.get(partial_func.obj.ident) == ("functools", "")
            return (isinstance(partial_func, Name)
                    and origins.get(partial_func.ident) == ("functools", "partial"))
        return False

    def _decorator_returns_its_argument(self, dec) -> bool:
        """Whether ``dec`` names an imported function whose only act is to
        return its first argument (_closed_world_is_identity_decorator), so
        that the definition can bind its function without the call."""
        return (isinstance(dec, Name) and dec.ident in self.functions
                and bool(self._cross_module_identity_decorators.get(dec.ident, False)))

    def _decorator_repr(self, dec) -> str:
        qn = self._decorator_qualname(dec)
        return qn if qn is not None else type(dec).__name__

    # -- For loops -----------------------------------------------------
