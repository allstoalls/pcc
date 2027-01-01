"""Import statement lowering helpers for L1CodeGen."""

from __future__ import annotations

import os
import sys
from typing import Optional

from pcc.ir.compat import ir

from pcc.frontends.python.py_ast import Arg, Assign, Attr, AugAssign, BinOp, BoolExpr, BoolLit, BoolType, Break, Call, ClassDef, ClassType, Compare, Continue, Delete, DictExpr, DictType, DynType, ExceptHandler, Expr, ExprStmt, FloatLit, FloatType, For, FuncDef, FuncType, Global, If, IfExpr, Import, ImportFrom, IntLit, IntType, Lambda, ListExpr, ListType, Module, Name, Nonlocal, NoneLit, NoneType, Pass, Raise, Return, Slice, SourceSpan, Stmt, StrLit, StrType, Subscript, Try, TupleExpr, TupleType, Type, UnaryOp, ValueClassType, While, With
from pcc.frontends.python.codegen.layer1_support import (
    _absolute_import_from_module,
    _import_from_binds_nothing_at_runtime,
    _split_scaffold_import,
    _import_from_level_or_zero,
    _import_from_module_or_empty,
)
from pcc.frontends.python.codegen.cpy_import_state import (
    library_looks_up_import, program_may_change_imports, program_may_have_finders,
)
from pcc.frontends.python.codegen.errors import L1CodegenError
from pcc.frontends.python.codegen.exception_lowering import emit_module_not_found
from pcc.frontends.python.codegen.local_bound_lowering import mark_local_bound
from pcc.frontends.python.module_inputs import ProgramNames, note_unrecorded_input, provides_module
from pcc.frontends.python.pipeline_packages import resolve_pcc_native_extension_path
from pcc.frontends.python.pipeline_import_policy import (
    PCC_OWNED_COMPONENT_IMPORT_PREFIXES,
    native_builtin_import_from_owns,
    owned_base_module,
)

_Name = Name
_CSTR = ir.IntType(8).as_pointer()
_I64 = ir.IntType(64)


def uses_static_sys_import(host, module_name, alias) -> bool:
    """Keep ordinary sys intrinsics when its module object is also linked.

    A live import slot would turn sys._getframe, sys.exit and platform
    queries into ordinary lookups on the provider. A rebound name needs
    that slot so it reads the replacement instead.
    """
    return (module_name == "sys"
            and not host._imported_module_name_is_rebound(alias or module_name))


def _program_leaves_out_compiler_module(host, module_name) -> bool:
    """Whether a program module outside the pcc tree imports a pcc module
    that its closure does not contain.

    pipeline_import_policy admits the runtime components a program may
    import from pcc; the other pcc-tree modules are the compiler itself.
    CPython imports them from an installed pcc, a compiled program cannot,
    and a guarded import would take its fallback without notice. Modules of
    the pcc tree (the compiler compiling itself) and libraries keep the
    run-time error, and so does a module the pcc tree does not have: CPython
    cannot import it either.
    """
    if getattr(host, "_python_library", False):
        return False
    if module_name != "pcc" and not module_name.startswith("pcc."):
        return False
    source = getattr(host, "_module_source_path", "") or ""
    if not source:
        return False
    from pcc.frontends.python.pipeline_dependency_closure import (
        _path_is_under_any,
        _pcc_package_dir_candidates,
    )

    if _path_is_under_any(source, _pcc_package_dir_candidates()):
        return False
    return _compiler_module_source_path(module_name) != ""


def _compiler_module_source_path(module_name) -> str:
    """The source file of a module of the pcc tree, or "" when it has none."""
    from pcc.frontends.python.pipeline_dependency_closure import (
        _pcc_package_dir_candidates,
    )

    note_unrecorded_input(module_name)
    relative = module_name[len("pcc"):].replace(".", "/")
    for package_dir in _pcc_package_dir_candidates():
        if os.path.basename(package_dir) != "pcc":
            continue
        init_path = package_dir + relative + "/__init__.py"
        if os.path.isfile(init_path):
            return init_path
        module_path = package_dir + relative + ".py"
        if relative and os.path.isfile(module_path):
            return module_path
    return ""


def _pcc_tree_lacks_module(host, module_name) -> bool:
    """Whether ``import pcc.x`` names a module the located pcc tree lacks.

    pcc is a native builtin package, so ``import pcc.x`` binds ``pcc``.
    CPython imports ``pcc.x`` first and raises ModuleNotFoundError when the
    package has no such module; a compiled program raises it too, where the
    import runs. A module is a file or a directory (a package, also without
    ``__init__.py``) of the pcc tree, or one the compiler itself provides.
    Without a located pcc tree the answer is unknown, and the import keeps
    binding the package.
    """
    if not module_name.startswith("pcc."):
        return False
    if (module_name in host._NATIVE_BUILTIN_IMPORT_MODULES
            or module_name in host._UNSAFE_SCAFFOLD_MODULES
            or module_name in host._COMPILE_TIME_ONLY_MODULES
            or host._is_extern_scaffold_import_module(module_name)
            or host._is_test_facade_import_module(module_name)):
        return False
    from pcc.frontends.python.pipeline_dependency_closure import (
        _pcc_package_dir_candidates,
    )

    note_unrecorded_input(module_name)
    relative = module_name[len("pcc"):].replace(".", "/")
    located = False
    for package_dir in _pcc_package_dir_candidates():
        if os.path.basename(package_dir) != "pcc":
            continue
        located = True
        if os.path.isfile(package_dir + relative + ".py") or os.path.isdir(package_dir + relative):
            return False
    return located


def _add_module_binding_names(body, names) -> None:
    """Add the names ``body`` binds at module level, and the names a
    literal ``__all__`` lists, to ``names``."""
    for node in body:
        if isinstance(node, (FuncDef, ClassDef)):
            names.add(node.source_name or node.name)
        elif isinstance(node, Assign):
            for target in node.targets:
                if isinstance(target, Name):
                    names.add(target.ident)
                elif isinstance(target, TupleExpr):
                    for element in target.elems:
                        if isinstance(element, Name):
                            names.add(element.ident)
            if (len(node.targets) == 1 and isinstance(node.targets[0], Name)
                    and node.targets[0].ident == "__all__"
                    and isinstance(node.value, (ListExpr, TupleExpr))):
                for item in node.value.elems:
                    if isinstance(item, StrLit):
                        names.add(item.value)
        elif isinstance(node, Import):
            for module_name, alias in node.names:
                names.add(alias or module_name.split(".")[0])
        elif isinstance(node, ImportFrom):
            for attr_name, alias in node.names:
                names.add(alias or attr_name)
        elif isinstance(node, If):
            _add_module_binding_names(node.body, names)
            _add_module_binding_names(node.else_body, names)
        elif isinstance(node, Try):
            _add_module_binding_names(node.body, names)
            for handler in node.handlers:
                _add_module_binding_names(handler.body, names)
            _add_module_binding_names(node.else_body, names)
            _add_module_binding_names(node.finally_body, names)
        elif isinstance(node, With):
            _add_module_binding_names(node.body, names)


def _compiler_module_defines(module_name, attr_name) -> bool:
    """Whether ``from module_name import attr_name`` finds a value in the pcc
    tree: a submodule of that name, a module-level binding, or a name the
    module's ``__all__`` lists. (A module ``__getattr__`` in the pcc tree
    serves the names its ``__all__`` lists.) A star import in the module
    counts as defining every name."""
    from pcc.frontends.python.py_lift import parse_and_lift

    path = _compiler_module_source_path(module_name)
    if not path:
        return False
    if (path.endswith("/__init__.py")
            and _compiler_module_source_path(module_name + "." + attr_name) != ""):
        return True
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    names = set()
    _add_module_binding_names(parse_and_lift(source, path, module_name).body, names)
    return "*" in names or attr_name in names


def _emit_unprovided_import_from_error(host, module_name, names, span) -> None:
    """``from module_name import names`` with no provider in the program.

    CPython binds the names in order. When the first is a name the pcc
    tree's module does not define, its ImportError raises where it runs, so
    a guarded import keeps its fallback. A name the module defines would
    hand the program the compiler: the compile-time error.
    """
    if names and _program_leaves_out_compiler_module(host, module_name):
        attr_name = names[0][0]
        if attr_name != "*" and not _compiler_module_defines(module_name, attr_name):
            host._emit_builtin_exception_and_branch(
                "ImportError",
                "cannot import name " + repr(attr_name) + " from " + repr(module_name),
                span,
                about=module_name,
            )
            return
    host._emit_unprovided_import_error(module_name, span)


def _program_has_module(host, module_name) -> bool:
    """Whether an import of ``module_name`` finds a module, or a package that
    only the modules below it show."""
    if (host._is_native_dynamic_module(module_name)
            or module_name in host._NATIVE_BUILTIN_IMPORT_MODULES
            or owned_base_module(module_name)
            or host._resolve_pcc_native_extension_path(module_name) is not None):
        return True
    if (host.ast_module.name or "").startswith(module_name + "."):
        return True
    for modules in (host._program_module_names, getattr(host, "_sibling_module_inits", ())):
        if isinstance(modules, ProgramNames):
            if modules.provides(module_name):
                return True
        elif provides_module(modules or (), module_name):
            return True
    return False


def _is_namespace_package(host, module_name) -> bool:
    """Whether only the modules below it show this package."""
    return (not host._compiled_or_linked_module(module_name)
            and host._resolve_pcc_native_extension_path(module_name) is None
            and _program_has_module(host, module_name))


def first_missing_module(host, module_name) -> str:
    """The module CPython names when ``import module_name`` finds nothing: it
    imports the packages in order and stops at the first one missing."""
    package = ""
    for part in module_name.split(".")[:-1]:
        package = package + "." + part if package else part
        if not _program_has_module(host, package):
            return package
    return module_name


def _bind_owned_import_root(host, local_name, root, span=None):
    """Bind at the executing Python scope while the incoming owner is rooted."""
    module_scope = host.current_func_def is None or local_name in host._current_global_names
    if module_scope:
        slot, _declared = host._ensure_module_global_name(local_name, DynType(name="dyn"))
        host._native_extension_modules()[local_name] = slot
    host._store_unpack_root_target(
        Name(span=span, ty=DynType(name="dyn"), ident=local_name),
        root,
        DynType(name="dyn"),
    )


def _import_from_error_block(host, module_root, module_name, attr_name, cleanup):
    """Error edge of ``from module_name import attr_name``'s member lookup.

    It runs py_import_from_error, which turns the lookup's AttributeError
    into CPython's ImportError (naming the file of the module, still in
    ``module_root``; None for a module with no object and no file), then
    the lookup's ordinary cleanup.
    """
    block = host.current_function.append_basic_block(host._fresh("import.from.error"))
    saved = host.builder.block
    host.builder.position_at_end(block)
    if module_root is None:
        module = ir.Constant(_CSTR, None)
    else:
        module = host.builder.load(module_root, name=host._fresh("import.from.error.module"))
    host.builder.call(
        host.runtime["py_import_from_error"],
        [
            module,
            host._pooled_cstr_ptr(module_name, ".import.from.module"),
            host._attr_name_ptr(attr_name),
        ],
    )
    host.builder.branch(cleanup)
    host.builder.position_at_end(saved)
    return block


def _publish_import_root(host, name, value_root, span) -> None:
    status = host._slot_call_runtime_call(
        "py_module_attr_set", (value_root,),
        suffix_args=(host._pooled_cstr_ptr(host.ast_module.name or "__main__", ".import.static.module"),
                     host._attr_name_ptr(name)),
        argument_order=(1, 2, 0), span=span,
    )
    host._slot_call_check_status(status, "static import publication")


def _emit_owned_import_roots(
    host, runtime_name, arguments, *, local_name=None, names=(), span=None,
    from_module=None, publish_as=None, published=(),
):
    """Own a NEW module through imports, member lookups and publication.

    Every runtime result enters an empty registered slot immediately. The
    receiver remains rooted through callbacks, and every error edge retires
    exactly the owners acquired before that edge.

    A local name in ``published`` becomes an attribute of the module being
    compiled, whose own reads of it are resolved at compile time.
    """
    module_root = host._new_slot_call_root("import.module")
    previous = host._current_try_err_block()
    target = previous if previous is not None else host._ensure_fn_err_exit()
    saved_cpy = host._cpy_operand_cleanup_block
    roots = [module_root]
    try:
        host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
        host._cpy_operand_cleanup_block = host._try_err_block
        host._slot_call_runtime_call(
            runtime_name, (), result_slot=module_root, suffix_args=arguments, span=span,
        )
        if local_name is not None:
            _bind_owned_import_root(host, local_name, module_root, span)
        if publish_as is not None:
            _publish_import_root(host, publish_as, module_root, span)
        for attr_name, as_name in names:
            if attr_name == "*":
                destination = host._pooled_cstr_ptr(
                    host.ast_module.name or "__main__", ".import.star.destination",
                )
                host._slot_call_runtime_call(
                    "py_module_import_star", (module_root,),
                    suffix_args=(destination,), argument_order=(1, 0), span=span,
                )
                continue
            value_root = host._new_slot_call_root("import.member")
            roots.append(value_root)
            host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
            if from_module is not None:
                host._try_err_block = _import_from_error_block(
                    host, module_root, from_module, attr_name, host._try_err_block,
                )
            host._cpy_operand_cleanup_block = host._try_err_block
            # The import system may find a submodule of that name.
            host._slot_call_runtime_call(
                ("py_import_member" if from_module is not None and program_may_have_finders(host)
                 else "py_obj_getattr"),
                (module_root,), result_slot=value_root,
                suffix_args=(host._attr_name_ptr(attr_name),), span=span,
            )
            if (as_name or attr_name) in published:
                _publish_import_root(host, as_name or attr_name, value_root, span)
            else:
                _bind_owned_import_root(host, as_name or attr_name, value_root, span)
            host._release_slot_call_roots((value_root,))
            roots.pop()
            host._try_err_block = host._slot_call_cleanup_block(tuple(roots), target)
            host._cpy_operand_cleanup_block = host._try_err_block
        host._release_slot_call_roots((module_root,))
    finally:
        host._try_err_block = previous
        host._cpy_operand_cleanup_block = saved_cpy


def _emit_os_path_import_from(host, names, span) -> None:
    """``from os.path import join``: read each name from ``os``'s ``path``."""
    host._emit_compiled_module_ensure_initialized("os")
    _emit_owned_import_roots(
        host,
        "py_module_attr_get",
        (host._pooled_cstr_ptr("os", ".import.os"), host._attr_name_ptr("path")),
        names=names,
        span=span,
        from_module="ntpath" if host._target_sys_platform_text() == "win32" else "posixpath",
    )


def _emit_abc_import(host, span, local_name=None, names=(), published=()):
    """Initialize abc through the regular registry without a Python provider.

    Only an executing import requests the module. The registry returns the
    same sys.modules entry across import spellings, scopes and closures.
    """
    _emit_owned_import_roots(
        host, "py_abc_module", (), local_name=local_name,
        names=names, span=span, from_module="abc", published=published,
    )


def _publish_typing_names(host, stmt) -> None:
    """Make typing's Generic, Protocol and TypeVar attributes of the module
    that imports them. Its own uses are resolved at compile time."""
    members = []
    published = []
    for name, alias in stmt.names:
        if name in ("Generic", "Protocol", "TypeVar") and not host._import_stores_compile_time_value(
                "typing." + name, alias or name):
            members.append((name, alias))
            published.append(alias or name)
    if members:
        _emit_owned_import_roots(
            host, "py_linked_module_import", (host._pooled_cstr_ptr("_typing", ".import.typing"),),
            names=members, span=stmt.span, from_module="typing", published=published,
        )


def _emit_main_module_import(host, span, local_name=None, names=()):
    """Import the running program's own module, which is in sys.modules from
    the start and has no initializer to run."""
    _emit_owned_import_roots(
        host, "py_main_module", (), local_name=local_name,
        names=names, span=span, from_module="__main__",
    )


def _dataclass_field_value(obj, field_name: str, default=None):
    return getattr(obj, field_name, default)


def _dataclass_field_names(obj):
    if obj is None:
        return ()
    if (
        isinstance(obj, str)
        or isinstance(obj, int)
        or isinstance(obj, bool)
        or isinstance(obj, float)
        or isinstance(obj, bytes)
    ):
        return ()
    if isinstance(obj, SourceSpan):
        return ("file", "line", "col", "end_line", "end_col")
    if isinstance(obj, IntType) or isinstance(obj, FloatType):
        return ("name", "width")
    if isinstance(obj, BoolType):
        return ("name",)
    if isinstance(obj, NoneType):
        return ("name",)
    if isinstance(obj, StrType):
        return ("name",)
    if isinstance(obj, ListType):
        return ("name", "elem")
    if isinstance(obj, DictType):
        return ("name", "key", "value")
    if isinstance(obj, TupleType):
        return ("name", "elems")
    if isinstance(obj, FuncType):
        return ("name", "params", "ret")
    if isinstance(obj, ValueClassType):
        return (
            "name",
            "module",
            "fields",
            "bases",
            "properties",
            "valueclass",
            "flattened",
            "nullable_fields",
        )
    if isinstance(obj, ClassType):
        return ("name", "module", "fields", "bases", "properties", "valueclass")
    if isinstance(obj, DynType):
        return ("name",)
    if isinstance(obj, Type):
        return ("name",)
    if isinstance(obj, Expr):
        if isinstance(obj, NoneLit):
            return ("span", "ty")
        if (
            isinstance(obj, IntLit)
            or isinstance(obj, FloatLit)
            or isinstance(obj, BoolLit)
            or isinstance(obj, StrLit)
        ):
            return ("span", "ty", "value")
        if isinstance(obj, Name):
            return ("span", "ty", "ident")
        if isinstance(obj, BinOp):
            return ("span", "ty", "op", "lhs", "rhs")
        if isinstance(obj, UnaryOp):
            return ("span", "ty", "op", "operand")
        if isinstance(obj, Compare):
            return ("span", "ty", "op", "lhs", "rhs")
        if isinstance(obj, BoolExpr):
            return ("span", "ty", "op", "left", "right")
        if isinstance(obj, Call):
            return ("span", "ty", "func", "args", "kwargs", "operand_order", "is_set_literal", "builtin_callee")
        if isinstance(obj, Attr):
            return ("span", "ty", "obj", "name")
        if isinstance(obj, Subscript):
            return ("span", "ty", "obj", "idx")
        if isinstance(obj, Slice):
            return ("span", "ty", "lo", "hi", "step")
        if isinstance(obj, ListExpr):
            return ("span", "ty", "elems")
        if isinstance(obj, DictExpr):
            return ("span", "ty", "pairs")
        if isinstance(obj, TupleExpr):
            return ("span", "ty", "elems")
        if isinstance(obj, IfExpr):
            return ("span", "ty", "cond", "then_e", "else_e")
        if isinstance(obj, Lambda):
            return ("span", "ty", "params", "body")
    if isinstance(obj, Stmt):
        if isinstance(obj, Assign):
            return ("span", "targets", "value", "annotation", "has_value")
        if isinstance(obj, AugAssign):
            return ("span", "target", "op", "value")
        if isinstance(obj, ExprStmt):
            return ("span", "expr")
        if isinstance(obj, If):
            return ("span", "cond", "body", "else_body")
        if isinstance(obj, While):
            return ("span", "cond", "body", "else_body")
        if isinstance(obj, For):
            return ("span", "target", "iter", "body", "else_body")
        if isinstance(obj, Return):
            return ("span", "value")
        if isinstance(obj, Pass) or isinstance(obj, Break) or isinstance(obj, Continue):
            return ("span",)
        if isinstance(obj, Raise):
            return ("span", "exc", "cause")
        if isinstance(obj, Try):
            return ("span", "body", "handlers", "else_body", "finally_body")
        if isinstance(obj, With):
            return ("span", "items", "body")
        if isinstance(obj, Import):
            return ("span", "names")
        if isinstance(obj, ImportFrom):
            return ("span", "module", "names", "level")
        if isinstance(obj, Global):
            return ("span", "names")
        if isinstance(obj, Nonlocal):
            return ("span", "names")
        if isinstance(obj, Delete):
            return ("span", "targets")
        if isinstance(obj, FuncDef):
            return (
                "span",
                "name",
                "args",
                "return_ty",
                "body",
                "decorators",
                "is_method",
                "is_async",
            )
        if isinstance(obj, ClassDef):
            return (
                "span",
                "name",
                "bases",
                "keywords",
                "body",
                "decorators",
            )
    if isinstance(obj, Arg):
        return ("name", "annotation", "default", "kind", "has_default")
    if isinstance(obj, ExceptHandler):
        return ("exc_type", "name", "body", "span")
    if isinstance(obj, Module):
        return ("name", "body", "docstring")
    fields = getattr(obj, "__dataclass_fields__", None)
    if fields is not None:
        return fields.keys()
    return ()


class ImportLoweringMixin:
    _EXTERN_SCAFFOLD_MODULES = frozenset(
        {
            "pcc.extern",
            "pcc.ir",
            "pcc.ir.compat",
        }
    )
    # Modules pcc lowers natively for a plain ``import X``.  Kept as a named
    # constant so the dotted-form check below reads the same set.
    _NATIVE_BUILTIN_IMPORT_MODULES = frozenset(
        {
            "builtins",
            "sys",
            "os",
            "time",
            "string",
            "fileinput",
            "shlex",
            "math",
            "codecs",
            "gc",
            "weakref",
            "copy",
            "functools",
            "threading",
            "pcc.virtual_thread",
            "pcc",
            "inspect",
            "contextlib",
            "contextvars",
            "warnings",
            "textwrap",
        }
    )
    _IR_RUNTIME_COMPAT_MODULE = "pcc.ir.compat"
    # The module the ON-mode closure rewrite substitutes for compat: it holds
    # the real definitions behind every emitted ``user_pcc_ir_ir_*``
    # call, so its top-level init has to run before the first scaffold call.
    _IR_RUNTIME_PROVIDER_MODULE = "pcc.ir.ir"
    _IR_RUNTIME_COMPAT_HELPERS = ("add_raw_function_attribute", "set_struct_body")
    _UNSAFE_SCAFFOLD_MODULES = frozenset(
        {
            "pcc.unsafe",
        }
    )

    def _emit_unprovided_import_error(
        self,
        module_name: str,
        span: Optional[SourceSpan],
    ) -> None:
        if _program_leaves_out_compiler_module(self, module_name):
            raise L1CodegenError(
                "PCC-PY-IMPORT-COMPILER-MODULE: " + repr(module_name)
                + " is a module of the pcc compiler, which a compiled program"
                + " does not contain; a program imports only "
                + ", ".join(PCC_OWNED_COMPONENT_IMPORT_PREFIXES) + " from pcc"
            )
        # CPython's import system raises the ImportError subclass for a
        # module it cannot find.
        emit_module_not_found(self, first_missing_module(self, module_name), span)

    def _emit_unprovided_import_from(self, stmt, module_name, names) -> bool:
        """``from module_name import names`` for names that no module of the
        program provides, as the end of ``_emit_import_from`` does.

        A library binds them from the linking image and returns False.
        Otherwise the import raises where it runs
        (_emit_unprovided_import_from_error) and the method returns True:
        the statement binds nothing further.
        """
        if self._library_import_links_at_run_time(module_name):
            self._emit_library_link_time_import_from(stmt, module_name, names)
            return False
        _emit_unprovided_import_from_error(self, module_name, names, stmt.span)
        return True

    def _is_extern_scaffold_import_module(
        self,
        module_name: Optional[str],
    ) -> bool:
        if module_name == "pcc.ir.compat":
            return self._ir_scaffold_enabled()
        return module_name in (
            "pcc.extern",
            "pcc.ir",
            "pcc.ir.compat",
        )

    _COMPILE_TIME_ONLY_MODULES = frozenset(
        {
            "__future__",
            "typing",
            # The runtime has the module abc (_emit_abc_import); no
            # provider's code runs.
            "abc",
            # ``click`` contributes decorators and marker values that pcc
            # treats as no-ops; see the decorator whitelist above. Tests
            # that actually need click-parsed CLI args run under CPython
            # and don't reach this path.
            "click",
            # pcc.extern exposes C FFI type markers (``c_int`` / ``c_ptr``
            # etc.) consumed at codegen time — the resulting binary never
            # resolves them at runtime. Drop the import so self-host
            # doesn't chase missing symbols.
            "pcc.extern",
        }
    )
    _COMPILE_TIME_ONLY_IMPORT_FROMS = {
        "abc": frozenset({"ABC", "abstractmethod"}),
        "dataclasses": frozenset({"dataclass", "field", "replace"}),
    }
    _TEST_FACADE_IMPORT_MODULES = frozenset(
        {
            "pytest",
            "pcc.test_runner",
        }
    )
    _ANNOTATION_ONLY_IMPORT_MODULES = frozenset(
        {
            "llvmlite.binding",
            "llvmlite.ir",
        }
    )

    def _is_test_facade_import_module(self, module_name: Optional[str]) -> bool:
        return module_name in ("pytest", "pcc.test_runner")

    def _name_used_at_runtime(self, ident: str) -> bool:
        """Return True if ``ident`` appears outside annotation slots.

        ``from __future__ import annotations`` is common in the pass
        sources. Imports that only feed annotations should not become
        runtime ``py_cpy_import`` edges in self-hosted binaries, but the
        same modules must still import normally when their binding is
        actually called or read.
        """
        annotation_slots = {"annotation", "return_ty"}

        def walk(x) -> bool:
            if x is None:
                return False
            if isinstance(x, Type):
                return False
            if isinstance(x, (Import, ImportFrom)):
                return False
            if isinstance(x, tuple):
                for it in x:
                    if walk(it):
                        return True
                return False
            if isinstance(x, _Name):
                return x.ident == ident
            for slot in _dataclass_field_names(x):
                if slot in annotation_slots:
                    continue
                if walk(_dataclass_field_value(x, slot, None)):
                    return True
            return False

        return walk(self.ast_module.body)

    def _filter_runtime_import_from_names(
        self, stmt: ImportFrom
    ) -> list[tuple[str, Optional[str]]]:
        """Drop ``from X import Y`` bindings consumed entirely at compile time.

        Keep this narrower than ``_COMPILE_TIME_ONLY_MODULES``: only
        names whose runtime binding is provably unused by pcc's lowered
        code should vanish here. Keep runtime field uses and send aliases
        to the same binding logic as their standalone imports.
        """
        import_module = _absolute_import_from_module(stmt)
        compile_only = None
        if import_module == "abc":
            compile_only = frozenset({"ABC", "abstractmethod"})
        elif import_module == "dataclasses":
            compile_only = frozenset({"dataclass", "field", "replace"})
        if not compile_only:
            return list(stmt.names)
        filtered: list[tuple[str, Optional[str]]] = []
        runtime_fields = ()
        if import_module == "dataclasses":
            from pcc.frontends.python.pipeline_import_policy import dataclasses_field_runtime_names
            runtime_fields = dataclasses_field_runtime_names(self.ast_module)
        for attr_name, as_name in stmt.names:
            if (as_name or attr_name) in runtime_fields:
                filtered.append((attr_name, as_name))
                continue
            if attr_name == "field" and import_module == "dataclasses":
                continue
            if attr_name in compile_only and (as_name is None or as_name == attr_name):
                continue
            filtered.append((attr_name, as_name))
        return filtered

    def _bind_assigned_compile_time_import_values(self, stmt: ImportFrom, import_module: str) -> None:
        """Store the value of an imported typing or abc name that the module
        also assigns.

        The import is resolved at compile time: a name it binds lowers to
        the value it names at each use (class_lowering._typing_marker and
        _abc_marker). A name that a module-level statement also binds
        (``except ImportError: Protocol = None``) is a module global instead,
        and CPython's import writes it before any later statement reads or
        rebinds it. typing's Generic, Protocol and TypeVar (the owned
        _typing module's objects), typing.TYPE_CHECKING (False) and abc's
        members have run-time values; the other names stay unbound
        (generation_lowering registers them for the module global's bound
        check).
        """
        if self.current_func_def is not None:
            return
        for attr_name, as_name in stmt.names:
            local_name = as_name or attr_name
            qualified = import_module + "." + attr_name
            if not self._import_stores_compile_time_value(qualified, local_name):
                continue
            target = Name(stmt.span, DynType(name="dyn"), local_name)
            if qualified == "typing.TYPE_CHECKING":
                self._emit_stmt(Assign(stmt.span, (target,), BoolLit(stmt.span, BoolType(name="bool"), False)))
                continue
            if import_module == "typing":
                value = self._emit_typing_runtime_value(qualified, target)
            else:
                value = self._emit_abc_value(qualified, target)
            self._ensure_module_global_name(local_name, DynType(name="dyn"))
            self._store_unpack_target(target, value, DynType(name="dyn"), value_is_owned=True)

    def _register_typing_compile_time_aliases(self, stmt: ImportFrom) -> None:
        for attr_name, as_name in stmt.names:
            local_name = as_name or attr_name
            if attr_name == "TYPE_CHECKING":
                self._register_native_builtin_value_alias(
                    local_name,
                    "typing.TYPE_CHECKING",
                )
                continue
            if attr_name in ("Generic", "Protocol", "TypeVar"):
                self._register_native_builtin_value_alias(
                    local_name,
                    "typing." + attr_name,
                )

    def _emit_cpython_module_value(self, module_name: str) -> ir.Value:
        self._ensure_cpy_init()
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".cpy.mod.{module_name}")
        )
        mod_val = self.builder.call(
            self.runtime["py_cpy_import"],
            [mod_ptr],
            name=self._fresh(f"cpy.import.{module_name.replace('.', '_')}"),
        )
        # PyImport_ImportModule returns a new reference.  This helper is used
        # for ephemeral builtin-module expressions (persistent import bindings
        # are emitted through the separate module-global paths below), so the
        # expression consumer must eventually release it.
        return self._mark_owned_cpy_value(mod_val)

    def _resolve_pcc_native_extension_path(self, module_name: str) -> Optional[str]:
        return resolve_pcc_native_extension_path(module_name)

    def _publish_module_scope_import_binding(
        self,
        local_name: str,
        value: ir.Value,
    ) -> None:
        """Publish an executed module-scope import at statement time.

        Imports are observable while a module is only partially initialized.
        The end-of-module globals publication remains the final namespace
        synchronization, but waiting for it here makes import cycles lose
        bindings that CPython exposes as soon as their statement completes.
        """
        if self.current_func_def is not None:
            return
        current_module = self.ast_module.name or "__main__"
        module_name_ptr = self._ptr_to_cstr(
            self._cstr_global(
                current_module,
                f".pcc.import.binding.module.{current_module}",
            )
        )
        self.builder.call(
            self.runtime["py_module_attr_set"],
            [module_name_ptr, self._attr_name_ptr(local_name), value],
            name=self._fresh(f"pcc.import.binding.publish.{local_name}"),
        )

    def _compiled_or_linked_module(self, module_name: str) -> bool:
        """Whether the program, or the image a library links into, compiles this module."""
        return (module_name in getattr(self, "_sibling_module_inits", ())
                or self._library_import_links_at_run_time(module_name))

    def _emit_native_extension_import(
        self,
        module_name: str,
        local_name: Optional[str],
        extension_path: str,
    ) -> None:
        """Import the extension, and bind ``local_name`` to it unless that is None."""
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.ext.mod.{module_name}")
        )
        path_ptr = self._ptr_to_cstr(
            self._cstr_global(extension_path, f".pcc.ext.path.{module_name}")
        )
        _emit_owned_import_roots(
            self, "py_native_extension_import", (mod_ptr, path_ptr),
            local_name=local_name,
        )

    def _imports_own_native_builtin(self, module_name: str) -> bool:
        """Whether this module is the port of the builtin it imports.

        pcc/stdlib/sys.py's ``import sys as _native_sys`` means the
        compiler's native sys, not the port being initialized.  Once a C
        extension package put the sys port in the program, the import bound
        the port's own module object, and ``argv = _native_sys.argv`` read
        an attribute it did not have yet.
        """
        return (
            module_name == (self.ast_module.name or "")
            and module_name in self._NATIVE_BUILTIN_IMPORT_MODULES
        )

    def _emit_compiled_module_import(
        self,
        module_name: str,
        local_name: Optional[str],
    ) -> None:
        """Initialize a compiled sibling and bind its real module object, unless ``local_name`` is None.

        Compiled-module initializers are registered before entry execution and
        run on demand here.  This preserves statement order and partially
        initialized package state across import cycles.
        """
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.compiled.mod.{module_name}")
        )
        _emit_owned_import_roots(
            self, "py_compiled_module_import_by_name", (mod_ptr,),
            local_name=local_name,
        )

    def _emit_compiled_module_value(self, module_name: str, span=None) -> ir.Value:
        """A compiled sibling's module object as a NEW value, initialized on
        first use exactly as an import statement initializes it."""
        previous = self._current_try_err_block()
        target = previous if previous is not None else self._ensure_fn_err_exit()
        saved_cpy = self._cpy_operand_cleanup_block
        output = self._new_slot_call_root("module.value")
        try:
            self._try_err_block = self._slot_call_cleanup_block((output,), target)
            self._cpy_operand_cleanup_block = self._try_err_block
            # This is the same registry lookup as ``import m``. Share its
            # global so both closure scanners see value-only imports too.
            mod_ptr = self._ptr_to_cstr(
                self._cstr_global(module_name, f".pcc.compiled.mod.{module_name}")
            )
            self._slot_call_runtime_call(
                "py_compiled_module_import_by_name", (), result_slot=output,
                suffix_args=(mod_ptr,), span=span,
            )
            return self._take_slot_call_root(output)
        finally:
            self._try_err_block = previous
            self._cpy_operand_cleanup_block = saved_cpy

    def _emit_compiled_module_ensure_initialized(self, module_name: str, publish_as: Optional[str] = None) -> None:
        """Run a compiled sibling's guarded top-level initializer on import.
        ``publish_as`` is the name that the current module's namespace gets
        for it, where compiled code reads the static alias."""
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.compiled.ensure.{module_name}")
        )
        _emit_owned_import_roots(self, "py_compiled_module_import_by_name", (mod_ptr,), publish_as=publish_as)

    def _emit_ir_scaffold_provider_init(self, import_module, names) -> None:
        """Run the IR provider's top-level init for an elided scaffold import.

        In ON mode ``_filter_ir_scaffold_closure`` drops
        ``pcc.ir.compat`` from the source closure and substitutes
        ``pcc.ir.ir`` as the link provider for the emitted
        ``user_pcc_ir_ir_*`` calls.  Registering compile-time markers
        is all this statement owes the imported *names*, but the provider
        also has module-level state: its class objects live in
        ``@.class.pcc_ir_ir.*`` globals that only
        ``_pcc_py_module_top_pcc_ir_ir`` fills in.  Eliding the import
        removed the one edge that ran it -- the provider was still registered
        with ``py_compiled_module_register_init``, but registration only
        records the initializer, it never executes it.  The first
        ``ir.IntType(1)`` then read ``cls._cache`` off a NULL class, which
        surfaced as ``'object' object has no attribute '_cache'`` and is why
        pcc1 could not compile C at pcc/frontends/c/codegen/c_types.py:22.
        """
        if import_module not in (
            self._IR_RUNTIME_COMPAT_MODULE, "pcc.ir"
        ):
            return
        provider = self._IR_RUNTIME_PROVIDER_MODULE
        if getattr(self.ast_module, "name", None) == provider:
            return
        if provider not in getattr(self, "_sibling_module_inits", ()):
            return
        # A direct ir.X call can use a compile-time symbol, but passing
        # the namespace to another function needs the actual module.
        # Bind at the import statement so locals and later rebinding keep
        # ordinary Python lifetime, scope and object identity.
        bound = False
        for name, alias in names:
            if name == "ir" or (import_module == self._IR_RUNTIME_COMPAT_MODULE
                                and name in ("ir_py", "ir_c", "ir_passes")):
                self._emit_compiled_module_import(provider, alias or name)
                bound = True
        if not bound:
            self._emit_compiled_module_ensure_initialized(provider)

    def _emit_native_extension_import_from(
        self,
        module_name: str,
        extension_path: str,
        names: list[tuple[str, Optional[str]]],
        span=None,
    ) -> None:
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.ext.from.mod.{module_name}")
        )
        path_ptr = self._ptr_to_cstr(
            self._cstr_global(extension_path, f".pcc.ext.from.path.{module_name}")
        )
        _emit_owned_import_roots(
            self, "py_native_extension_import", (mod_ptr, path_ptr),
            names=names, span=span, from_module=module_name,
        )

    def _emit_compiled_module_import_from(
        self,
        module_name: str,
        names: list[tuple[str, Optional[str]]],
    ) -> None:
        """Load dynamic exports from an initialized sibling module.

        Static cross-module functions and classes are bound earlier through
        the native export table.  This path covers exports used as ordinary
        Python values, such as a class passed to ``isinstance`` or stored in a
        keyword dictionary, without routing them through libpython.
        """
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.compiled.from.mod.{module_name}")
        )
        _emit_owned_import_roots(
            self, "py_compiled_module_import_by_name", (mod_ptr,), names=names,
            # The import statement being lowered: its frame is at its line.
            span=self.module.source_span,
            from_module=module_name,
        )

    def _emit_compiled_module_import_star(self, module_name: str) -> None:
        """Copy a compiled sibling's runtime namespace for ``import *``.

        The closed-world export table covers statically declared names.  Python
        modules may also publish names dynamically through ``globals()`` and
        extend ``__all__`` while executing; copy the live module dictionary so
        those names participate in the same module object graph.
        """
        mod_ptr = self._ptr_to_cstr(
            self._cstr_global(module_name, f".pcc.compiled.star.mod.{module_name}")
        )
        _emit_owned_import_roots(
            self, "py_compiled_module_import_by_name", (mod_ptr,), names=(("*", None),),
        )

    def _emit_library_link_time_import(self, module_name: str, as_name) -> None:
        """``import m`` in a one-module library, through the linking image's
        registry (see ``_library_import_links_at_run_time``).  ``import a.b``
        initializes ``a.b`` and binds the package ``a``."""
        if as_name is None and "." in module_name:
            top_name = module_name.split(".")[0]
            self._emit_compiled_module_ensure_initialized(module_name)
            self._emit_compiled_module_import(top_name, top_name)
            return
        self._emit_compiled_module_import(module_name, as_name or module_name)

    def _emit_library_link_time_import_from(
        self,
        stmt: ImportFrom,
        module_name: str,
        names: list[tuple[str, Optional[str]]],
    ) -> None:
        """``from m import ...`` in a one-module library, through the
        linking image's registry.  A name with its own source beside the
        package's imports that submodule, as CPython's from-list handling
        does for a package that does not already carry the name."""
        root_dir = ""
        source = getattr(self, "_module_source_path", "") or ""
        if source and self.ast_module.name:
            root_dir = self._module_root_from_src_path(source, self.ast_module.name)
        for attr_name, as_name in names:
            if attr_name == "*":
                self._emit_compiled_module_import_star(module_name)
                continue
            submodule = module_name + "." + attr_name
            if self._module_src_exists_under_root(root_dir, submodule):
                self._emit_compiled_module_import(submodule, as_name or attr_name)
                continue
            self._emit_compiled_module_import_from(module_name, [(attr_name, as_name)])

    def _import_statement_arguments(self, module_name, names, level):
        """The arguments ``importer, name, fromlist, level`` of
        py_import_replaced and py_import_unlinked."""
        fromlist = ir.Constant(_CSTR, None)
        if names:
            fromlist = self._pooled_cstr_ptr("\n".join([name for name, _alias in names]), ".import.fromlist")
        if self.current_func_def is None:
            level += 256
        return (
            self._pooled_cstr_ptr(self.ast_module.name or "__main__", ".import.importer"),
            self._pooled_cstr_ptr(module_name, ".import.name"),
            fromlist,
            ir.Constant(_I64, level),
        )

    def _emit_replaced_import(self, module_name, absolute, names, level, span) -> None:
        """Call a replaced ``builtins.__import__`` for an import statement of
        a module of the program. What it returns does not matter: the names of
        such a module are bound by the compiler."""
        if (not program_may_change_imports(self) or getattr(self, "_runtime_port_module", False)
                or getattr(self, "_freestanding_module", False)):
            return
        if absolute.startswith("_pcc_"):  # how pcc compiles a language feature: no import in CPython
            return
        if absolute == "__future__" and names and getattr(self, "_library_imports", None) is not None:
            return  # a directive; the program may have no such module
        module = "os" if absolute == "os.path" else absolute
        if library_looks_up_import(self, module):
            return  # _emit_run_time_import calls it
        if (module not in getattr(self, "_sibling_module_inits", ())
                and self._resolve_pcc_native_extension_path(module) is None):
            return
        _emit_owned_import_roots(
            self, "py_import_replaced", self._import_statement_arguments(module_name, names, level), span=span,
        )

    def _emit_run_time_import(self, module_name, as_name, span) -> None:
        """``import module_name`` for a module that only the running program
        may find (_import_resolves_at_run_time, library_looks_up_import)."""
        if module_name.startswith("_pcc_"):
            _emit_owned_import_roots(
                self, "PyImport_ImportModule", (self._pooled_cstr_ptr(module_name, ".import.name"),),
                local_name=as_name or module_name, span=span,
            )
            return
        importer, name, fromlist, level = self._import_statement_arguments(module_name, (), 0)
        form = 1 if as_name is not None and "." in module_name else 0
        _emit_owned_import_roots(
            self, "py_import_unlinked", (importer, name, name, fromlist, level, ir.Constant(_I64, form)),
            local_name=as_name or module_name.split(".")[0], span=span,
        )

    def _emit_run_time_import_from(self, stmt, absolute, names) -> None:
        if absolute.startswith("_pcc_"):
            _emit_owned_import_roots(
                self, "PyImport_ImportModule", (self._pooled_cstr_ptr(absolute, ".import.name"),),
                names=names, span=stmt.span, from_module=absolute,
            )
            return
        importer, name, fromlist, level = self._import_statement_arguments(
            _import_from_module_or_empty(stmt), names, _import_from_level_or_zero(stmt),
        )
        _emit_owned_import_roots(
            self, "py_import_unlinked",
            (importer, name, self._pooled_cstr_ptr(absolute, ".import.name"), fromlist, level,
             ir.Constant(_I64, 2)),
            names=names, span=stmt.span, from_module=absolute,
        )

    def _emit_import(self, stmt: Import) -> None:
        for binding in stmt.names:
            self._emit_replaced_import(binding[0], binding[0], (), 0, stmt.span)
            self._emit_import_unchecked(Import(stmt.span, (binding,)))
        for module_name, alias in stmt.names:
            mark_local_bound(self, alias or module_name.split(".", 1)[0])

    def _emit_import_unchecked(self, stmt: Import) -> None:
        """Lower ``import a`` / ``import a.b`` / ``import a.b as c`` via
        py_cpy_import. For dotted names without an alias, we import the
        full path (to ensure submodules are loaded) but bind the
        top-level package under its short name, matching CPython's
        ``import a.b`` semantics (access via ``a.b``). With an
        ``as`` alias we bind the leaf module to that alias."""
        # Compile-time-only modules drop out entirely.
        stmt_names = []
        for m, a in stmt.names:
            if self._is_test_facade_import_module(m):
                continue
            if m == "typing":
                self._register_native_builtin_module_alias(a or m, "typing")
                continue
            # ``import __future__`` binds the real module; only its
            # from-imports are directives.
            if (
                m.split(".")[0] in ("typing", "click")
                or m == "pcc.extern"
            ):
                continue
            local_name = a or m.split(".")[0]
            if m in self._ANNOTATION_ONLY_IMPORT_MODULES and not self._name_used_at_runtime(local_name):
                continue
            stmt_names.append((m, a))
        if not stmt_names:
            return
        # Issue 11.B.1.2: when recursive_stdlib pulled the imported
        # module into the multi-file native compile set, skip the
        # py_cpy_import call and register as a native module alias so
        # subsequent ``module.X`` access resolves to ``user_<mod>_<X>``.
        for mod_name, as_name in stmt_names:
            if mod_name == "abc":
                _emit_abc_import(self, stmt.span, local_name=as_name or mod_name)
                continue
            if mod_name == "__main__":
                _emit_main_module_import(self, stmt.span, local_name=as_name or mod_name)
                continue
            if mod_name == "os.path" and as_name is not None:
                # os binds the platform's own path module under that name.
                self._emit_import_from_unchecked(ImportFrom(stmt.span, "os", (("path", as_name),), 0))
                continue
            builtin_module = mod_name
            if (
                as_name is None
                and "." in mod_name
                and mod_name.split(".")[0] in self._NATIVE_BUILTIN_IMPORT_MODULES
            ):
                # ``import os.path`` binds ``os``, not the leaf -- the submodule
                # is reached as an attribute of the package.  Matching only the
                # full dotted name missed the builtin table, so the statement
                # fell through to the strict-mode error ``No module named
                # 'os.path'``.  ``pcc/frontends/c/ply/yacc.py`` is the site that blocked
                # pcc1 from compiling C.
                if _pcc_tree_lacks_module(self, mod_name):
                    if self._import_resolves_at_run_time(mod_name):
                        self._emit_run_time_import(mod_name, as_name, stmt.span)
                        continue
                    self._emit_unprovided_import_error(mod_name, stmt.span)
                    return
                builtin_module = mod_name.split(".")[0]
            if builtin_module in self._NATIVE_BUILTIN_IMPORT_MODULES:
                leaf = mod_name
                mod_name = builtin_module
                if library_looks_up_import(self, mod_name):
                    self._emit_run_time_import(mod_name, as_name, stmt.span)
                elif (
                    mod_name in getattr(self, "_sibling_module_inits", ())
                    and not self._imports_own_native_builtin(mod_name)
                ):
                    if self.current_func_def is None and uses_static_sys_import(self, mod_name, as_name):
                        self._emit_compiled_module_ensure_initialized(mod_name, as_name or mod_name)
                    else:
                        self._emit_compiled_module_import(mod_name, as_name or mod_name)
                if leaf != mod_name and leaf in getattr(self, "_sibling_module_inits", ()):
                    # string.templatelib is a module of its own, unlike os.path.
                    self._emit_compiled_module_ensure_initialized(leaf)
                self._register_native_builtin_module_alias(
                    as_name or mod_name,
                    mod_name,
                )
                continue
            if library_looks_up_import(self, mod_name):
                self._emit_run_time_import(mod_name, as_name, stmt.span)
                continue
            if self._native_export_module_in_program(mod_name):
                # Native sibling: initialize it at the import statement, then
                # register the static alias.  An unaliased dotted import binds
                # the top-level package, not the leaf (``import a.b`` binds
                # ``a``).  The deep dotted lookup below still resolves
                # ``a.b.X`` against the leaf's export table.  Keeping the root
                # binding also means a later ``import a.b`` cannot erase
                # exports already available as ``a.X``.
                sibling_inits = getattr(self, "_sibling_module_inits", ())
                local_name = as_name or mod_name.split(".")[0]
                alias_module = mod_name
                if as_name is None and "." in mod_name:
                    top_module = mod_name.split(".")[0]
                    if self._native_export_module_in_program(top_module):
                        alias_module = top_module
                    elif _is_namespace_package(self, top_module) and self._import_resolves_at_run_time(top_module):
                        # Only the import system makes the module of a package
                        # without a file.
                        if mod_name in sibling_inits:
                            self._emit_compiled_module_ensure_initialized(mod_name)
                        self._emit_run_time_import(top_module, None, stmt.span)
                        continue
                binds_alias_object = alias_module in sibling_inits and (
                    as_name is not None
                    or alias_module == mod_name.split(".")[0]
                )
                if mod_name in sibling_inits and not (
                    binds_alias_object and alias_module == mod_name
                ):
                    self._emit_compiled_module_ensure_initialized(mod_name)
                if binds_alias_object:
                    # Like ``from pkg import sub``: keep the real module object
                    # as the binding next to the static alias.  A value use
                    # (``m = helper``, an escaping closure's capture) read the
                    # module-name placeholder string instead.
                    self._emit_compiled_module_import(alias_module, local_name)
                self._register_native_module_alias(local_name, alias_module)
                continue
            local_name = as_name or mod_name.split(".")[0]
            # The name of an unaliased ``import a.b`` is the package's, whose
            # module object the import of ``a.b`` has initialized.
            binds_package = local_name != mod_name and as_name is None and self._compiled_or_linked_module(local_name)
            if mod_name in getattr(self, "_sibling_module_inits", ()):
                self._emit_compiled_module_import(mod_name, None if binds_package else local_name)
                if binds_package:
                    self._emit_compiled_module_import(local_name, local_name)
                continue
            extension_path = self._resolve_pcc_native_extension_path(mod_name)
            if extension_path is not None:
                self._emit_native_extension_import(
                    mod_name, None if binds_package else local_name, extension_path)
                if binds_package:
                    self._emit_compiled_module_import(local_name, local_name)
                continue
            if self._library_import_links_at_run_time(mod_name):
                self._emit_library_link_time_import(mod_name, as_name)
                continue
            if self._import_resolves_at_run_time(mod_name):
                self._emit_run_time_import(mod_name, as_name, stmt.span)
                continue
            self._emit_unprovided_import_error(mod_name, stmt.span)
            return

    def _resolve_relative_import(self, stmt: ImportFrom) -> str:
        """Turn a relative ``from .lib import X`` into its absolute
        dotted module name using ``self.ast_module.name`` as the
        current package context. Non-relative imports are returned
        unchanged."""
        level = _import_from_level_or_zero(stmt)
        if level == 0:
            return _import_from_module_or_empty(stmt)
        cur = self.ast_module.name or ""
        parts = cur.split(".") if cur else []
        cur_file = stmt.span.file or ""
        cur_file = cur_file.replace("\\", "/")
        is_package_init = cur_file == "__init__.py" or cur_file.endswith("/__init__.py")
        package_parts = parts if is_package_init else parts[:-1]
        # Relative imports count from the current package:
        # ``from .x`` means "stay in this package", ``from ..x`` pops
        # one package level, etc.
        up = level - 1
        if up > len(package_parts):
            # Over-dotted relative import; fall back to the raw name.
            return _import_from_module_or_empty(stmt)
        base_parts = package_parts[: len(package_parts) - up]
        import_module = _import_from_module_or_empty(stmt)
        if import_module:
            return ".".join(base_parts + [import_module])
        return ".".join(base_parts)

    def _path_dirname(self, path: str) -> str:
        path = (path or "").replace("\\", "/")
        if not path:
            return ""
        i = len(path) - 1
        while i >= 0 and path[i] == "/":
            i -= 1
        while i >= 0 and path[i] != "/":
            i -= 1
        if i < 0:
            return ""
        if i == 0:
            return "/"
        return path[:i]

    def _path_basename(self, path: str) -> str:
        path = (path or "").replace("\\", "/")
        i = len(path) - 1
        while i >= 0 and path[i] == "/":
            i -= 1
        if i < 0:
            return ""
        end = i + 1
        while i >= 0 and path[i] != "/":
            i -= 1
        return path[i + 1 : end]

    def _module_root_from_src_path(self, src_path: str, module_name: str) -> str:
        cur_dir = self._path_dirname(src_path)
        parts = module_name.split(".")
        up = (
            len(parts)
            if self._path_basename(src_path) == "__init__.py"
            else max(
                0,
                len(parts) - 1,
            )
        )
        i = 0
        while i < up and cur_dir:
            parent = self._path_dirname(cur_dir)
            if parent == cur_dir:
                break
            cur_dir = parent
            i += 1
        return cur_dir

    def _module_src_exists_under_root(self, root_dir: str, dotted_name: str) -> bool:
        if not root_dir or not dotted_name:
            return False
        rel = dotted_name.replace(".", "/")
        py_path = root_dir + "/" + rel + ".py"
        init_path = root_dir + "/" + rel + "/__init__.py"
        return os.path.isfile(py_path) or os.path.isfile(init_path)

    def _resolve_relative_import_submodule(
        self,
        stmt: ImportFrom,
        import_module: str,
        attr_name: str,
    ) -> Optional[str]:
        """Return ``pkg.mod.attr`` when a relative ``from`` import name
        refers to a real sibling submodule on disk.

        This keeps CPython fallback semantics correct for shapes such as
        ``from . import parser`` / ``from .codegen import layer1`` when
        the surrounding package was not compiled natively into the same
        multi-file closure."""
        if (
            not _import_from_level_or_zero(stmt)
            or not import_module
            or attr_name == "*"
        ):
            return None
        src_file = stmt.span.file or ""
        cur_mod = self.ast_module.name or ""
        if not src_file or not cur_mod:
            return None
        root_dir = self._module_root_from_src_path(src_file, cur_mod)
        full_name = import_module + "." + attr_name
        if self._module_src_exists_under_root(root_dir, full_name):
            return full_name
        return None

    def _emit_import_from(self, stmt: ImportFrom) -> None:
        if stmt.names:
            self._emit_replaced_import(
                _import_from_module_or_empty(stmt), self._resolve_relative_import(stmt), stmt.names,
                _import_from_level_or_zero(stmt), stmt.span,
            )
        level = _import_from_level_or_zero(stmt)
        if level > 0 and not self._skip_program_main:
            # The program's module has a package only when it runs as a module.
            self.builder.call(self.runtime["py_main_module_relative_import"], [ir.Constant(ir.IntType(64), level)])
            self._emit_post_call_err_check(stmt.span)
        self._emit_import_from_unchecked(stmt)
        for attr_name, as_name in stmt.names:
            if attr_name != "*":
                mark_local_bound(self, as_name or attr_name)

    def _emit_import_from_unchecked(self, stmt: ImportFrom) -> None:
        """Lower ``from a import b`` via py_cpy_import + py_cpy_getattr,
        UNLESS ``a`` is one of the pcc compile-time scaffold modules
        (``pcc.extern`` / ``pcc.ir`` / ``pcc.unsafe``) — in that
        case the names are compile-time markers and we register each
        one in a per-module registry without emitting any runtime IR."""
        import_module = _absolute_import_from_module(stmt)
        markers, runtime_part = _split_scaffold_import(self, stmt)
        if markers is not None:
            import_module = markers.module
            self._register_extern_scaffold_imports(markers)
            self._emit_ir_scaffold_provider_init(import_module, markers.names)
            if import_module == self._IR_RUNTIME_COMPAT_MODULE:
                helpers = []
                unprovided = []
                for name, alias in markers.names:
                    if name not in self._IR_RUNTIME_COMPAT_HELPERS:
                        continue
                    if self._ir_runtime_compat_helper_export(name) is None:
                        unprovided.append((name, alias))
                    else:
                        helpers.append((name, alias))
                if helpers:
                    self._emit_compiled_module_import_from(
                        self._IR_RUNTIME_PROVIDER_MODULE, helpers
                    )
                if unprovided:
                    if self._library_import_links_at_run_time(import_module):
                        self._emit_library_link_time_import_from(
                            markers, import_module, unprovided,
                        )
                    else:
                        _emit_unprovided_import_from_error(
                            self, import_module, unprovided, stmt.span,
                        )
        if runtime_part is None:
            return
        stmt = runtime_part
        if self._is_test_facade_import_module(import_module):
            return
        if import_module == "pcc.unsafe":
            self._register_unsafe_scaffold_imports(stmt)
            return
        if _import_from_binds_nothing_at_runtime(stmt):
            if import_module == "typing":
                self._register_typing_compile_time_aliases(stmt)
                if self.current_func_def is None and not (
                        self._freestanding_module or getattr(self, "_runtime_port_module", False)):
                    _publish_typing_names(self, stmt)
            if import_module == "abc":
                # A local import is an executing assignment. The names of a
                # module-level one are compile-time aliases here and
                # attributes of the module elsewhere.
                members = list(stmt.names)
                published = []
                if self.current_func_def is None:
                    members = []
                    for name, alias in stmt.names:
                        if not self._import_stores_compile_time_value("abc." + name, alias or name):
                            members.append((name, alias))
                            published.append(alias or name)
                _emit_abc_import(self, stmt.span, names=members, published=published)
            self._bind_assigned_compile_time_import_values(stmt, import_module)
            return
        stmt_names = self._filter_runtime_import_from_names(stmt)
        if not stmt_names:
            return
        if len(stmt_names) != len(stmt.names):
            # Discovery already omitted compile-time-only names. Asking
            # ownership of the original group could turn a native alias
            # into a spurious runtime import of the entire module.
            stmt = ImportFrom(stmt.span, stmt.module, tuple(stmt_names), stmt.level)
        # pcc markers must not enter its lazy module namespace. Other imports
        # first bind real compiled exports, including first-class constructors.
        import_module = self._resolve_relative_import(stmt)
        if import_module == "sys" and any(name == "modules" for name, _alias in stmt_names):
            # This import executes an ordinary binding. A permanent name
            # alias would reread the provider after reassignment and bypass
            # the authoritative local/global owner.
            for attr_name, as_name in stmt_names:
                if attr_name != "modules":
                    member = ImportFrom(stmt.span, stmt.module, ((attr_name, as_name),), stmt.level)
                    self._emit_import_from_unchecked(member)
                    continue
                _emit_owned_import_roots(
                    self, "py_sys_modules", (), local_name=as_name or attr_name,
                    span=stmt.span,
                )
            return
        if import_module == "os.path" and "os" in getattr(self, "_sibling_module_inits", ()):
            _emit_os_path_import_from(self, stmt_names, stmt.span)
            return
        if import_module == "__main__":
            _emit_main_module_import(self, stmt.span, names=stmt_names)
            return
        if import_module == "builtins":
            # An import is an executing assignment, not a permanent compiler
            # alias. Canonical member lookup ignores same-named source locals.
            for attr_name, as_name in stmt_names:
                value = self._emit_native_builtin_callable_value("builtins." + attr_name)
                if value is None:
                    # The module has the classes that are written in Python,
                    # and knows which names there are.
                    _emit_owned_import_roots(
                        self, "py_linked_module_import", (self._pooled_cstr_ptr("builtins", ".import.builtins"),),
                        names=((attr_name, as_name),), span=stmt.span, from_module="builtins",
                    )
                    continue
                if not self._value_is_owned_object(value):
                    value = self._gc_retain(value)
                    self._note_owned_object_value(value)
                local_name = as_name or attr_name
                if self.current_func_def is None or local_name in self._current_global_names:
                    self._ensure_module_global_name(local_name, DynType(name="dyn"))
                root = self._enter_container_temp_root(value, self._fresh("builtin.import.value"))
                old_error = self._current_try_err_block()
                error_target = old_error if old_error is not None else self._ensure_fn_err_exit()
                self._try_err_block = self._make_cpy_operand_cleanup_block(
                    (), (), error_target, "builtin.import.value.error",
                    rooted_pcc_lifetimes=((root, True),),
                )
                try:
                    self._emit_post_call_err_check(stmt.span)
                    current = self.builder.call(
                        self.runtime["pcc_gc_load_ptr"],
                        [ir.Constant(_CSTR, None), self._as_gc_ptr(root)],
                        name=self._fresh("builtin.import.value.current"),
                    )
                    self._store_unpack_target(
                        Name(stmt.span, DynType(name="dyn"), local_name),
                        current, DynType(name="dyn"), value_is_owned=True,
                    )
                finally:
                    self._try_err_block = old_error
                self._leave_container_temp_root(root)
            return
        if import_module == "pcc":
            remaining_builtin_names: list[tuple[str, Optional[str]]] = []
            for binding in stmt_names:
                member_stmt = ImportFrom(stmt.span, stmt.module, (binding,), stmt.level)
                if not self._register_native_builtin_import_from_aliases(member_stmt, import_module):
                    remaining_builtin_names.append(binding)
            if not remaining_builtin_names:
                return
            stmt_names = remaining_builtin_names
            stmt = ImportFrom(stmt.span, stmt.module, tuple(stmt_names), stmt.level)
        if any(native_builtin_import_from_owns(import_module, name)
               for name, _alias in stmt_names):
            # Builtin dispatch owns these names although the module has a
            # compiled provider; the provider binds only the remaining ones.
            remaining_owned: list[tuple[str, Optional[str]]] = []
            for binding in stmt_names:
                member_stmt = ImportFrom(stmt.span, stmt.module, (binding,), stmt.level)
                if not (native_builtin_import_from_owns(import_module, binding[0])
                        and self._register_native_builtin_import_from_aliases(
                            member_stmt, import_module)):
                    remaining_owned.append(binding)
            if not remaining_owned:
                return
            stmt_names = remaining_owned
            stmt = ImportFrom(stmt.span, stmt.module, tuple(stmt_names), stmt.level)

        import_module = self._resolve_relative_import(stmt)
        if library_looks_up_import(self, import_module):
            self._emit_run_time_import_from(stmt, import_module, stmt_names)
            return
        looked_up = [binding for binding in stmt_names
                     if library_looks_up_import(self, import_module + "." + binding[0])]
        if looked_up:
            # ``from . import sslproto``
            for attr_name, as_name in looked_up:
                self._emit_run_time_import(import_module + "." + attr_name, as_name or attr_name, stmt.span)
            stmt_names = [binding for binding in stmt_names if binding not in looked_up]
            if not stmt_names:
                return
            stmt = ImportFrom(stmt.span, stmt.module, tuple(stmt_names), stmt.level)

        # Multi-file compile: if the source module is a sibling being
        # compiled in the same invocation, declare each imported name
        # as an external function (for now only functions — classes and
        # constants are follow-ups) and register in the user-function
        # table so direct calls emit ``call @user_<mod>_<fn>``.
        native_table = self._native_module_exports
        if native_table is not None:
            import_module = self._resolve_relative_import(stmt)
            if import_module in getattr(self, "_sibling_module_inits", ()):
                self._emit_compiled_module_ensure_initialized(import_module)
            remaining_names: list[tuple[str, Optional[str]]] = []
            for attr_name, as_name in stmt_names:
                extension_submodule = None
                extension_submodule_path = None
                if import_module and attr_name != "*":
                    extension_submodule = import_module + "." + attr_name
                    extension_submodule_path = self._resolve_pcc_native_extension_path(
                        extension_submodule
                    )
                if extension_submodule_path is not None:
                    # ``from . import _native`` inside a package names the
                    # extension submodule itself.  Extension modules are not
                    # Python AST siblings and therefore do not appear in the
                    # closed-world export table; resolve their pinned artifact
                    # before treating a missing package export as ImportError.
                    self._emit_native_extension_import(
                        extension_submodule,
                        as_name or attr_name,
                        extension_submodule_path,
                    )
                    continue
                full_submodule = self._native_import_from_submodule(
                    import_module,
                    attr_name,
                )
                if full_submodule is None:
                    full_submodule = self._resolve_relative_import_submodule(
                        stmt,
                        import_module,
                        attr_name,
                    )
                if full_submodule is not None and self._native_export_module_in_program(full_submodule):
                    local_name = as_name or attr_name
                    if full_submodule in getattr(self, "_sibling_module_inits", ()):
                        # Keep the real module object as the import binding as
                        # well as the static alias used by direct cross-module
                        # calls.  Module namespace publication later needs the
                        # object so ``hasattr(wrapper, "submodule")`` observes
                        # the binding created by this statement.
                        self._emit_compiled_module_import(
                            full_submodule,
                            local_name,
                        )
                    self._register_native_module_alias(
                        local_name,
                        full_submodule,
                    )
                    continue
                remaining_names.append((attr_name, as_name))
            if not remaining_names:
                return
            stmt_names = remaining_names
            if self._has_native_import_from_targets(
                stmt,
                import_module,
            ):
                self._bind_native_cross_module_imports(
                    stmt,
                    import_module,
                    native_table.get(import_module, {}),
                )
                return
        elif getattr(stmt, "level", 0):
            import_module = self._resolve_relative_import(stmt)
        if self._register_native_builtin_import_from_aliases(
            stmt,
            import_module,
        ):
            if os.environ.get("PCC_PY_DEBUG_IMPORTS"):
                sys.stderr.write(
                    f"[debug] _emit_import_from returning early for {import_module!r}\n"
                )
            return
        extension_path = self._resolve_pcc_native_extension_path(import_module)
        if extension_path is not None:
            self._emit_native_extension_import_from(
                import_module,
                extension_path,
                stmt_names,
                stmt.span,
            )
            return
        if import_module in getattr(self, "_sibling_module_inits", ()):
            self._emit_compiled_module_import_from(import_module, stmt_names)
            return
        if self._library_import_links_at_run_time(import_module):
            self._emit_library_link_time_import_from(stmt, import_module, stmt_names)
            return
        if os.environ.get("PCC_DEBUG_BOOTSTRAP_TRACE"):
            sys.stderr.write(
                "debug: import_from_unprovided module="
                + str(import_module)
                + " names="
                + ",".join((a or "") + ":" + (b or "") for a, b in stmt_names)
                + "\n"
            )
        if import_module == "sys" and not _import_from_level_or_zero(stmt):
            self._emit_native_sys_import_from(stmt, stmt_names)
            return
        if self._import_resolves_at_run_time(import_module):
            self._emit_run_time_import_from(stmt, import_module, stmt_names)
            return
        _emit_unprovided_import_from_error(self, import_module, stmt_names, stmt.span)

    def _emit_native_sys_import_from(self, stmt, names) -> None:
        """``from sys import names``, where some name is not one of the
        aliases _register_native_builtin_import_from_aliases binds.

        sys has no module object to read, so each name is bound, in order,
        to the native value ``sys.<name>`` lowers to; a name with none
        raises CPython's ImportError (``... from 'sys' (unknown location)``).
        """
        for attr_name, as_name in names:
            single = ImportFrom(span=stmt.span, module="sys", names=((attr_name, as_name),))
            if self._register_native_builtin_import_from_aliases(single, "sys"):
                continue
            projection = None
            override = self._native_module_attr_global_if_exists("sys", attr_name)
            if override is not None:
                projection = ("source", override)
            elif attr_name != "*":
                projection = self._native_sys_attribute_projection(attr_name)
            if projection is None and attr_name != "*" and "sys" in getattr(self, "_sibling_module_inits", ()):
                # sys.__getattr__ has the names of _sys_tools.
                _emit_owned_import_roots(
                    self, "py_compiled_module_import_by_name", (self._pooled_cstr_ptr("sys", ".import.sys"),),
                    names=((attr_name, as_name),), span=stmt.span, from_module="sys",
                )
                continue
            if projection is None:
                previous = self._current_try_err_block()
                target = previous if previous is not None else self._ensure_fn_err_exit()
                saved_cpy = self._cpy_operand_cleanup_block
                self._try_err_block = _import_from_error_block(
                    self, None, "sys", attr_name, target,
                )
                self._cpy_operand_cleanup_block = self._try_err_block
                try:
                    self._emit_builtin_exception_and_branch(
                        "AttributeError",
                        "module 'sys' has no attribute " + repr(attr_name),
                        stmt.span,
                    )
                finally:
                    self._try_err_block = previous
                    self._cpy_operand_cleanup_block = saved_cpy
                return
            root = self._emit_slot_call_namespace_value(
                projection, attr_name, stmt.span, "import.sys." + attr_name,
            )
            _bind_owned_import_root(self, as_name or attr_name, root, stmt.span)
            self._release_slot_call_roots((root,))

    def _register_extern_scaffold_imports(self, stmt: "ImportFrom") -> None:
        """Track ``from pcc.extern import extern, c_int, ...`` bindings
        so the Name-based check in :meth:`_maybe_register_extern_assign`
        can recognize the ``extern`` factory call.
        """
        if not hasattr(self, "_extern_bindings"):
            self._extern_bindings: dict[str, str] = {}
        for attr_name, as_name in stmt.names:
            local = as_name or attr_name
            if (
                stmt.module == self._IR_RUNTIME_COMPAT_MODULE
                and attr_name in self._IR_RUNTIME_COMPAT_HELPERS
            ):
                provider = self._IR_RUNTIME_PROVIDER_MODULE
                info = self._ir_runtime_compat_helper_export(attr_name)
                if info is None:
                    # No module of this compile provides the helper: the
                    # import resolves where it runs, as any import of a
                    # module the compile does not provide.
                    self._plan_unprovided_import_global(local, stmt.module)
                    continue
                self._bind_native_cross_module_export(
                    local_name=local, src_module=provider,
                    attr_name=attr_name, info=info,
                )
                continue
            self._extern_bindings[local] = attr_name

    def _ir_runtime_compat_helper_export(self, attr_name: str):
        """The compiled provider's export behind a ``pcc.ir.compat`` helper,
        or None when no module of this compile provides it."""
        provider = self._IR_RUNTIME_PROVIDER_MODULE
        return (self._native_module_exports or {}).get(provider, {}).get(attr_name)

    def _register_unsafe_scaffold_imports(self, stmt: "ImportFrom") -> None:
        """Track ``from pcc.unsafe import load_i64, ...`` bindings.

        These names are compiler intrinsics; no runtime import or CPython
        module object should be emitted for them.
        """
        if not hasattr(self, "_unsafe_bindings"):
            self._unsafe_bindings: dict[str, str] = {}
        for attr_name, as_name in stmt.names:
            if attr_name == "*":
                continue
            if not self._is_unsafe_intrinsic(attr_name):
                raise NotImplementedError(f"unknown pcc.unsafe intrinsic {attr_name!r}")
            local = as_name or attr_name
            self._unsafe_bindings[local] = attr_name
