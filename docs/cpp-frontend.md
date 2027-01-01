# Owned C++ frontend

The target is complete C++17 and its required standard-library/runtime surface,
with NumPy 2.4.4 as the first real integration corpus. A parser is only the first
step: semantic analysis, object lifetime, ABI lowering and execution must be
implemented and independently tested. The target chain must not invoke an
external C/C++ compiler, Clang/LLVM, host Python or libpython.

## Entry points and current boundary

The public driver selects the owned C++ frontend for `.cc`, `.cpp`, `.cxx`,
`.c++` and `.C` translation-unit names. For example:

```sh
pcc example.cpp --emit-obj example.o --no-cache
pcc example.cpp --emit-llvm example.ll --no-cache
```

C++ source uses the owned preprocessor with `__cplusplus=201703L`, without C
extension cleanup or the fake C standard headers. Conditional preprocessing
preserves C++ boolean/alternative tokens and 64-bit intmax/uintmax signedness,
including ternary arm conversions and exact integer division. Unsupported or
undefined live operations diagnose. The default C preprocessor behavior is
unchanged. Explicit include paths and
`--cpp-arg=-std=c++17` are supported; other dialects and missing library features
fail explicitly. Unsupported C++ is never retried with the C parser.
`pcc.frontends.cpp.CppParser().parse(source, filename)` remains available for
frontend development. Existing C passes, code generation and owned emitters are
reused. C++ source participates in compilation-cache content identity.

Physical line endings follow N4659 [lex.phases]/1: LF, CRLF and lone CR each
denote one newline. The C++ parser maps these to LF in its private lexer input,
matching the owned preprocessor, without changing the original source or its
receipt hash. Direct-parser line/column diagnostics count physical lines and
characters within each line (or honor supplied `#line` markers); ordinary
quoted literals cannot contain unescaped physical newlines. Unicode
line/paragraph separators are not physical newline aliases.
Macro expansion and phase-2 splicing (including continued line comments and
split tokens) remain owned by `preprocess_cpp`; the direct parser development
entrypoint is not a replacement for that preprocessing pipeline.

The public CLI object-emission tests execute those exact objects using the owned
ELF linker and an ABI startup observer, then compare with an explicit G++17
reference. File dependencies use the same owned preprocessor and C++ semantic
main discovery, without C's system-preprocessor/regex fallback. Mixed-language
and directory dependencies of a C++ input are explicitly rejected until owned
discovery is implemented. These are
host-compiler tests, not native pcc1 or full-runtime final
link/run qualification. Final linking still uses the existing runtime archive
requirements. Directory collection, make-derived C++ projects, complete C++17
and the complete NumPy build remain open; scalar entry routing does not establish
those capabilities.

Cross-target callers must give `CppParser(target_triple=...)` the same target as
the C generator's pass context; do not infer the target's scalar model from the
Python host.

The first implementation is independent recursive descent with an operator
precedence expression parser. It reuses PCC's native C lexer for the accepted
token spellings, but does not use the C LALR parser. Identifiers are buffered
without typedef classification; `Scope` resolves their type/value role when
consumed. `T(a);` is recognized tentatively as a declaration only when lookup
finds a type; speculation restores the token cursor and makes no declarations.
A local value hides an outer type, including in function parameter scopes. An
object, a function or an enumerator also hides a class or an enumeration of its own scope,
which `struct S`, `enum E` and `S::` still find
([tests](../tests/cpp/test_cpp_hidden_class_names.py)).

Named declarators now share a recursive syntax component. The public frontend
admits redundant grouping around scalar, function, parameter and typedef names,
without changing lookup or overload identity. The richer syntax model retains
pointer/reference/array/function chunks, per-level cv qualifiers, qualified-name
segments and callback payloads. Those are syntax records, **not** permission to
erase reference/array/lifetime semantics. The public semantic gate now admits
single-level builtin object pointers and free-function chunks; the separate
`parse_plain_name` reader remains scalar-name-only. Six grouped-name programs, including
a two-translation-unit case, have host-owned emitted execution and separate
G++17 byte-oracle tests; this is not a native C++ driver qualification.

Currently accepted semantics are deliberately narrow: arithmetic/builtin-pointer free functions,
arithmetic/void/pointer aliases, prototypes, single-object block declarations, nested lexical
blocks, scalar arithmetic/comparison/logical operators, direct calls, returns,
if/else and while with break/continue. Types keep canonical C++ identity
and rank, even when `long` and `long long` have the same storage width. Target
width/signedness and ordinary integer-literal candidates reuse the owned C ABI.
`__int128` and `unsigned __int128`, and their names `__int128_t` and `__uint128_t`,
rank above `long long` where the target has them, which is everywhere but Windows and
wasm64 ([tests](../tests/cpp/test_cpp_wide_integers.py)). A 128-bit bit-field is diagnosed.
A typedef or alias with the GNU attribute `vector_size` names a vector of integers or
floating-point numbers with the arithmetic, bitwise and comparison operators, subscripts,
braced lists and casts of the same size
([tests](../tests/cpp/test_cpp_vector_types.py)). The logical operators, a vector condition of
`?:`, constexpr vectors and a member whose vector type has a lowered alignment are diagnosed.
By-value arithmetic overloads use per-argument standard-conversion ranks, not a
sum of costs; unresolved or ambiguous calls fail before lowering. Selected calls,
initializers, assignments, returns and arithmetic operands carry explicit C AST
conversions. The builtin-pointer increment below adds its own conversion and
qualification rules. Reference, user-defined and full template overload rules
remain unimplemented, not silently approximated by the arithmetic/pointer slice.

Single-level pointers to the implemented arithmetic types or cv void now retain
structural pointee identity. `const` on the object and `const` on its pointee are
separate: assignments cannot write through a const pointee or reseat a const
pointer. Top-level parameter const is ignored for function identity but retained
inside the function body. Address-of and indirection preserve lvalue type;
pointer initialization, assignment, parameters and returns use checked C AST
pointer types and explicit conversions. `nullptr` and zero-valued integer
**literals** are null pointer constants; arbitrary zero-valued expressions and
`false` are not. Contextual/direct-initialization of bool from nullptr remains
distinct from disallowed implicit copy-initialization and argument conversion.
Pointer equality, object-to-void conversions, const addition and pointer-to-bool
are supported; const removal and implicit void-to-object conversions diagnose.
Overload ordering retains qualification and pointer-to-bool tie-breaks, not just
numeric conversion ranks. Null conversions to differently qualified pointer
types remain indistinguishable. Repeated pointer parameter types use Itanium
substitutions, checked independently against G++17's exported names.

The GNU spellings `__restrict` and `__restrict__` on object pointers retain
their qualification through type aliases, template substitution and C AST
projection. Top-level parameter qualification is removed for function
identity. Nested qualification participates in conversions and Itanium
symbol names. [Restricted pointer tests](../tests/cpp/test_cpp_restricted_pointers.py)
also check that `restrict` remains an ordinary C++ identifier. Restricted
references and member function qualifiers remain outside this support.

Named non-template records accept `alignas` on the class declaration.
The strongest nonzero request up to 4096 bytes applies to the complete
record, including arrays and derived records with empty bases. The
[layout tests](../tests/cpp/test_cpp_record_alignment.py) compare actual
member addresses and array stride with a separate C++17 build. A request
below the natural alignment is invalid (`cpp.invalid-alignment`). `throw` of a
class with an alignment above 16 bytes is diagnosed.

Objects of block scope accept `alignas` with any power of two
(`block_alignment.py`). The [tests](../tests/cpp/test_cpp_block_alignment.py)
check addresses above the stack's own alignment, also for class objects and
in templates. Objects at namespace scope, static objects of a block and inline variables
take `alignas` too
([tests](../tests/cpp/test_cpp_object_alignment.py)).

C++17 assignment sequences the RHS before the LHS. Computed lvalues lower to an
owned statement-expression containing one converted RHS temporary and one LHS
evaluation; C's existing assignment policy is unchanged. Assignment result
values are supported, and an assignment to a scalar is an lvalue of its left
operand. Compound assignment, pointer arithmetic/order, multilevel/function/member
pointers, references, arrays, pointer type-pattern/deduction
overload sets were outside that pointer increment. Bounded complete-object
construction and normal-exit destruction are now described below; allocation
and unmodeled lifetime paths still fail explicitly. These increment boundaries
do not reduce the C++17 goal.

The function-template increment admits deduced, by-value arithmetic type
parameters. A template retains `TypeParameter` identities, a structured `Pattern`
body, and definition-point name/candidate bindings; it is not source text to
reparse or a C AST with `T` replaced by `int`. Only a selected, successfully
substituted instance is checked through the same conversion/operator/call Sema
and lowered into existing C nodes. Repeated calls reuse one instance. A selected
body error is an error, not permission to fall back to a worse overload.
Non-template functions win equal conversion sequences. Templates are ordered by
the shapes of their parameters. An order that is not modeled fails explicitly.
For unqualified dependent calls, including calls inside member templates,
the definition can supply an empty overload set. Instantiation adds functions
only through the associated types and namespaces ([temp.dep.candidate]).
A later ordinary declaration cannot make a scalar-only call valid. A missing
name at instantiation produces `cpp.undeclared`.

Scalar comparison/equality/logical results retain C++ `bool` identity rather
than inheriting C's `int` result type. Lowering inserts explicit `_Bool` casts
and reuses the C generator's short-circuit branch nodes, not an eager helper
call. Shift operands undergo independent integral promotions. `if`/`else` and
`while` conditions are contextually converted to bool, and unbraced substatements
have their own lexical scopes. Templates retain these statements as patterns
and re-check them after substitution. A condition of `if`, `switch`, `while` or
`for` can declare an object, and `if` and `switch` can start with an
init-statement (`condition_declarations.py`). The object is destroyed when the
statement ends, in a loop at the end of each iteration. A `constexpr`
declaration, a declaration in `if constexpr` and a loop step that names the
object of the condition are diagnosed
([tests](../tests/cpp/test_cpp_condition_declarations.py)).

The void/return increment admits void free-function results, explicit discarded
expressions and `return;` / `return void_expression;`. A sole unnamed `void`
parameter (including an alias) denotes an empty signature; named or additional
void parameters are errors, never removed to make a call fit. Void objects and
value-consuming uses of void expressions are rejected before C lowering.
Template return checks are repeated after substitution. A selected invalid body
cannot fall back to a worse overload. Returned calls and explicit-discard child
expressions remain in the C AST, so their effects are evaluated before return
or statement completion; no lifetime semantics are erased by this scalar slice.

The emitted fundamental template signatures use Itanium parameter identities
and substitutions, including the dependent return type. Two translation units
can instantiate the same function.

Inline functions, functions that a class defines in its body and implicit
instantiations are weak definitions. So is a member that is defined after its class
and says `inline` in the class, at the definition or at both
([tests](../tests/cpp/test_cpp_inline_members_after_class.py)). A unit emits only those that it calls or
whose address it needs, so a header adds no reference to what its unused inline
functions call. An explicit instantiation is always emitted. That of a class emits the member functions,
static data members and member classes that the unit defines. `extern template int f<int>(int);`
is accepted, and a unit still defines the specializations that it uses. A branch of an
`if` statement that a constant condition never takes is checked, but it is not
emitted unless a label leads into it. A call in a dead operand of `?:`, `&&` or
`||` still needs a definition. The
[tests](../tests/cpp/test_cpp_shared_definitions.py) link two units and compare
the emitted functions. `extern "C" inline` works like other inline functions
([tests](../tests/cpp/test_cpp_inline_functions_across_units.py)). Windows has no shared definitions yet.

On x86-64 Linux, `long double` has the x87 format as a value, an argument, a result
and an overload ([scalars](../tests/c/test_owned_x87_scalar_abi.py),
[records](../tests/cpp/test_cpp_owned_x87_records.py)). Two parts are missing there: a
local object initialized from a constant that holds one, such as `S s{1.25L}`, is
refused by the owned backend, and the runtime's `printf` writes `%Lf` unchanged.
Linux arm64, whose format is binary128, has no value or call lowering for it, and the
frontend diagnoses it at the source instead of treating it as `double`.

Fundamental free-function
names use their Itanium encoding; this is not an implementation of all Itanium
ABI rules or MSVC ABI. `main` has its C++ fallthrough-zero and no-use rules.

Every accepted name is resolved before constructing existing `c_ast` nodes.
The lowering test feeds those nodes to the actual `CCodeGenerator` and owned
`pcc.ir.ir.Module`. This preserves the C frontend's ABI, arithmetic and backend
implementation rather than introducing a second code generator. No source text
is stripped or emitted as Python/C to simulate missing language semantics.

### Function templates bound once per specialization

A free function template keeps its body tokens and is bound separately for each
specialization (`retained_templates.py`) when one of these holds:

- it is `inline`, `static` or `constexpr`, or has default template arguments
- it has a default argument for a parameter
- it takes or returns a pointer, such as `T *` or `buffer<T> *`, or takes a
  reference other than `T&`, or takes a class by value
- its signature names `typename T::type`, or has a trailing result type
- it has a parameter of enumeration type, or a parameter or result of function pointer
  type, also one named by an alias; so can a member template
  ([tests](../tests/cpp/test_cpp_callback_template_signatures.py))
- its body has a dependent cast, a variable template bound per specialization, a name such as `T::member`, `T{}`, a compiler
  builtin, a jump, `throw`, `try`, a class template-id, or a call `f<T>(x)` of another such template
- its body has a form that a `Pattern` has no rules for, such as a call of a member function, a list
  after `return`, `new`, `switch` or an enumerator
- a call deduces or names a class, an enumeration, an array or a function for it, or a pointer to
  one, as in `plus(a, b)` with two classes. That call moves the template here, with every other
  template of the unit whose specializations are still to be bound (`bind_tokens`).

A nondependent name is still looked up as of the template's definition; only
argument-dependent lookup sees later declarations. `if constexpr` leaves the
discarded statement out of an instantiation, and `static_assert` is checked in
each one
([tests](../tests/cpp/test_cpp_template_static_assertions.py)). Other templates keep
the `Pattern` lane above ([lane tests](../tests/cpp/test_cpp_template_argument_lanes.py)). A body
that no call instantiates can stay unchecked. External
specializations are weak definitions on x86-64 Linux and macOS arm64.

`T::type` in a signature or in a default argument (`class T = typename
Tag::type`) removes the template from overload resolution when the argument has
no such type. Class templates accept `typename T::type` in data
members and aliases, not in member function signatures.

A type in a signature may have an argument that is an expression over the
parameters, as in `EnableIf<sizeof(T) == 4> * = nullptr` or
`If<IsSame<T, float>(), int, T>` (`retained_types.py`). It keeps its tokens and
is parsed for each specialization. A failure there removes the candidate.
Two declarations are the same if their tokens agree after each parameter is
replaced by its position. Nothing is deduced from such a type. The symbol of
an external function encodes the expression as the Itanium C++ ABI does
(`expression_abi.py`). The [symbol tests](../tests/cpp/test_cpp_template_expression_symbols.py)
compare 52 forms with the names of a C++17 reference. An expression without an
encoding is diagnosed. An internal function gets a private name.

The same holds for `V<T, N / 2>`, an expression inside the template-id of a
parameter, for `V<T>` where the omitted default argument depends on `T`, for
`decltype(T() * U())` as a type or a template argument, and for a trailing
`-> decltype(a == b)`. Deduction uses the other parameters. The
expression is then bound for the specialization, with the function parameters in
scope for `decltype`, and must give the argument's type. Operands that are
invalid there remove the candidate. The
[signature tests](../tests/cpp/test_cpp_signature_expressions.py) compare these
forms with a C++17 reference.

`T &&` deduces `T` as an lvalue reference from an lvalue, and references
collapse. `const T &&` is an ordinary rvalue reference.

A default template argument of a class, alias or function template can depend
on the parameters before it, as in `template <class T, class V = Plain<T>, bool =
Small<V>()>` or `class U = decltype(fake<T>()->data())` (`template_defaults.py`). It is
bound for each template-id that omits the argument. The template-id itself must have no
dependent arguments. A member template can use its defaults before it is defined. The
declaration of another function template that has defaults must be its definition.

The default argument of a function parameter is bound when a call of the
specialization uses it, in the scope of its declaration. The parameters that
it covers take no part in deduction ([definition tests](../tests/cpp/test_cpp_function_template_definitions.py)).
A function template can end in `...`, also after a reference parameter
([tests](../tests/cpp/test_cpp_decltype_and_ellipsis_forms.py)).

An array parameter of such a template may have bounds, as in `int a[2]`, `T a[N]` or
`T a[][N]`, and a bound can be an expression with the template parameters, as in
`char (&)[sizeof(T)]`. Local arrays may have a dependent or a deduced bound. Functions and
templates can also return a reference or a pointer to an array
([tests](../tests/cpp/test_cpp_array_results.py)).

Two declarations are the same template if their signatures agree after the parameters
are renamed, also where they write an alias or `typename T::type` in different ways, and their default
template arguments are merged ([tests](../tests/cpp/test_cpp_template_redeclarations.py)).
The name of an alias template in a signature stands for its type-id. Arguments that the resulting type does
not show are substituted too, so `std::void_t<...>` can disable a template
([tests](../tests/cpp/test_cpp_alias_substitution.py)).

A reference to an array, as in `T (&a)[N]`, binds the array itself
(`array_references.py`). The call deduces the element type and the bound, also for
constructor and member templates and from string literals. Partial ordering
prefers `T (&)[N]` to `T &`
([array reference tests](../tests/cpp/test_cpp_array_references.py)).

A parameter such as `const basic_string<typename X<T>::type, U> &` deduces `U` alone, and the call compares the member
type after the substitution. Partial ordering takes such a type as equal only to the same member of the
same type, and skips a parameter without another template parameter
([tests](../tests/cpp/test_cpp_function_template_ordering.py)).

A template with such a signature may be declared and not defined. The
specializations that the unit names then refer to another unit, which must
instantiate them explicitly. `f<int>` is a value when it names one template and
the other arguments have defaults, so `&f<int>` and `a::template f<int>` can
initialize a function pointer. A pointer's type, an explicit specialization and an explicit
instantiation choose the most specialized of several templates
([tests](../tests/cpp/test_cpp_explicit_template_declarations.py)).

A function can be a template argument, as in `template<typename T, int (*f)(T) =
nullptr>` (`function_arguments.py`). The argument is the name or the address of
one function, `f<int>`, or `nullptr`. Its name in the body is a value, and a call
through it is a direct call. A template specialized for a function without
external linkage has none either. Member function templates may have such
parameters too. A parameter of the type `R (C::*)(...)`, whose class can be an earlier parameter, takes `&C::f` or
`nullptr`. References and pointers to objects with static storage are arguments as well
(`object_arguments.py`, [tests](../tests/cpp/test_cpp_object_template_arguments.py)), and `template <auto N>` takes
its type from the argument (`placeholder_parameters.py`, [tests](../tests/cpp/test_cpp_placeholder_parameters.py)).
An overloaded function behind `&C::f` is diagnosed.

`noexcept`, `const`, `&` and `&&` are parts of a function's type and of its symbol name
([tests](../tests/cpp/test_cpp_function_type_qualifiers.py)). A pointer to a data member has the type
`T C::*` and holds the offset of the member, or -1 for null (`data_member_pointers.py`,
[tests](../tests/cpp/test_cpp_data_member_pointers.py)). One that is a member or an array element is diagnosed.

`template <> R f<A>(P)` specializes a free function template explicitly
(`explicit_specializations.py`). It must come before the first use of that
specialization. One of a deleted template is an ordinary function, and one can be deleted
itself ([tests](../tests/cpp/test_cpp_function_template_specializations.py)). Constructors, destructors,
operators and conversion functions of a class template can be specialized, and a specialization can be only
declared ([tests](../tests/cpp/test_cpp_specialized_special_members.py)). The arguments of a specialization can name private members
([tests](../tests/cpp/test_cpp_names_in_specializations.py)). Explicit
specializations of constructor templates, and of member templates of a specialization, are diagnosed.

A function template that a unit only declares is an external reference, which an explicit instantiation or
specialization of another unit defines ([tests](../tests/cpp/test_cpp_definitions_in_other_units.py)).
Partial ordering also compares templates that end in an ellipsis and templates that a using-declaration brings
from a base ([tests](../tests/cpp/test_cpp_ordering_of_member_templates.py)).

### Variable templates

`template<...> static T v[] = {...};` keeps its tokens, and each use binds them
for its arguments (`retained_variable_templates.py`). The template can have
every kind of parameter that a function template can have. Its type is a scalar
or an array, also of classes with trivial special members, and its initializer
must be constant. It can be `constexpr`.

A variable template with external linkage must be `constexpr`, with or without
`inline`, and have arithmetic or enumeration type
([tests](../tests/cpp/test_cpp_external_variable_templates.py)). Its uses are values.
It becomes an object only where its address is needed, and all units share that
object. The last parameter of either kind can be a pack, as in
`template<class T, class... A> constexpr bool v = ...;`.

`template <> ... v<A> = ...;` replaces the initializer and
may have another type. It must precede the first use. A `constexpr` variable
template can also have partial specializations, with or without packs, which
match and order like those of a class template (`variable_template_partials.py`,
[tests](../tests/cpp/test_cpp_variable_template_partials.py)). A variable template that is not `constexpr` has
one object for each specialization in the program, which code can initialize
([tests](../tests/cpp/test_cpp_variable_template_objects_and_symbols.py)). Members, explicit
instantiation and an initializer that names its own specialization are diagnosed.

### Type traits

The compiler answers `__is_constructible(T, A...)`, `__is_convertible(T, U)`,
`__is_trivially_copyable(T)` and the like (`type_traits_queries.py`), and
`<type_traits>` is built on them. A question about a construction, an
assignment or a conversion selects the function that the initialization would
call (`initialization_queries.py`). Only an ill-formed initialization answers
no. One that pcc does not implement is diagnosed, because "no" would be wrong.
The [trait tests](../tests/cpp/test_cpp_type_traits.py) compare the answers
with a reference compiler.

A class whose destructor, or every copy operation, is deleted is not trivially
copyable, and one without a usable default constructor is not trivial
([class]/6). Some compilers count these classes as trivial.

`std::common_type` follows the type of a conditional expression and a program's
specializations ([tests](../tests/cpp/test_cpp_common_type.py)). `<type_traits>`
lacks `aligned_storage`. The swappable traits
find a `swap` as an unqualified call does ([tests](../tests/cpp/test_cpp_array_and_swap_traits.py)).
`<utility>` has `std::cmp_less`, `std::in_range` and the other integer comparisons of C++20.

### Class templates and member templates bound per specialization

A type in a template can be written with its class-key, as in
`template<class T> struct S make(T)` ([tests](../tests/cpp/test_cpp_class_key_types.py)). Such a
template is a function template. A class-key can also stand before a name with template
arguments, as in `struct Box<int> box` or `struct Box<T>::Inner *`, wherever a type can
([tests](../tests/cpp/test_cpp_names_after_class_keys.py)). It must agree with the class, and `struct` and
`class` agree. After a class-key and a name, `final` is a specifier only if `{` or a base clause
follows. Otherwise it is the name of an object, as in `struct Point final = {3, 4};`. A
class-key before a dependent qualified name, as in `struct T::B`, is diagnosed.

A qualified name can declare a specialization or the definition of a class template in an
enclosing namespace, as in `template<> struct std::hash<Key>`
([tests](../tests/cpp/test_cpp_outer_specializations.py)).
[Class partial specializations](../tests/cpp/test_cpp_compile_time_class_partials.py)
can deduce a type through `const`, pointer and reference layers and compare
repeated parameters by identity. For example, `const T*` wins over `T*`
for a pointer to const. A class template distinguishes `T&` from `T&&`
in deduction, member aliases and mangled names.
The frontend deduces the type patterns in both directions and
diagnoses incomparable matches. A pattern may name a class template-id, as in
`struct P<C<T>>` ([tests](../tests/cpp/test_cpp_partial_template_ids.py)), and a member type of one
([tests](../tests/cpp/test_cpp_dependent_named_types.py)), but
not one with an omitted default argument.

Nothing is deduced from an argument with `typename`, `decltype` or an alias
template that hides its arguments in this way, as in `struct D<T, std::void_t<typename T::type>>` or
`struct D<T, std::enable_if_t<sizeof(T) == 1>>`. It keeps its tokens, and the
other arguments give the parameters. The specialization matches if the tokens
then form the actual argument, and does not match if they form no type
([tests](../tests/cpp/test_cpp_nondeduced_specializations.py)). Partial ordering
compares the tokens of such arguments, with the types that the other arguments give for the parameters:
`struct P<T *, typename A<T *>::type>` wins over `struct P<T, typename A<T>::type>`
([order](../tests/cpp/test_cpp_specialization_order.py),
[pointers and class templates](../tests/cpp/test_cpp_order_of_formed_arguments.py)). Two matches that this
comparison leaves without an order are diagnosed. A specialization can be
declared before it is defined ([tests](../tests/cpp/test_cpp_explicit_template_declarations.py)).

The type of a constant parameter can depend on earlier parameters, as in
`template<class T, std::enable_if_t<std::is_integral_v<T>, int> = 0>`
([tests](../tests/cpp/test_cpp_dependent_value_parameters.py)). Partial
specializations can name such a parameter ([tests](../tests/cpp/test_cpp_alias_substitution.py)).

A class template keeps its body tokens, and each specialization is parsed as an
ordinary class (`retained_class_templates.py`). The definition itself is also
checked once for errors that do not depend on the parameters, as far as
`class_templates.py` has rules for its members. A member body is bound when
something uses it, so an error in an unused member is not reported. A member that
is used and has no definition is an external reference, because another unit can
instantiate it explicitly. `alignas` applies to data members and to the class, also
in a partial specialization, and `decltype(...)` can name a base class ([forms](../tests/cpp/test_cpp_class_template_forms.py),
[bodies](../tests/cpp/test_cpp_specialization_bodies.py)). The default argument of a member function
and the definition of a member class are also bound for a use only, so they can be invalid for some
template arguments ([tests](../tests/cpp/test_cpp_lazy_member_instantiation.py)).

Members can be defined after the class (`outside_members.py`): functions, constructors,
destructors, conversion functions, member templates and static data members, also those
of a partial specialization, and with other parameter names than the class has. The
template keeps the tokens of the definition, and each specialization reads them when
it is complete. The use of a member can come first. Each unit that uses a static data
member has a weak definition of it, whose initializer must be constant. `template <>` before
`int C<int>::f() { ... }` or `int C<int>::n = 2;` replaces one member of an implicit
instantiation, and the members of an explicit specialization are defined without it.
`template class C<int>;` emits every member that has a definition there, and
`extern template class C<int>;` is accepted. A later declaration of a class template can
add default template arguments. Diagnosed are a member of a class template with a pack, a member template with one, a
copy or an assignment that is defaulted after its class, and a constexpr one that the class only
declares
([tests](../tests/cpp/test_cpp_outside_members.py)).

A member template of an ordinary class can be declared in the class, also with
`noexcept` or a dependent type, and defined after it. `template <> int C::f<int>(int)`
declares or defines one specialization, and `template int C::f(long);` instantiates one
([tests](../tests/cpp/test_cpp_member_template_definitions.py)). If a typed Pattern has no rules for a
form in its body, the tokens of the body give each specialization
([tests](../tests/cpp/test_cpp_array_members.py)). The same for a member
template of a class template's specialization, for constructors and inside the class is
diagnosed. Templates can have static and `thread_local` locals, one object for each
specialization. A public `~C() = default;` that destroys nothing leaves a class trivially
copyable and literal ([tests](../tests/cpp/test_cpp_trivial_destructors.py)).

A class can have class templates as members, also unions, templates with a pack and partial
specializations. A member of a class template is a template of its own for each specialization of
the class, as in `typename A::template rebind<U>::other`, and can be a template template argument,
as in `F<C<int>::template Box>`. A declaration in the class cannot take the name of a template
parameter ([temp.local]/6). An argument can declare a class, as in `Tag<struct width_tag>`.
Unnamed member classes and anonymous unions work in a class template too. Diagnosed are a member
template of a class template that is defined outside it, and a class first named inside a function
([tests](../tests/cpp/test_cpp_member_class_templates.py)).

A class can name its members while its own definition is being read, also as a specialization that is not
complete ([tests](../tests/cpp/test_cpp_names_in_open_classes.py)). The name of a class inside it means that class, also when a
base has the same name ([tests](../tests/cpp/test_cpp_injected_class_names.py)).

The base of a class template may be a template parameter, `typename T::type` or a
template-id of the parameters (`inheritance.py`). It is bound with the
specialization, and unqualified names in the class do not look into it
([temp.dep]/3). Specializations may derive from other specializations of the
same template. Instantiations can be nested 1024 deep, the limit of the reference compiler, and
`cpp.unsupported.instantiation-depth` reports more. The
[base tests](../tests/cpp/test_cpp_template_parameter_bases.py) list the forms.

Member function templates are bound the same way if the class is, or if they
are `constexpr`, have default arguments or use one of the forms listed for
function templates (`retained_member_templates.py`).
Explicit arguments work in `x.f<A>()`, `x.template f<A>()` and `C::f<A>()`.
Partial ordering selects between member templates that are both static, or have the same object
qualifiers ([member tests](../tests/cpp/test_cpp_member_function_template_instances.py)).

The last parameter of a class template, a variable template or an alias template in a
namespace can be a pack of types or of integral and enumeration constants, also of a type
that an earlier parameter names (`template<class T, T... N>`). Each specialization has a
known number of elements, for which the compiler writes the definition out
(`variadic_templates.py`). An expansion works in member and base types, function parameters,
calls, braced lists and template arguments, and so do fold expressions and `sizeof...`.
Unnamed packs such as the one in C++17 `std::void_t` still check each supplied argument.

A class partial specialization can have several packs, as in `struct S<R(A...)>`,
`struct S<R (C::*)(A...) const>` and `struct S<L<A...>, L<B...>>` (`partial_packs.py`).
The arguments of a specialization tell which lengths are possible, and each becomes an
ordinary partial specialization, also in a member class template
([tests](../tests/cpp/test_cpp_member_class_template_packs.py)). Between two that match, a parameter that is no pack is
more specialized than an expansion ([temp.class.order]). `<utility>` builds
`make_index_sequence` on these forms. Several bases `T...`
are supported. A member can be defined outside such a class
([tests](../tests/cpp/test_cpp_outside_template_members.py)), but not one of a partial specialization
([class pack tests](../tests/cpp/test_cpp_class_parameter_packs.py)).

A template parameter can be a template itself, as in `template<template<class> class C>`
(`template_template_parameters.py`). The argument is a class template or an alias template that
accepts what the parameter accepts, so its other parameters need defaults. A partial specialization
and a call deduce `C<T>` from a specialization. The arguments that `C<T>` leaves out must be the
defaults (CWG 2398). A specialization or a function whose list matches only because a pack of the
argument takes several parameters comes after all others, as in the reference compiler. A class or
alias template can take a trailing pack of templates. Each template must match the declared
parameter list before the body expands uses such as `Predicates<T>...`. A private member template
can be passed from its class or a friend. The recipient names the template parameter, while
spelling the original member still requires access. A nested pack of templates,
a default in the inner list and a value parameter there whose type depends on another parameter
are diagnosed
([template template parameter tests](../tests/cpp/test_cpp_template_template_parameters.py)).

A function template, a member template or a constructor template can have packs of
types or of constants (`parameter_packs.py`), several when the call deduces each of them, as in
`int f(L<A...>, L<B...>)`. The call gives the number of elements,
and the compiler writes the declaration out for these numbers (`pack_expansion.py`): function
parameters, `f(std::forward<A>(a)...)`, fold expressions, braced lists, template arguments and
`sizeof...`. Overload resolution, partial ordering, explicit arguments and symbol names treat it as the
one template that it is. It can be declared first and defined later, also outside its
class. An expansion can name the pack of a class together with that of its member template, as in
`g(T(u)...)`, and both must have the same length. Two function parameter packs in one function
are diagnosed. A template that is not implemented is diagnosed only where it is called.
A pack can also expand to the arguments of a class template without one, as in `const std::map<T...> &`
([pack tests](../tests/cpp/test_cpp_function_parameter_packs.py)). A parameter, a local object or a capture hides a
pack of the same name in its scope, and a mem-initializer can expand a pack in its arguments
([tests](../tests/cpp/test_cpp_pack_scopes.py)).

A class can declare or define friend functions and friend function templates, and name friend
classes, class templates and their specializations, also before their declaration. A friend that
the namespace does not declare itself is found only by argument-dependent lookup. A friend that a
class template defines is bound when it is called. Friend declarations in unions, friend functions
of local classes, constructors, destructors and member templates as friends, and members of a
class template specialization as friends are diagnosed
([friend tests](../tests/cpp/test_cpp_friend_functions.py)).

A parameter `const B<T> &` or `B<T> *` also accepts a class that derives from one
specialization of `B` ([temp.deduct.call]/4.3). `X::template f<A>()` names a member template of
a dependent class. A `T &&` parameter takes an array argument as an lvalue, a function can
return a reference to an array, and references that a template argument makes collapse
([form tests](../tests/cpp/test_cpp_tuple_language_forms.py)).

Alias templates work in namespaces and in classes
(`alias_templates.py`). One in a namespace may be declared again if it names
the same type. In
`const C name = expression`, where `C` is a class template, the arguments come
from an expression that already is a specialization of `C`. `auto` works for local objects and for
`static constexpr` members.

### Operators and calls

Operator functions can be members, free functions or templates. An expression
with a class operand considers the members of the left operand's class and the
functions that ordinary and argument-dependent lookup find (`operators.py`). A
call by name, such as `operator++()` in a member function, works too, also with
the class as in `Base::operator=(other)`, which assigns the base subobject even
when the assignment is implicit. `x = {...}` calls the `operator=` that takes
the list, or assigns a new value of a scalar or aggregate type
([tests](../tests/cpp/test_cpp_assignment_operands.py)). The right operand is evaluated first
([tests](../tests/cpp/test_cpp_class_assignment_operands.py)). Members and other
functions compete in one overload resolution. Operands without a class consider
the functions with a parameter of their enumeration type
([tests](../tests/cpp/test_cpp_enumeration_operators.py)). The built-in operators compete too, with the
types that the conversion functions of the operands give
([tests](../tests/cpp/test_cpp_logical_operator_candidates.py)). Operators and conversion functions can be virtual, and an object
with a conversion to a function pointer can be called
([tests](../tests/cpp/test_cpp_virtual_operators_and_member_pointers.py)).

Member functions, operators and member templates can end in `&` or `&&`. The
value category of the object then takes part in overload resolution, and the
qualifier is in the symbol name. A function that returns `const S` gives a const
object to the call on its result. Conversion functions with such a qualifier are diagnosed
([tests](../tests/cpp/test_cpp_ref_qualifiers.py)).
For [member arrow](../tests/cpp/test_cpp_retained_class_templates.py),
the receiver is evaluated once. Each selected non-static member supplies
the next receiver until a pointer is reached. A repeated receiver type
and value category diagnoses a cycle. Operator lookup follows the same
rules as ordinary members and respects hiding and access.
`&&` and `||` with an operand of class or enumeration type call an overloaded operator if
one is viable. Such a call evaluates both operands, the left one first
([tests](../tests/cpp/test_cpp_logical_operator_functions.py)). Overloaded `,` and unary `&`
remain outside this subset.

### Deleted functions, calls and allocation

`= delete` works for functions, members, constructors and destructors
(`deleted_functions.py`). A deleted function takes part in overload resolution,
and only a use of it is an error. A deleted function template can be a member or a
constructor. Deleted virtual functions are diagnosed.

A function that ends in an ellipsis can return a class object that is not trivially copied, as
`std::string format(const char *, ...)` does ([tests](../tests/cpp/test_cpp_variadic_class_results.py)). A
virtual function can end in an ellipsis, also a pure one and one of a class template
([tests](../tests/cpp/test_cpp_variadic_virtuals.py)). An override of such a function of a second base
class is diagnosed, because its table entry would have to pass the unknown arguments on.

A block may declare a function, as in `int f(int);`
(`block_functions.py`). The declaration names a function of the enclosing
namespace. Inside a template, with a local type or with a class result it is
diagnosed.

A call may name a function that is declared `noexcept` or `[[noreturn]]`. The
definition of a `[[noreturn]]` function traps where it would return
(`noreturn.py`); a virtual one is diagnosed. A free function may have a
trailing result type, except `decltype`. Comma expressions work in statements,
conditions and `return`.

`new (std::nothrow) T` returns null when the allocation fails, and
`::operator new(n)` and `::operator delete(p)` work by name with `<new>`.
Ordinary and placement new accept `T`, `T()`, `T(args)` and `T{args}` for
scalars, aggregates and classes, and `p->~T()` of a scalar type does nothing. The name in `p->~T()` can be
qualified, an alias or a template-id ([tests](../tests/cpp/test_cpp_explicit_destructor_names.py)). A
braced initializer of `new T[n]` is diagnosed
([tests](../tests/cpp/test_cpp_new_initializers.py)). `new T[n][m]` allocates an array of arrays
([tests](../tests/cpp/test_cpp_gnu_declaration_words.py)).
An unevaluated `new`, as in `decltype` or `noexcept`, calls no allocation function.
On macOS arm64, `pcc.build(..., kind="sharedlib")` supplies the same weak
allocation defaults as an executable when the C++ objects need them.
The [shared library tests](../tests/c/test_owned_shared_api.py) check that
the defaults stay private, user replacements win and an extension can
export just its entry point. Allocation failure in ordinary `new` throws
`std::bad_alloc`.

### Exceptions

`throw`, `try`, `catch` and rethrow work on macOS arm64, Linux x86-64 and Linux
arm64 (`exceptions.py`, `lifetimes.py`, `class_temporaries.py`; N4659
[except]). An exception destroys the complete automatic objects and temporaries
of every function it leaves, in the reverse order of construction. It also
destroys the complete bases and members of an object whose constructor fails,
and a new-expression frees its storage. Handlers match by type, by base class
and by pointer conversion. An exception that leaves a `noexcept` function, or a
destructor that runs because of another exception, calls the function that
`std::set_terminate` has installed, or `abort`.

The unwinder has no tables. The instructions at the return address of a call
tell it what to do there: enter a landing in this function, pass on to the
caller, or terminate (`pcc/backend/self_backend_unwind.py`). It walks the frame
pointers and calls no function outside the program's own support unit
(`exception_runtime.py`), which every executable and shared library contains
for itself. An exception therefore crosses only functions that pcc compiled
from C++, and terminates the program at a C function or a function of another
compiler.
A function that calls `alloca` with a variable size cannot have a landing.

The [exception tests](../tests/cpp/test_cpp_exceptions.py) compare the order of
construction, destruction and handling with a reference compiler, on macOS
arm64 and on Linux x86-64.

`noexcept(expression)` counts every function that the expression would call,
also constructors, conversions and the destructor of its value
([tests](../tests/cpp/test_cpp_noexcept_operator.py)). The condition in
`noexcept(condition)` of a function template is bound for each specialization
that an expression names (`exception_specifications.py`). A member function's
condition is bound in the complete class, and that of a class template's member
only when an expression names the member. The condition of a constructor,
destructor or conversion function that is no template is bound where it is
written, so it cannot name a member that the class declares later.

The body of a function, also of a member or a template, can be a
function-try-block ([tests](../tests/cpp/test_cpp_function_try_blocks.py)).

These are diagnosed: function-try-blocks of constructors and destructors, the `noexcept` operator in a template
definition that does not keep its tokens, `throw()` on
a free function, exception objects aligned to more than 16 bytes, and all
exceptions on Windows, where `__cpp_exceptions` is not defined.
`std::current_exception` keeps the original exception alive by reference.
`std::rethrow_exception` shares that object with a separate chain of active
handlers, including when called from the original handler.
`std::nested_exception` captures the current exception at construction.
See the [propagation tests](../tests/cpp/test_cpp_exceptions.py).
`std::uncaught_exceptions` is missing.

The constructor of a declared local object may bind a `const T &` parameter to a
temporary. A constructor may leave out, value-initialize or copy a member whose
class has only implicit, trivial special members.

The [constructor tests](../tests/cpp/test_cpp_explicit_constructors.py)
cover the following C++17 [dcl.constexpr] and [class.base.init] cases.

| Construction | Status | Boundary |
| --- | --- | --- |
| In-class `constexpr` constructor called at run time | supported | Its parameters have literal types, it gives every member a value, and it calls no function that is not `constexpr`. The constructor keeps its explicitness and inline linkage. |
| `thread_local` objects | supported | A scalar, a class object or an array of scalars. Each thread has its own object, which code initializes and destroys if the constant initializer does not suffice. |
| Constant objects of class type | supported | The constructor and the functions that it calls run in the compiler. A class with virtual functions, virtual bases or a base that reuses its tail padding, and an array of objects with constructors, are diagnosed. |

Two evaluators give the value of a call in a constant expression. The first
binds the function body with the values of the arguments (`constant_calls.py`).
It takes arithmetic, enumeration and pointer operands and a body of blocks,
`if`, `static_assert`, type aliases, const scalar objects and `return`. Every
expression can use it. The second runs the C code that the frontend makes from
the expression (`constant_evaluation.py`). It takes over where the language requires
a constant: in `static_assert`, array bounds, template arguments, enumerators,
`case`, `if constexpr`, `noexcept`, `alignas`, `constexpr` objects and the
initializers of objects with static storage. There a function can also loop,
assign, call by reference, and use local arrays, class objects, unions, lambdas
and pointers into an object. It binds the bodies of templates that the
expression calls, and each is still bound once.

An access outside an object or its lifetime, a read of an object that has no
value or is not constant, signed overflow, an exception that leaves the
expression and a call of a function that is not `constexpr` make the expression
no constant. Allocation, virtual calls, member pointers,
wide strings, `goto`, the order of two members of one object, more than 512
nested calls and more than 4194304 steps have no modeled value, which is
reported as a gap and not as an error of the program. A braced initializer
still needs a value from the first evaluator to prove that it does not narrow. An
omitted argument has the value of its default argument. Explicit
specializations of function templates can be `constexpr`. The tests compare
[calls](../tests/cpp/test_cpp_constant_calls.py),
[members](../tests/cpp/test_cpp_constexpr_member_functions.py),
[pointers](../tests/cpp/test_cpp_pointer_constants.py) and
[statements and objects](../tests/cpp/test_cpp_constant_evaluation.py) with a reference compiler.

A `volatile` type is a distinct template argument, partial specialization pattern
and mangled name. Every access to a volatile object of scalar type is one load or
store of the output ([tests](../tests/cpp/test_cpp_volatile_objects.py)). Pointers and references to
volatile classes read and write members that way ([tests](../tests/cpp/test_cpp_volatile_classes.py)). Volatile class
objects and volatile member functions stay under `cpp.unsupported.volatile`. Partial specializations also
match `T[]` and `T[N]`, and `char16_t` and `char32_t` are distinct types
([tests](../tests/cpp/test_cpp_qualified_template_types.py)).

A bit-field ([class.bit], `bit_fields.py`) can have each integral and enumeration type of at most
64 bits, a constant width up to the size of the type, and no name. A `bool` has the width one
([layout and execution tests](../tests/cpp/test_cpp_boolean_bit_fields.py)). The layout is that of the
Itanium C++ ABI on macOS and Linux ([tests](../tests/cpp/test_cpp_bit_fields.py)). A bit-field
narrower than `int` is promoted to `int`, all updates work, and a reference to a const type binds
to a temporary object. A default member initializer of a bit-field is a C++20 extension, and the
preprocessor still advertises C++17. Diagnosed are wider widths, unnamed bit-fields of a
union, `c ? s.a : s.b` between two bit-fields, the update of an update's result, and on Windows
all but `bool`.

The [thread storage tests](../tests/cpp/test_cpp_constinit_thread_local.py)
use C++20 [dcl.constinit] as the reference for this extension. `static`,
`thread_local` and `constinit` stand in any order, in an unnamed namespace or
with `static` ([scalar tests](../tests/cpp/test_cpp_thread_local_scalars.py)).
The initializer
binds the selected constructor by overload and uses its parameter positions
and default member values in declaration order. A thread-local address is
never a static address constant ([block tests](../tests/cpp/test_cpp_block_thread_local.py)). `constinit` applies to
each variable with static or thread storage duration: of a namespace, a class or a block. An
initializer that code would run is diagnosed ([tests](../tests/cpp/test_cpp_constinit.py)). The object of an
inline function or a template specialization is one weak definition for all
units.

Code initializes a `thread_local` object that needs it (`thread_objects.py`,
[tests](../tests/cpp/test_cpp_thread_objects.py)). In a block the thread does it when it first
reaches the declaration. In a namespace the first use of such an object by a thread
initializes all those of the unit, in the order of their definitions: a use calls the wrapper function of
the Itanium C++ ABI, which gives the address. Destructors run at the end of the thread, and those
of the main thread before static objects are destroyed. An object whose class has a constructor or
a destructor and every variable with external linkage have the wrapper, as clang has it on macOS: a unit that only
declares a variable cannot tell whether code initializes it. `constinit` and GNU `__thread` promise that none does, so
their objects are named directly. Inline `thread_local` variables, and all these objects on Windows, are diagnosed. A
static data member can be `thread_local` ([tests](../tests/cpp/test_cpp_internal_objects.py)), and `C::m` and `c.m` are such uses too.

The [gradient mode program](../tests/cpp/fixtures/pytorch_grad_mode.cpp)
links with PyTorch's original `c10/core/AutogradState.cpp` and
`c10/core/GradMode.cpp`. It checks the six initial flags, nested guard
cleanup and whole-object replacement. On Darwin it also creates four
pthreads and checks that each has a separate state. The expected process
status is 42. This probe covers only the state and guards.

### Pointers to functions

Pointers to functions, also of functions that return references, are objects, members, array elements, parameters and
results, also in tables at namespace scope (`function_pointers.py`). The target
type selects one function of an overload set or one specialization of a function
template, also as an argument of an overloaded function (`overload_sets.py`,
[tests](../tests/cpp/test_cpp_overload_sets.py)). No analysis assumes that a call
through a pointer cannot throw. Functions with an ellipsis are diagnosed.
A function can return such a pointer without an alias, as in `int (*pick(bool))(int)`
([tests](../tests/cpp/test_cpp_function_results.py)). As in GCC and Clang, the language linkage is no
part of a function type, so a C++ definition matches its declaration in `extern "C"`. In the templates that
are bound per specialization the type can be dependent, as in `R (*)(A...)`, and a call deduces it.
A reference can refer to a function ([tests](../tests/cpp/test_cpp_function_references.py)), also one that is a
member. `decltype` gives the type of a function, and one of an overload set is a failed substitution, so
`decltype(&T::f)` can test for a member ([tests](../tests/cpp/test_cpp_types_of_overloaded_functions.py)).

Classes by value work in calls through pointers and through virtual functions. The caller then
follows the convention that the types give: the address of the result object, and the address of an
argument that is not passed as a C aggregate
([tests](../tests/cpp/test_cpp_indirect_class_calls.py)). A class in the type can be incomplete until a call needs it.

A function can be declared with a parameter or a result of an incomplete class
(`pending_signatures.py`). The class must be complete where the function is defined or called.
Its C declaration follows the class, because the convention depends on the layout
([tests](../tests/cpp/test_cpp_pending_signatures.py)).
Also a function or a constructor that is defined in a class can name a class that is complete only
later: a member class ([tests](../tests/cpp/test_cpp_later_member_classes.py)), the enclosing class, or a specialization
with one of them as an argument. Virtual functions, function types and definitions outside the class can too
([tests](../tests/cpp/test_cpp_incomplete_class_signatures.py)).
A specialization can also define members and friends with values of a class whose definition is being
read, such as the class that derives from it. They are declared when that class is complete
([tests](../tests/cpp/test_cpp_awaited_classes.py)).

A pointer to a non-static member function has the layout that the Itanium C++
ABI gives it on each target (`member_pointers.py`). `&C::f`, null values, tables
of such pointers, calls through `.*` and `->*`, `==`, `!=` and conversion to `bool` work.
A pointer to a virtual function calls the function of the object's class
([tests](../tests/cpp/test_cpp_virtual_operators_and_member_pointers.py)). The type of the target selects
one of several overloaded functions ([tests](../tests/cpp/test_cpp_addresses_of_overloaded_members.py)) or a
specialization of a member template ([tests](../tests/cpp/test_cpp_member_templates_by_target.py)), but not for a template argument, a comparison or the result of
a function that names its type without an alias. Conversion to a derived
class's pointer and Windows targets are diagnosed. `f<int>` is also a value for a static member template `f`.

### Jumps

`goto` and labels work in functions, member functions, function templates, member
templates and members of class templates
([tests](../tests/cpp/test_cpp_goto.py)). A jump past an initialization is an error, also for a `case` label.
A jump out of the scope of objects destroys them, and one back over a declaration makes a new object
(`jumps.py`, [tests](../tests/cpp/test_cpp_jumps_and_lifetimes.py)).

An `asm` statement in a function has the operands of GNU C (`asm_statements.py`,
[tests](../tests/cpp/test_cpp_asm_statements.py)). The [C how-to](c-howto.md#7-gnu-extensions) lists
the templates that have an implementation. `asm goto`, operands of class type and `asm` in a namespace are diagnosed.

### Class values

A complete nonempty class without a base, virtual function, destructor or copy
constructor of its own is passed, returned, copied and assigned as the C
aggregate of the same layout (`class_values.py`), also when a member is an empty
class ([tests](../tests/cpp/test_cpp_aggregate_class_members.py)). Its other constructors do not
change that, except on Windows, where the result of a function with such a class
type is diagnosed. Unqualified calls with class arguments use argument-dependent
lookup. A prvalue that needs an object gets a temporary. If the result could
still refer to it, as in `make().begin()`, the temporary lives in the enclosing
block.

A derived class whose copies are trivial is passed and returned as a C aggregate when each base
that has data is a field of its own type in the C record (`class_values.py`). A class with a
virtual base, or with a member in the tail padding of a base, uses the caller's storage or is
diagnosed ([tests](../tests/cpp/test_cpp_derived_class_values.py)). An object of a derived class
initializes a base object, a parameter, a member or a result of the base type with a copy of its base part.
When a base result has caller-owned storage, the selected constructor can bind
the base part of a derived temporary, local, or reference. A derived temporary is
destroyed after result construction. Initializing a trivial local from a derived
prvalue with a destructor remains open.

A conditional expression selects between objects, xvalues and class values of
any kind. An operand of another type is converted to the class of the other one,
and only the selected arm constructs the result object
([tests](../tests/cpp/test_cpp_conditional_class_values.py)).

A class with a destructor or copy constructor is returned in storage that the
caller provides (`class_result_objects.py`). A local object that every `return`
names is built there, so nothing is copied or moved. The caller passes the address
as the hidden first argument on x86-64 and in `x8` on AArch64.

A temporary of such a class lives until its full-expression ends
(`class_temporaries.py`). It is destroyed in reverse order, and only if the
expression constructed it, which matters for `&&`, `||` and `?:`. A local reference
keeps the temporary that it binds for its block. An array member of a temporary, as in
`make().text`, is an xvalue that lives as long as the temporary
([tests](../tests/cpp/test_cpp_array_members.py)). A constructor that is not
`explicit` also converts an argument, an initializer, a returned value or an
assigned value to its class ([over.match.copy]).

A constructor can be a template that its class defines
(`constructor_templates.py`). Initialization deduces its arguments, also from a
function name or a closure, and it is never a copy constructor. It can still fit
an object of the class better than the implicit copy, as `T(U &&)` fits one that
is not const. Where such a template would initialize a by-value argument, a
result or a capture, the use is diagnosed
([tests](../tests/cpp/test_cpp_constructor_templates.py)). It can be declared first and defined outside the class
([tests](../tests/cpp/test_cpp_constructor_template_definitions.py)).

A namespace object of a class with constructors or a destructor is constructed
before `main`, in the order of the unit, and destroyed at exit in the reverse
order, together with the functions given to `atexit`
(`dynamic_initialization.py`). `T a(1);` is an object unless the clause can be a
parameter list. An object whose construction is a constant expression, as in
`std::atomic<int> n{0};`, has its value before any of this code runs, also if the class has
a destructor (`constant_objects.py`, [tests](../tests/cpp/test_cpp_constant_namespace_objects.py),
[namespace tests](../tests/cpp/test_cpp_namespace_class_objects.py)). An aggregate can take its
value from a call, and an object of an unnamed namespace can be declared before it is defined
([tests](../tests/cpp/test_cpp_internal_objects.py)). A declaration can define a class and objects of it
([tests](../tests/cpp/test_cpp_declarator_forms.py)).

Function templates, members of class templates and member templates can return
such a class too. The result of a specialization is classified after
substitution ([tests](../tests/cpp/test_cpp_template_class_results.py)).

An assignment calls the `operator=` that overload resolution selects, also for a
value of another type, and evaluates the right operand first
([tests](../tests/cpp/test_cpp_assignment_functions.py)). It can be a member template, which
never replaces the implicit copy assignment, and the left operand can be a temporary, as in
`std::tie(a, b) = f()`. An argument of another class is converted by a converting
constructor of the parameter's class.

A data member can be a reference (`reference_members.py`). The C record
holds the address of the referent. The member is bound by a mem-initializer or
an aggregate list and keeps its referent when the object is copied. Each
mem-initializer is a full-expression, so its temporaries are destroyed before
the next one starts ([tests](../tests/cpp/test_cpp_reference_members.py)). A default member initializer can
bind it to an object, and a static data member can be a reference
([tests](../tests/cpp/test_cpp_bound_reference_members.py)). One that would bind a temporary object is
diagnosed.

For a parameter of such a class the caller constructs the object, passes its
address and destroys it at the end of the full-expression
(`class_parameters.py`), as the Itanium C++ ABI says. Each call evaluates a
default argument of a class or reference type, and one that needs the storage of
a list. A default argument can be a braced list
([tests](../tests/cpp/test_cpp_braced_default_arguments.py)). Passing such a class through an
ellipsis is an error where it is evaluated. `c ? S(1) : S(2)` is diagnosed
([tests](../tests/cpp/test_cpp_class_parameters.py)). The
[temporary tests](../tests/cpp/test_cpp_class_temporaries.py) and
[result tests](../tests/cpp/test_cpp_class_result_objects.py) compare the order of
construction and destruction with a C++17 reference.

An arithmetic argument bound to a const reference can supply a reference
result in the same full-expression. The compiler reserves distinct local
storage and evaluates the argument only when the call runs. The
[selection tests](../tests/cpp/test_cpp_minmax.py) check nested calls,
short-circuiting and the first argument's identity on ties. Constant evaluation
of these calls remains open.

`<algorithm>` has the C++17 algorithms, `std::shift_left`, `std::shift_right` and
`std::lexicographical_compare_three_way`
([tests](../tests/cpp/test_cpp_algorithm_header.py)). Objects are only moved, and
the numbers of comparisons are within the bounds of the standard also for
adversarial input. The algorithms that may allocate a buffer fall back to a
slower form without it. The overloads with an execution policy are missing.
`<string>`, `<vector>` and `<memory>` also show `std::copy`, `std::fill`, `std::equal` and the other
algorithms of `__pcc_algorithm_base.h`.
Those that C++20 makes `constexpr` are declared so. `<numeric>` has the C++17 operations and
`std::midpoint` ([tests](../tests/cpp/test_cpp_numeric_header.py)).
The storage operations of `<valarray>` include construction, assignment, resize,
indexing, range iteration, swap and sum. Slices and expression operations remain open.

In C++20, `<ranges>`, `<iterator>` and `<algorithm>` have the parts of
`std::ranges` that need no constraints (`__pcc_ranges.h`, `__pcc_ranges_algorithm.h`,
[tests](../tests/cpp/test_cpp_ranges_header.py)): `begin`, `end`, `size`, `data`,
`empty` and their variants, `iterator_t` and the related types,
`enable_borrowed_range`, `dangling`, `borrowed_iterator_t`, `subrange`, `advance`,
`distance`, `next`, `prev`, and the algorithms as function objects, with sentinels
and projections. `<functional>` has `std::identity` and the comparisons of
`std::ranges`. An overload takes part if the expressions that it evaluates are
valid, so a type that only lacks an axiom of a concept is accepted. The concepts of iterators and ranges, such
as `std::input_iterator<I>`, are constants of type `bool` with the same names, because `requires` is not
implemented ([tests](../tests/cpp/test_cpp_iterator_concept_constants.py)). `<version>` has the feature-test
macros of parts that are complete. Views,
adaptors, `sample`, `shuffle` and pointers to members as projections are missing.

Aggregates may contain arrays of classes whose special members are trivial,
with brace elision and string initialization, and so may local variables. An
array of such classes can also have static storage. Its initializer holds
constants and the addresses of functions, objects and string literals, also
after a cast to another pointer type. The clauses can also be class values, and a class with public
bases is an aggregate, whose first clauses initialize the bases
([tests](../tests/cpp/test_cpp_aggregates_with_bases.py)). Leaving out the braces of an empty
base or member is diagnosed. In `struct D : B { D() : B({1}) {} };` the list
initializes the parameter of the copy or move constructor of the aggregate `B` ([tests](../tests/cpp/test_cpp_members_from_braced_lists.py)).

A static array can also have elements with a constructor or a destructor
(`class_arrays.py`, [tests](../tests/cpp/test_cpp_constructed_static_arrays.py)).
A constant evaluation gives it its values where the standard calls the initializer
constant, as it does for one object. Other arrays are constructed before `main`, or
when a function first reaches them, and destroyed at exit. A class can have
`static constexpr` arrays of any literal type, and it can leave the bound of a static
array to the definition. An `inline` array needs a constant initializer.

A class need not define its special members, also when its base or members have
their own (`implicit_members.py`). The implicit and the defaulted constructors,
copies, moves, assignments and destructors then call the functions of these
subobjects, or are deleted if one has no usable function. A copy that calls
nothing stays a C structure copy. These functions are emitted once per program
like other inline functions, and only when a program uses them. Aggregate
initialization with clauses for members that need such functions, `A(A &) =
default` and classes whose only constructors are defaulted copies are
diagnosed ([tests](../tests/cpp/test_cpp_implicit_members.py)).

An empty class whose copies and destructor are implicit can be a tag: `T{}`,
`S<1>{}` and by-value parameters work, also when the class has constructors
(`empty_values.py`). On
macOS arm64 and x86-64 Linux such an argument occupies no register and no stack,
so the C function has no parameter for it. On AArch64 Linux it takes the place of a
byte without a value. Windows also passes a byte, which stays diagnosed.
Assignment evaluates its operands and copies nothing. Functions return an empty class by value and a local object can be
copied from one. A derived class converts to its base
in a by-value or `const Base&` parameter, and the nearest base wins.

A class can have several base classes and virtual ones (`base_graph.py`,
`inheritance.py`). Their layout is that of the Itanium C++ ABI (`base_layout.py`),
except that a virtual base without data has a table pointer of its own. A
conversion adds the offset of the base and keeps a null pointer null; the place
of a virtual base comes from the table of the object. Each base with virtual
functions at another address has its own table, whose entries adjust the object
address (`virtual_tables.py`). A virtual function of a class template is instantiated when its table is needed
([tests](../tests/cpp/test_cpp_virtual_function_instantiation.py)). While a base is constructed or destroyed, the object
has the tables of that base. Only the constructor of the complete object constructs
the virtual bases. A unit has the tables of a class with virtual bases only if it constructs or destroys a complete
object of that class ([tests](../tests/cpp/test_cpp_virtual_base_tables.py)). Two subobjects of one empty class that would share an address
and covariant results that refer to a base at another address are diagnosed
([tests](../tests/cpp/test_cpp_multiple_inheritance.py)).

`dynamic_cast` and `typeid` use the type records that handlers use
(`type_information.py`). `std::type_info` has no virtual destructor, and both are
diagnosed on Windows ([tests](../tests/cpp/test_cpp_dynamic_types.py)).

`using Base::member;` in a class can change the access of the member, and the functions
that it names join those of the class (`member_using.py`,
[tests](../tests/cpp/test_cpp_member_using_declarations.py)).

`object.C::member` and `object.C<T>::member` name data members, functions and templates
of the class or of a base (`qualified_member_calls.py`).

For a [getter property](https://learn.microsoft.com/cpp/cpp/property-cpp)
declared with `__declspec(property(get=read))`, an explicit object or pointer
access calls the non-static getter once. Scalar results by value are supported.
The property takes no storage. Setters and indexed properties are unsupported
([tests](../tests/cpp/test_cpp_getter_properties.py)).

`static_cast` converts pointers and lvalues between a class and its bases in
both directions, `void *` to an object pointer, and a class value to `void`
(`static_casts.py`). `static_cast<T &&>` of an lvalue is an xvalue. References
and parameters bind to its object, and `decltype` gives `T &&`
([cast tests](../tests/cpp/test_cpp_static_cast_objects.py)).

`static_cast<T>(x)` and `(T)x` for a class `T` construct the value of `T(x)`.
A using-declaration can name an
operator, as in `using a::operator<<`. A template definition in front of a
using-declaration keeps the meaning that its names had there. `std::is_standard_layout` follows
[class]/7 ([class query tests](../tests/cpp/test_cpp_class_casts_and_queries.py)).

A braced list can be an argument, a returned value or the initializer of a
scalar or a class (`braced_lists.py`). The type of the selected parameter
decides what the list makes. Overload resolution ranks lists by
[over.ics.list], and constructors that take a `std::initializer_list` come
before the others ([over.match.list]), also when they are templates that deduce the element. The array of such a list belongs to the
enclosing block, or to the full-expression if its elements have destructors.
A declared object of type `std::initializer_list` keeps its elements as long as it lives itself, and so
does a declared aggregate with such a member (`list_objects.py`, [tests](../tests/cpp/test_cpp_declared_lists.py)).
This holds in a block, for the list of a range-based `for`, and with static storage. A reference to a
braced list, a `thread_local` list and a constant expression that reads the elements are diagnosed.
Aggregates with a destructor, and list arguments that leave out the braces of a
subaggregate, are diagnosed ([list tests](../tests/cpp/test_cpp_braced_lists.py)).
A parameter `const T (&)[N]` or `T (&&)[N]` takes a list too, and a template
deduces `T` and `N` from it. An rvalue array such as `std::move(a)` binds to
these parameters. A list with one string literal, and one for an array of
arrays, are diagnosed ([tests](../tests/cpp/test_cpp_array_argument_lists.py)).
The conversions `T{}` and `T{x}` and the objects `T a{x};` and `T a = {x};`, also
those with static storage and `static constexpr` members, take a pointer, an
enumeration or an arithmetic type. An integer initializes an enumeration with a
fixed underlying type directly, as in `std::byte{7}`, unless that narrows it
([tests](../tests/cpp/test_cpp_scalar_list_initialization.py)). `decltype(x)` can be the type
of such a conversion or qualify a member, as in `decltype(v)::value_type(3)`.

Range-based `for` works for arrays, lists and classes with `begin` and `end`
as members or as associated functions (`range_loops.py`). `auto` declares block
objects, also with `*`, `&` and `&&`, from `=`, `(...)` or `{...}`
(`placeholder_types.py`), and it can be `volatile` ([tests](../tests/cpp/test_cpp_volatile_placeholders.py)). Objects declared `decltype(auto)` are diagnosed
([loop tests](../tests/cpp/test_cpp_range_loops.py)).
`auto [a, b] = f();` names the elements of an array, the members of a class, or
what `get<i>()` gives for a class with `std::tuple_size`, also in a range-based
for statement and an init-statement (`structured_bindings.py`). Only C++20 lets
a lambda capture such a name. Bindings of bit-fields and at namespace scope, and
copies of arrays of arrays, are diagnosed
([tests](../tests/cpp/test_cpp_structured_bindings.py)).

The initializer of a block object, of `C(...)`, `C{...}` or of `new C(...)` can give
the arguments of a class template, as in `std::lock_guard guard(mutex);`
(`deduction_guides.py`). Overload resolution chooses among the deduction guides of
the source, the constructors of the primary template and a copy. The declarators of
one declaration have to deduce the same type. Objects with `static` or `constexpr`
or at namespace scope, aggregates without a guide and alias templates are
diagnosed. The library templates below have their guides
([tests](../tests/cpp/test_cpp_library_deduction_guides.py), [tests of lists](../tests/cpp/test_cpp_deduction_from_lists.py),
[deduction tests](../tests/cpp/test_cpp_class_template_deduction.py)).

A function can leave its result type to its first `return` statement
(`deduced_results.py`): `auto`, `auto &`, `const auto &`, `auto *` and
`decltype(auto)`, in functions, members, templates and class templates. The body
is bound once, when it is defined, or for a specialization when a call needs the
type. A use before that is rejected, as are statements that give other types
([deduced result tests](../tests/cpp/test_cpp_deduced_results.py)).

The left operand of a comma can be any class value, and so can the right one. An
operator function for the comma takes part if one is viable. One whose only
parameters are enumerations is diagnosed
([comma tests](../tests/cpp/test_cpp_comma_expressions.py)).

Each lambda-expression defines a closure class
(`closures.py`). Automatic objects, `this` and init-captures can be captured,
by copy or by reference, and a capture default captures what the body names.
Copies are constructed in the closure object, which then has the destructor and
the copy and move constructors of a class with such members. The result type can
be deduced. Closures can be template arguments, and a specialization for one is
local to the unit. The function of a generic lambda is a member template with a
parameter for each `auto`, also for a pack such as `auto... xs`. A closure without captures
converts to a pointer to function, also in `+[] { ... }` (`closure_pointers.py`,
[tests](../tests/cpp/test_cpp_closure_pointers.py)). An `auto` inside
another type, as in `Box<auto>`, that conversion of a generic lambda, `*this`
captures, copies of arrays, and static closure objects with init-captures are diagnosed
([lambda tests](../tests/cpp/test_cpp_lambda_expressions.py)). Default arguments and default member initializers can
hold a lambda-expression ([tests](../tests/cpp/test_cpp_default_lambdas.py)).

Local arrays, member arrays and `new T[n]` can have elements with constructors
and a destructor (`class_arrays.py`). The elements are constructed in order, an
exception destroys the complete ones in reverse, and the implicit copies and
moves of a class copy its arrays element by element. `new T[n]` stores the number
of elements where the platform's C++ ABI has it
([array tests](../tests/cpp/test_cpp_class_arrays.py)).

An assignment to a class object evaluates its right operand first, also when
it calls an operator function
([order tests](../tests/cpp/test_cpp_assignment_order.py)).

A mem-initializer can be a braced list, for a member, a member array of scalars
or the base. A constructor can delegate to another one of its class; an exception
in its own body then destroys the object (`mem_initializers.py`). A `constexpr`
constructor that delegates is diagnosed
([mem-initializer tests](../tests/cpp/test_cpp_mem_initializers.py)). A derived
class finds the injected-class-name of its base, so `Id(c)` can initialize the
base `Id<crc, long>`. Where bases are several specializations of one template,
the name needs its arguments.

Parameters, results and locals can be rvalue references (`references.py`). They
bind to an xvalue or to a temporary, which a local reference keeps for its
block. A reference that is bound to a member, a base or an array element of a temporary object keeps the whole
object ([tests](../tests/cpp/test_cpp_temporary_lifetimes.py)). Move constructors and move assignments take part in overload resolution,
and `return` moves an automatic object when such a constructor exists. The
reference declarators of a name that denotes a reference collapse. Array
members of an xvalue and `c ? std::move(a) : std::move(b)` are diagnosed. The owned `<utility>` has
`move`, `forward`, `swap`, `pair` with its conversions, comparisons and `get`, and `in_place`
([reference tests](../tests/cpp/test_cpp_rvalue_references.py),
[header tests](../tests/cpp/test_cpp_utility_header.py)).

The owned `<tuple>` has `tuple` with its constructors, assignments and comparisons,
`get` by position and by type, `make_tuple`, `tie`, `ignore`, `forward_as_tuple`, `tuple_cat`,
`apply` and `make_from_tuple`. Each element is a member of a chain of classes, so no class
needs several bases. `std::tuple t(1, 2)` deduces its elements
([tests](../tests/cpp/test_cpp_tuple_header.py)).

A `constexpr` object at namespace scope can have class type, and an `inline` variable is
one object for all units (`inline_variables.py`, [tests](../tests/cpp/test_cpp_inline_variables.py)).
Code can initialize it, change it and destroy it, also if it is a static data member of a class or of a
class template ([tests](../tests/cpp/test_cpp_inline_objects.py)). The first unit that starts initializes the
object, under a guard. Diagnosed are an `extern` declaration in front of the definition and
`static inline auto` members.

A class may have anonymous unions (`anonymous_unions.py`).
Their members belong to the scope of the class. One of them can have a default member
initializer, which a constructor or an aggregate uses if nothing else initializes the union
([tests](../tests/cpp/test_cpp_anonymous_union_defaults.py)). Such an initializer in
`union { ... } u;`, or in a nested anonymous union, is diagnosed.

An anonymous structure, as in `union { struct { int max, min; }; int rune; };`, is a GNU extension with
the same rules for names ([tests](../tests/cpp/test_cpp_anonymous_structures.py)). A constructor can
initialize any number of its members. Diagnosed are members with special members of their own, `const` or
reference members and default member initializers in it.

A union with a name can have functions, constructors, a destructor, static members, friends, member
templates and one default member initializer (`variant_members.py`). A member can have any class. A
constructor initializes the member that it names, or the one with the default member initializer,
and no other one. The default constructor is deleted if a member has a constructor and none of these
rules picks a member. A member whose copy, assignment or destructor is not trivial deletes the
implicit one of the union, and of a class with an anonymous union. No destructor destroys the member
([tests](../tests/cpp/test_cpp_union_functions.py)). The definition of a member class can declare
members too, as in `union V { ... } v;`.

Copy and move members can be
defaulted in the class (`defaulted_copies.py`). Every special member can be defaulted after its
class, as in `T::~T() = default;`, but not the copies of a class template.

`struct A::B { ... };` and `enum class A::E { ... };` define a class or an enumeration that a class or
a namespace declares ([tests](../tests/cpp/test_cpp_outside_definitions.py)). For a class template this is
`template <class T> struct A<T>::B { ... };` ([tests](../tests/cpp/test_cpp_outside_member_classes.py)). A
specialization reads the definition where a use needs the complete class. Diagnosed are this form with a
parameter pack or for one specialization only, a function or a class of `B` that is defined outside `B`,
and new parameter names that also mean something else.

### Constants, `<array>`, `<atomic>` and `<functional>`

A block can declare `constexpr` and `static constexpr` objects of arithmetic,
enumeration and pointer type with `=` and of class type, and arrays of scalars or
trivial classes (`block_constexpr.py`, [tests](../tests/cpp/test_cpp_constant_tables.py)), and `static`
objects of scalar type with a constant initializer or of trivial class type
without one (`local_statics.py`). One declaration can have several of them. The type can be `auto`, `const auto *` or another placeholder
type that the initializer completes. Any other object
with static storage in a block is initialized when control first reaches it
(`local_static_objects.py`, [tests](../tests/cpp/test_cpp_local_static_objects.py)): one thread
does it while others wait, a later call tries again if it throws, and the destructor runs at
exit. A class object that a constant initializes has its value before any code runs, and no guard. The
guard variable follows the Itanium C++ ABI. All units share the object of an inline function
or a template specialization, except in constructors and destructors, where it is diagnosed. So are a
static reference to a temporary object, and such objects on Windows. The value of a constant object of a block can be
used where the object itself does not exist
([tests](../tests/cpp/test_cpp_constant_block_objects.py)).

An integer converts to a pointer with its value: a narrower signed operand is
sign-extended first, so `(void *)-1` has every bit set.

Integral constants use two's complement: `1 << 31`, `~0`, `-8 >> 1` and
`(int)4294967295u` have the values that every supported target gives them.

`<atomic>` provides `std::atomic<T>` for integers, `bool` and pointers of at most
eight bytes, enumerations, `float` and `double`, with `load`, `store`, `exchange`, the compare-exchange and `fetch_`
functions, and the fences. They become atomic instructions on macOS arm64 and
Linux x86-64. A member function is always sequentially consistent, which is at
least as strong as the order the caller names. The conversion, assignment and arithmetic
operators work, for pointers too. `T` can also be a trivially copyable class or union of at most eight bytes, and
`atomic_flag` is there ([tests](../tests/cpp/test_cpp_atomic_header.py)). Volatile atomics and larger types are diagnosed.

`<array>` has the members of C++17, the comparisons, `get`, `swap`, the tuple interface and
`std::to_array` of C++20 ([tests](../tests/cpp/test_cpp_array_and_swap_traits.py)).
`<bitset>` is complete, with its hash and stream operators ([tests](../tests/cpp/test_cpp_bitset_header.py)).
A class template can take a function or a null pointer as an argument, as in `Pool<int, make>`
([tests](../tests/cpp/test_cpp_function_class_arguments.py)).

`<functional>` has `std::function` (`__pcc_function.h`), `std::invoke`, `reference_wrapper`,
`not_fn`, the function objects with their transparent forms, the searchers of `std::search`, and `std::hash`
for the arithmetic types, enumerations and pointers ([tests](../tests/cpp/test_cpp_functional_header.py)).
`std::function` keeps its target on the heap and takes any copyable object that it can call.
`std::invoke`, `std::function` and `std::call_once` also call a pointer to a member function with an
object, a pointer to one or a `reference_wrapper` as the first argument, and `std::invoke` reads a data member through
its pointer ([tests](../tests/cpp/test_cpp_data_member_pointers.py)). `bind`, `mem_fn` and `target_type` are not provided.

`<cstdlib>` declares the C library's `qsort`, `bsearch`, `atexit` and
`at_quick_exit`, which take callbacks of C or C++ linkage, and each overload of
`std::abs` and `std::div`
([tests](../tests/cpp/test_cpp_cstdlib_callbacks.py)).

### `<map>` and `<set>`

`map`, `multimap`, `set` and `multiset` use one red-black tree
(`__pcc_tree.h`). Each element has its own node, so iterators and references
stay valid until it is erased. The containers have the constructors, the
assignments, `insert`, `emplace` and `erase` with and without a hint, the
lookup functions, also for a comparison with `is_transparent`, `swap`, the
comparisons, and `contains` and `erase_if` of C++20. The maps with unique keys
also have `operator[]`, `at`, `try_emplace` and `insert_or_assign`. Allocators
other than `std::allocator`, node handles and `merge` are not provided, and a
new mapped value is moved into its element, not constructed there
([tests](../tests/cpp/test_cpp_ordered_containers.py)).

### `<unordered_map>` and `<unordered_set>`

Both containers use one table (`__pcc_hash_table.h`). Each element has its own
node, so references stay valid until it is erased, and iteration follows the
order of insertion. The hash and the comparison can be closures. The containers
have the default, size, list, range, copy and move constructors, assignment,
`insert`, `erase`, `find`, `count`, `equal_range`, `clear`, `swap`, `rehash`, `reserve` and
comparisons, and the map also `operator[]` and `at`. In C++20 they have `contains`, and the lookup
functions take a key of another type if the hash and the comparison have `is_transparent`. `emplace`
constructs the element in its node, as do `try_emplace` and `insert_or_assign` of the map. The multi-containers
keep equal elements next to each other. Allocators
other than `std::allocator`, node handles and the bucket interface are not provided
([tests](../tests/cpp/test_cpp_unordered_containers.py)).

The layouts of these containers and of `std::function` differ from those of
other standard libraries, so they live in an inline namespace, as
`std::shared_ptr` does.

### `<list>`, `<deque>`, `<queue>` and `<stack>`

`std::list` has its operations of C++17, and `erase`, `erase_if` and the counts that the removals
return in C++20. Its iterators stay valid until their element is erased, also when `splice` moves the
element to another list ([tests](../tests/cpp/test_cpp_list_header.py)).
`std::deque` keeps its elements in blocks, so a reference stays valid while elements
are added at the ends. `queue`, `stack` and `priority_queue` adapt it or another container
([tests](../tests/cpp/test_cpp_deque_and_adapters.py)). Allocators other than `std::allocator` are
not provided.

### Class results in the caller's storage

A class with a destructor or a copy constructor of its own is returned through
storage that the caller provides (`class_result_abi.py`). On Linux x86-64 the C
function takes the address of that object as its first parameter and returns it.
AArch64 passes the address in `x8`. Objects of pcc and of another compiler with
the Itanium convention can call each other. Windows is diagnosed.

A local object that every `return` of the function names is built in the
caller's storage (`class_result_objects.py`), so a class like `std::vector` can be
returned without a copy. Any other object is copied or moved before the local
objects are destroyed. A function whose end can be reached without a `return` compiles, as the
standard asks. Reaching that end is undefined, and the program stops there
([tests](../tests/cpp/test_cpp_result_paths.py)).

`using Base::Base;` makes the constructors of the direct base candidates for the derived
class. The base gets the caller's arguments without another copy, and the other bases and the members
are initialized by default ([tests](../tests/cpp/test_cpp_inherited_constructors.py)). A constructor
template is inherited too: the call deduces its arguments, and each specialization forwards to
that of the base ([tests](../tests/cpp/test_cpp_inherited_constructor_templates.py)).

`delete` through a base with a virtual destructor calls the deleting destructor of the
object, which frees the storage with its real size. A destructor can be pure. A program
with such a class needs the global deallocation function
([tests](../tests/cpp/test_cpp_deleting_destructors.py)).

A member of a derived class can start in the tail padding of its base, as the
Itanium C++ ABI and its arm64 variant for macOS lay it out. An assignment to a base
copies its data alone ([tests](../tests/cpp/test_cpp_base_tail_padding.py)).

The left operand of an assignment can be a class prvalue or xvalue, as in `f() = x`, and a
member function template can take classes by value
([tests](../tests/cpp/test_cpp_class_rvalue_receivers.py)).

### `<mutex>`, `<shared_mutex>`, `<vector>`, `<memory>` and `<complex>`

`std::mutex`, `std::recursive_mutex` and `std::shared_mutex` use the POSIX locks of
the system's C library, with its layouts on macOS arm64, Linux x86-64 and Linux
arm64. Other targets are an `#error`. `lock_guard`, `unique_lock`, `shared_lock`,
`scoped_lock`, `std::lock`, `std::try_lock` and `call_once` are provided, the timed
mutexes and functions are not. A lock that fails ends the program; it
does not throw `std::system_error`. A mutex and a `std::atomic` at namespace scope have their
value before any code runs. Smart pointers there are diagnosed, because that needs constant
evaluation of their constructors. pcc's own Linux C library has no reader-writer locks, so a
program that uses `std::shared_mutex` must link with the system's.

`std::thread`, `std::this_thread` and `std::condition_variable` use the POSIX threads of the same
targets ([tests](../tests/cpp/test_cpp_thread_and_system_headers.py)). `std::system_error` reports a thread
that cannot start. `condition_variable_any`, `jthread` and `<future>` are not provided. In C++20,
`<semaphore>` has both semaphores. `<csignal>`, `<signal.h>`, `<dirent.h>`, `<dlfcn.h>` and `<sys/time.h>` declare functions of
the C library on macOS arm64 and 64-bit Linux, and so do `<fcntl.h>`, `<unistd.h>`, `<pthread.h>`, `<sched.h>`,
`<sys/mman.h>`, `<sys/stat.h>`, `<sys/wait.h>`, `<sys/syscall.h>` and `<execinfo.h>`
([tests](../tests/cpp/test_cpp_posix_headers.py)). For sockets there are `<sys/socket.h>`, `<sys/un.h>`, `<sys/uio.h>`,
`<netinet/in.h>`, `<netinet/tcp.h>`, `<arpa/inet.h>`, `<netdb.h>`, `<net/if.h>`, `<ifaddrs.h>` and `<poll.h>`, and
for the system `<sys/ioctl.h>`, `<sys/resource.h>`, `<sys/random.h>`, `<sys/utsname.h>`, `<semaphore.h>` and, on macOS,
`<sys/sysctl.h>` and `<Availability.h>` ([tests](../tests/cpp/test_cpp_network_headers.py)). pcc's own Linux C library
does not have `getaddrinfo` or `getifaddrs` yet. Each has a selection: there is
no `struct flock` or attribute of a thread. `<cxxabi.h>` has `abi::__cxa_demangle` alone, which it defines
itself ([tests](../tests/cpp/test_cpp_demangled_names.py)). A name with a floating literal or with a closure that
has its own template parameters gets the status -2.

`<random>` has `random_device`, `seed_seq`, the linear congruential and Mersenne twister engines and the
uniform, Bernoulli, normal and exponential distributions ([tests](../tests/cpp/test_cpp_random_header.py)). The engines
give the numbers of the standard. The standard leaves the algorithms of the distributions open, so their
numbers can differ from those of another library.

`<regex>` has the ECMAScript grammar with the classes and equivalences of POSIX, the flags, `regex_match`,
`regex_search`, `regex_replace`, both iterators and the error codes, for `char` and `wchar_t` in the "C" locale
([tests](../tests/cpp/test_cpp_regex_header.py)). The machine keeps its choices in an allocated stack, so a long
text needs no deep recursion. The other grammars, `imbue`, `getloc` and the stream output of a `sub_match`
are not declared. A loop whose body matches nothing ends as ECMA-262 says, which not every library follows.

`std::vector<T>` and `std::vector<bool>` have the members of C++17, and
`std::erase` and `std::erase_if` of C++20. An iterator of a vector is a pointer,
except for `bool`. Elements move when their move constructor cannot throw, and an
exception from a constructor of an element leaves no object behind. The only allocator
is `std::allocator<T>`; another one is a failed static assertion. Deduction guides and
constant evaluation of a vector are not implemented. On Windows a vector has no reverse
iterators and no `bool` form ([tests](../tests/cpp/test_cpp_vector_header.py)).

`<iterator>` has the tags, `iterator_traits`, `advance`, `distance`, `next`, `prev`,
the reverse, move, insert and stream iterators, and `begin`, `end`, their reverse and
constant forms, `size`, `ssize`, `empty` and `data` for arrays and containers.
`iterator_traits` of a type that is no iterator is empty
([iterator tests](../tests/cpp/test_cpp_iterator_header.py)).

`<memory>` has `std::unique_ptr` for objects and arrays with any deleter, which
takes no space if its class is empty, and `std::shared_ptr`, `std::weak_ptr`,
`std::enable_shared_from_this`, `std::owner_less` and the pointer casts. Owners
convert as the standard says, `make_shared` puts the object into the record that
counts the owners, and the counts are atomic. The layout of `std::shared_ptr` is
not that of another standard library, so it lives in an inline namespace and
cannot be passed to a unit that uses one. An allocator for the record of
`std::shared_ptr` and the atomic access functions are not provided
([smart pointer tests](../tests/cpp/test_cpp_smart_pointers.py)).
`std::pointer_traits` and `std::allocator_traits` take each optional member from
the pointer or allocator class and else use the default
([tests](../tests/cpp/test_cpp_allocator_traits.py)); `rebind_alloc` needs an
allocator template whose first parameter is the element type.

`std::complex` has its three specializations with the operators, the functions of [complex.value.ops]
except `proj`, the transcendental functions and the stream operators. Products, quotients and
functions of infinities, NaNs and signed zeros follow C11 Annex G. Finite results of a function can
differ from another library in the last digit. The class is incomplete on Windows, and
`complex<long double>` on Linux arm64. The [library tests](../tests/cpp/test_cpp_library_values.py) and the
[function tests](../tests/cpp/test_cpp_complex_functions.py) compare these classes with another
standard library.

### Class members and declarations used by C-style headers

For arm64 macOS, the owned C++ preprocessor searches a
[target-specific directory](../pcc/include/darwin/TargetConditionals.h)
for CPU, OS and runtime macros. The [platform tests](../tests/cpp/test_cpp_target_conditionals.py)
compare the supported definitions against the installed SDK and check
that `__has_include` respects the selected target and `-nostdinc`.
`offsetof` has a value from the same layout as `sizeof` (`member_offsets.py`). Its designator can
name a member of a base class that is not virtual and of an anonymous union, and has constant array
indexes ([tests](../tests/cpp/test_cpp_member_offsets.py)).

On this target `<cstddef>` and `<stddef.h>` expose the same `max_align_t`
as `long double`, with size and alignment of eight bytes. The
[alignment tests](../tests/cpp/test_cpp_max_alignment.py) check type
identity and execute the same program with independent platform headers.
The Linux and Windows types remain incomplete.

A class converts to an arithmetic, enumeration, `std::nullptr_t`, object pointer or class type, or
to a reference to one, by its conversion functions, which can be defined in the
class or outside it. An `&` or `&&` qualifier restricts the object that calls
the conversion, including when an implicit conversion selects it. They apply
in initializers, arguments, results,
assignments, conditions, `switch`, casts, subscripts and as operands of built-in
operators. A `constexpr` one also gives array bounds, template arguments,
enumerators and case labels. An `explicit` one takes part in casts, direct
initialization and, for `bool`, in conditions and logical operators. A
conversion function to a class competes with the converting constructors of that
class. A function that gives a reference also binds a non-const reference. A built-in operator whose operand has
several conversion functions with no single choice is diagnosed
([tests](../tests/cpp/test_cpp_conversion_functions.py)). A call can name one, as in `x.operator T()`
([tests](../tests/cpp/test_cpp_constructor_template_definitions.py)).

The type that a conversion needs gives the arguments of a conversion function template
(`conversion_templates.py`, [temp.deduct.conv]). A function that is no template is better if the
conversion is the same. Diagnosed are such a template that is defined outside its class, and a
built-in operator for a class that has one ([tests](../tests/cpp/test_cpp_conversion_templates.py)).

With `-std=c++20`, `<=>` compares arithmetic, enumeration and pointer operands,
and `operator<=>` and `operator==` implement the comparisons that a class does
not declare, also with the operands reversed. The owned `<compare>` provides the
category types, their conversions, `std::is_lt` and the other named functions,
`std::common_comparison_category` and `std::compare_three_way_result`. A
defaulted comparison and the comparison algorithms and concepts are not implemented
([tests](../tests/cpp/test_cpp_three_way_comparison.py)).

`<bit>` has the C++20 counts, powers of two, rotations, `std::endian` and
`std::bit_cast`. A `std::bit_cast` has no value in a constant expression
([tests](../tests/cpp/test_cpp_bit_header.py)).
A `static constexpr` member of scalar type is used by value. The unit defines
the object, as a weak definition, only if something needs its address. On
Windows that use is diagnosed. A class template member
may take its initial value from an integral template parameter or a known
integral constant. The [template tests](../tests/cpp/test_cpp_class_template_static_constants.py)
check that separate specializations own distinct objects on ELF and that
`sizeof` does not instantiate their storage. One declaration may hold
several declarators. Static functions inside `extern "C"`, also when they are declared again without
`static`, `typedef enum`, elaborated types, declarations of class objects
defined elsewhere, and `<sys/types.h>` on macOS arm64 are accepted.

A class in an unnamed namespace can define its member functions, constructors
and destructors in the class. They are internal functions, and so are
specializations of templates for such a class and functions of other classes with
such a class in their signature. Its `static constexpr` members
can also have class type, as in `static constexpr auto op = Or{};`. The
[tests](../tests/cpp/test_cpp_unit_local_classes.py) check two such classes with
one name. Such a class can also have static data members of any type.

A function can define classes and enumerations. The classes can have member functions, constructors,
a destructor, virtual functions, bases and nested classes. The functions are internal, and their names
follow the local entities of the Itanium C++ ABI. They can use the types, the enumerators, the static
objects and the values of the constants around the class. A use of an automatic object is diagnosed.
A class can be named before its definition in the block. An unnamed enumeration, a declaration such as
`enum E {A} e = A;` and `typedef enum {A} T;` are accepted at namespace, class and block scope. Constructors and
destructors can define classes too. Friend
declarations in a local class and an object that a block declares `extern` are diagnosed
([tests](../tests/cpp/test_cpp_block_types.py)).

A default member initializer can be `= value`, `= {}` or `{...}`, also for
arrays and for class members. It is checked when the class is
complete, and evaluated only by a constructor or an aggregate's list that does not
initialize the member. One of class type, or one that makes class temporaries, is
bound for each of them ([tests](../tests/cpp/test_cpp_default_member_initializer_classes.py)).
In a class template it instantiates the member functions that it calls when a constructor uses it.
An object of a class without a user-provided constructor whose members
need it is initialized by its implicit default constructor. A static object with
such an aggregate's list is diagnosed. A `static const` member of integral
or enumeration type can have its constant in the class; it needs a definition only
if its address is used ([tests](../tests/cpp/test_cpp_named_class_specializations.py)).

A class template specialization that is only named, as in `using X = A<int>;`, gets
its definition from the partial or explicit specialization that is known when a complete class
is needed. A specialization that comes after the class was instantiated is an error.

Wide strings and the characters `L'a'`, `u'a'` and `U'a'` are implemented
([tests](../tests/cpp/test_cpp_wide_string_literals.py)), and `u8` before a literal in
C++17. `u""` and `U""` are not. Raw strings and digit separators work in the text, in macros and in
directives ([tests](../tests/cpp/test_cpp_raw_strings.py)). The preprocessor rewrites them before it
splices lines (`cxx_literals.py`), so `#` applied to a raw string gives the spelling of an ordinary
string with the same characters.

User-defined literals call the literal operator that their suffix names, also in
constant expressions (`user_literals.py`,
[tests](../tests/cpp/test_cpp_user_defined_literals.py)). Literal operator
templates are missing.

The result of `a = b` on arithmetic, enumeration and pointer objects is the
lvalue `a`, so `(a = b) += c`, `&(a = b)` and `int &r = (a = b)` work.

Static members of explicit specializations and of class type can be defined at
namespace scope. `float` and `double` constants are folded in their own format
and serve as `constexpr` members and static initializers. An initializer that is
proven not to be constant, such as a call, runs before `main`, in the order of
the definitions; one that pcc only fails to fold stays diagnosed. A member of a class template is
initialized before `main` too, in no order relative to other objects. A constant can hold the address of a function, an
object or a member, and a constexpr function can be declared before its definition
([tests](../tests/cpp/test_cpp_constexpr_objects.py)).

A reference at namespace scope binds to a constant address or runs its initializer before `main`
(`static_references.py`, [tests](../tests/cpp/test_cpp_namespace_references.py)). One that would
extend a temporary object is diagnosed. A `constexpr` reference names its object in constant expressions
([tests](../tests/cpp/test_cpp_constexpr_objects.py)).

A list with one object of the same class, or of a class derived from it, copies that object also into an
aggregate or a member or element of one ([tests](../tests/cpp/test_cpp_same_object_initialization.py)).
The list of an aggregate whose members have constructors constructs them in place, in
order (`aggregate_construction.py`, [tests](../tests/cpp/test_cpp_aggregate_construction.py)).
The value is a class prvalue: it can be returned, passed, or initialize a member without a
copy. A list can name the members, as in `{.first = 1}`, in every language mode
(`designated_initializers.py`). Arrays of such elements, designators of members of an anonymous
union, and reference members that would extend a temporary object are diagnosed.

`__builtin_FILE`, `__builtin_LINE`, `__builtin_COLUMN` and `__builtin_FUNCTION` give the
position of the call, which for a default argument is the call that uses it
(`source_positions.py`, [tests](../tests/cpp/test_cpp_source_positions.py)).

`return {...};` initializes an arithmetic, pointer or aggregate result.
`__func__` is one array per function and per template instance. `__PRETTY_FUNCTION__` is
another one with the declaration of the function and its template arguments, in the
spelling of Clang (`type_spelling.py`, [tests](../tests/cpp/test_cpp_pretty_function.py)).
The types are canonical, and those of a member of a class template are spelled as in the
specialization. Constant expressions can read these arrays. `$` may appear in
identifiers. `NULL` is an integer zero as wide as a pointer.

`T x{}` value-initializes an object whose class has a default constructor, also
an `explicit` one. `reinterpret_cast` converts between pointers of any depth,
pointers and integers, and to a reference, and does not cast away constness at any level.
`(T &)x` uses the same object too, but not where it would make a temporary one
([tests](../tests/cpp/test_cpp_reference_casts.py)).

`<cmath>` and `<math.h>` define `isnan`, `isinf` and `isfinite` for `float` and
`double`, and for `long double` where it has the format of `double`. An overload
such as `std::cos(long double)` calls the C function of its type, here `cosl`.
An integral argument converts to `double`, and so do two arguments of different
types unless one is a `long double`. The targets without coalesced inline
definitions lack these conversions.
They also define `M_PI` and the other constants of the POSIX header, on Windows only after
`_USE_MATH_DEFINES`. `<string.h>` declares the POSIX functions of the C library, such as `strdup` and `strtok_r`
([tests](../tests/cpp/test_cpp_c_library_additions.py)).

`<stdalign.h>`, `<stdbool.h>`, `<wchar.h>` and `<cwchar>` are provided. The first
two define only their feature macros, because `alignas`, `bool`, `true` and
`false` are keywords. `wint_t` and `mbstate_t` follow the target's C library;
`mbstate_t` is incomplete on Windows. The `va_list` functions of `<cwchar>` are
not declared. `<climits>` has `WORD_BIT` and `LONG_BIT` except on Windows.

The tests are `test_cpp_class_values.py`,
`test_cpp_specialization_bound_templates.py`, `test_cpp_declarator_lists.py`,
`test_cpp_class_member_constants_and_conversions.py`,
`test_cpp_c_header_declarations.py`, `test_cpp_function_pointers.py`,
`test_cpp_static_tables_and_instantiations.py`, `test_cpp_goto.py`,
`test_cpp_pointer_templates.py`, `test_cpp_sign_traits.py`,
`test_cpp_parameter_member_types.py`, `test_cpp_template_addresses.py`,
`test_cpp_c_compatibility_headers.py`, `test_cpp_empty_class_values.py`,
`test_cpp_dependent_template_bases.py`, `test_cpp_tag_dispatch_templates.py`,
`test_cpp_retained_class_templates.py`, `test_cpp_aggregate_and_string_arrays.py`,
`test_cpp_atomic_header.py`, `test_cpp_enum_casts_and_inline_functions.py`,
`test_cpp_alias_templates.py`, `test_cpp_member_pointers.py`,
`test_cpp_constant_packs.py`, `test_cpp_function_parameter_packs.py`,
`test_cpp_class_parameter_packs.py`, `test_cpp_tuple_header.py`,
`test_cpp_tuple_language_forms.py`, `test_cpp_inline_variables.py`,
`test_cpp_member_and_explicit_templates.py`,
`test_cpp_class_prvalues.py`, `test_cpp_class_temporaries.py`,
`test_cpp_deleted_functions.py`,
`test_cpp_block_function_declarations.py`,
`test_cpp_call_and_initialization_gaps.py`,
`test_cpp_mutex_and_vector_headers.py`, `test_cpp_static_class_arrays.py`,
`test_cpp_function_template_arguments.py`,
`test_cpp_static_variable_templates.py`,
`test_cpp_nested_casts_and_array_parameters.py`,
`test_cpp_function_template_ordering.py`,
`test_cpp_dependent_alias_templates.py`, `test_cpp_dynamic_initialization.py`,
`test_cpp_constant_static_members.py`,
`test_cpp_returned_lists_and_function_names.py`,
`test_cpp_dollar_identifiers.py`, `test_cpp_inline_functions_across_units.py`
and `test_cpp_null_macro.py`.
They run programs compiled by host pcc on macOS arm64 and require Apple clang's
results. On Linux they check only that compilation is repeatable.

## Remaining language and library requirements

The experimental entry fails explicitly at unimplemented constructs. In
particular, none of these are implemented merely by accepting their syntax:

| Area | Required work before admission |
| --- | --- |
| Types and names | Remaining fundamental types/literals, extended long-double values/call ABI, volatile, multilevel pointers/references/arrays, remaining recursive declarators, namespaces, qualified/dependent lookup, using declarations, ADL and access checks |
| Expressions | Value categories, conversions and sequencing, full Pratt/operator coverage, casts, constant evaluation and constexpr |
| Functions | Remaining overload conversions and tie-breaks, defaults, operators, member pointers, linkage and complete target ABI |
| Templates | Remaining dependent types/lookup, ADL, explicit/default arguments, NTTPs, nested packs of template template parameters, SFINAE, partial ordering, class/variable templates, specialization and complete ODR/COMDAT publication |
| Objects | Extend bounded complete-object construction/normal-exit cleanup to copy/move, temporaries, arrays/subobjects and inline ODR |
| Exceptions | Function-try-blocks of constructors and destructors, `std::uncaught_exceptions`, Windows. Keep handlers and destructors. |
| Statements | Remaining control flow and statement attributes |
| Input | C++ preprocessing modes, all literal/token forms, headers, diagnostics and language/extension CLI routing |
| Standard library | Owned C++17 headers and runtime semantics, including containers, algorithms, type traits, allocation, strings, threading and exceptions; a NumPy-sized header slice is not the complete library |

Rich C++ nodes must retain semantic identity until these decisions are resolved.
References, `this`, template instances, virtual dispatch and cleanup then lower
to the existing C AST/IR/backend. They must not be implemented by deleting
tokens or borrowing Python garbage collection semantics.

### NumPy scalar compilation

On macOS arm64 at `3ffebf30f`, pcc0 and native pcc1 each compiled
all 27 C++ steps of NumPy 2.4.4 in the [scalar census](../scripts/numpy_compile_census.py).
All 27 pairs of object files matched byte for byte.
The five Highway dispatch units and `abort.cc` pass the original compiler
check without user definitions. The C++ frontend identifies itself with
`__PCC_CXX__`. On Darwin arm64 and Linux x86-64 and arm64 it advertises GNU
extension level 4.2.0. [Builtin queries](../tests/cpp/test_cpp_extension_queries.py)
use the parser's operation names and target ABI. The C language mode does
not acquire the C++ compatibility definitions.

Highway's function objects call dependent functions such as `Add(a, b)`.
Their [member templates](../tests/cpp/test_cpp_member_function_template_instances.py)
now retain an empty definition-time overload set and perform argument-dependent
lookup at instantiation. This covers the scalar build. SIMD targets and the
execution of these algorithms require independent checks.

`_pocketfft_umath.cpp` compiles. A program that runs its transforms of 37 lengths
up to 2310 in each floating type returns the same bits as with another compiler
on macOS arm64 and Linux x86-64.

`unique.cpp` compiles. The
[container tests](../tests/cpp/test_cpp_unordered_containers.py) run a program with
its structure: closures in an `unordered_set`, a hash of two floating-point
parts, and a map of `std::function` at namespace scope.

[GNU attributes](../tests/cpp/test_cpp_gnu_attributes.py) without a C++ meaning,
such as `unused`, `noinline`, `format` and `fallthrough`, can stand before and
after declarators, and those such as `visibility` also after a class-key and the name of a namespace. They can also stand
between the parts of a declaration and before the body of a lambda-expression. `aligned` works for
objects, members and classes (`gnu_alignment.py`, [tests](../tests/cpp/test_cpp_gnu_aligned_classes.py)) and
`weak` for functions of a namespace ([tests](../tests/cpp/test_cpp_gnu_weak_functions.py)). `aligned` in a typedef or for one of several declarators, `packed`
and other attributes that change alignment, layout or linkage are rejected. `__extension__` has no effect
([tests](../tests/cpp/test_cpp_array_types_in_template_headers.py)).
`__builtin_constant_p` answers as in C ([tests](../tests/cpp/test_cpp_gnu_constant_p.py)), and the `__sync_` functions work on
integers and pointers ([tests](../tests/cpp/test_cpp_gnu_sync_builtins.py)). The [standard attributes that only advise](../tests/cpp/test_cpp_hint_attributes.py),
such as `[[nodiscard]]`, `[[maybe_unused]]` and C++20's `[[likely]]`, are accepted
wherever they can stand, without the warnings that they recommend. `__fp16` is the [binary16 storage type](../tests/cpp/test_cpp_half_storage.py)
of AArch64 targets: a distinct type that each operation promotes to `float`. pcc
rejects two calling forms that can leave the object: a class of one to four such
members by value, and such an argument on the macOS stack. `<arm_neon.h>` has
the vector types and the functions that load, store, combine and compare vectors, or do lane-wise arithmetic
([tests](../tests/cpp/test_cpp_arm_neon_header.py)).

The owned `<limits>`, `<cfloat>` and `<float.h>` take every value from the
target ([tests](../tests/cpp/test_cpp_limits_headers.py)). `__builtin_huge_val`,
`__builtin_inf` and `__builtin_nan("")` are constants of each floating type. The text of `__builtin_nan` can give the
payload, except for `long double`.
`signaling_NaN()`, the functions of `numeric_limits` for a binary128
`long double`, and `<limits>` on Windows, whose object format has no weak
definitions yet, are diagnosed.

The owned `<inttypes.h>` and `<cinttypes>` supply the C++17 integer format
macros and C declarations. The [format tests](../tests/cpp/test_cpp_integer_formats.py)
check all 154 macros against the target integer types, including Darwin's
different `int64_t` and `intmax_t` spellings. A Darwin program formats and
scans 64-bit values with libSystem. The declarations alone do not supply
freestanding implementations. The C spelling `<time.h>` now shares the
Darwin and Linux declarations of `<ctime>`.

The [GNU memory builtin tests](../tests/cpp/test_cpp_memory_builtins.py)
cover `__builtin_memcpy`, `__builtin_memmove`, `__builtin_memset` and
`__builtin_memcmp`. `__builtin_bswap16/32/64`, `__builtin_clz`, `__builtin_ctz`,
`__builtin_popcount` and their `l` and `ll` forms work in constant expressions
and in code, and `__builtin_prefetch` evaluates its address. `__builtin_trap`
and `__builtin_unreachable` are never constant. Memory calls use the target's
`size_t` and the C library signatures even without a header. The Darwin run checks overlapping
`memmove`, once-only argument evaluation and the returned destination
addresses against an independent C++17 build.

Both files now preprocess `<stdexcept>`. The [error message tests](../tests/cpp/test_cpp_stdexcept.py)
exercise construction from a C string, copy construction, reference assignment,
virtual `what()` and normal cleanup. The message stays alive after the original
buffer and exception go out of scope. The classes can also be constructed from a
`std::string`.

The AArch64 Linux ELF writer preserves weak definitions for functions and
objects. The [linkage tests](../tests/python/test_aarch64_elf_odr.py)
check calls, stored addresses and strong overrides in both link orders,
with and without an intermediate relocatable link.

The owned [typeinfo header](../pcc/include/cpp/typeinfo) provides
ordinary construction, copying, assignment and virtual messages for
`bad_cast` and `bad_typeid`, and `type_info`, which refers to the record of a type.
The [typeindex header](../pcc/include/cpp/typeindex) lets an associative container
use the dynamic type as a key. Its equality, ordering and hash use the same
record. The [execution test](../tests/cpp/test_cpp_dynamic_types.py) looks up a
derived instance through a base reference and through its static type.

The [allocation exception tests](../tests/cpp/test_cpp_stdexcept.py) exercise
`std::bad_alloc` and its derived class `std::bad_array_new_length` from
`<new>`. Their messages have static storage. Neither constructing nor
copying these objects needs an allocator. Binding the argument of a copy
assignment to a base subobject checks access and constness. The
`<stdexcept>` classes that accept a caller's message retain their own
reference-counted storage.

The stream headers `<ios>`, `<streambuf>`, `<ostream>`, `<istream>`, `<iostream>`, `<sstream>`,
`<fstream>` and `<iomanip>` have the classes, functions and manipulators of C++17 for `char` and
`wchar_t`, except those that need a locale (`imbue`, `getloc`, `put_time`, `get_money` and
the like), `iword`, `pword` and callbacks. Streams use the characters of the "C"
locale. The C library formats and reads floating-point numbers. The standard streams write through
those of `<stdio.h>` and have no buffer of their own, so both can be mixed. A wide character of a file or of
`std::wcout` is one byte. There is no `long double` input or output on Linux arm64. On Windows the
headers are not implemented, except `<iosfwd>`
([tests](../tests/cpp/test_cpp_stream_headers.py)). Earlier tests cover
[the inserters of Highway](../tests/cpp/test_cpp_ostream.py),
[the calls of virtual buffer functions](../tests/cpp/test_cpp_streambuf_dispatch.py),
[the declarations on four targets](../tests/cpp/test_cpp_iosfwd.py) and
[string streams](../tests/cpp/test_cpp_string_streams.py).

The owned [optional header](../pcc/include/cpp/optional) holds
scalars, aggregates and classes, also move-only and const ones, with `nullopt`,
`std::in_place`, the converting constructors and assignments, `emplace`,
`value`, `value_or`, swap and the comparisons. The
[variant header](../pcc/include/cpp/variant) has the constructors and
assignments of [variant], `emplace`, `get`, `get_if`, `holds_alternative`,
swap, the comparisons, `monostate` and `visit` with one variant. A type that
cannot be copied, moved or assigned takes that function from both classes. The
tests of [optional](../tests/cpp/test_cpp_optional.py), its
[class values](../tests/cpp/test_cpp_optional_values.py) and
[variant](../tests/cpp/test_cpp_variant_header.py) count constructions and
destructions and compare the results with a C++17 reference. Objects of both
classes in constant expressions, `visit` with several variants and `std::hash` are not implemented.

`std::basic_string` (`__pcc_string.h`,
[tests](../tests/cpp/test_cpp_string_class.py)) has the C++17 members, the
operators, `std::erase` and `std::hash`, and keeps up to 15 `char`s without an
allocation. An argument can be a part of the string that a call changes.
`std::basic_string_view` (`__pcc_string_view.h`) is complete apart from its
stream operator. `<string>` also has `std::stoi` to `std::stold`, for wide strings too,
`std::to_string` and `std::to_wstring`
([tests](../tests/cpp/test_cpp_string_conversions.py)), and the literals `""s`
and `""sv` exist ([tests](../tests/cpp/test_cpp_string_literal_operators.py)). Missing
are `u8string`, custom allocators, and all of it for
Windows, where class results are not implemented.

`<system_error>` has the categories, codes, conditions and `system_error`. The constructor of
`error_category` is not `constexpr`, since the class has virtual functions
([tests](../tests/cpp/test_cpp_system_error_header.py)).

`<ratio>` has the whole of [ratio]
([tests](../tests/cpp/test_cpp_ratio_header.py)). `<chrono>` has the durations,
`time_point`, the conversions with `floor`, `ceil`, `round` and `abs`, the literals and the
three clocks of C++17, and the coarse durations and `sys_time` of C++20
([tests](../tests/cpp/test_cpp_chrono_header.py)). `steady_clock` does not count
the time that a Mac sleeps. Calendars, time zones, formatting, stream output and the other clocks of C++20 are
missing. `<ctime>` also declares the POSIX functions of its C library.

Earlier EMU128 measurements used Highway overrides
`-DHWY_COMPILER_CLANG=1600 -DHWY_NEON_HAVE_F16C=0` to probe beyond the
[compiler check](../projects/numpy-2.4.4/numpy/_core/src/highway/hwy/detect_compiler_arch.h#L147-L151). On
macOS arm64 host pcc0 then compiles the unmodified sources of the three
mathematical units (`loops_trigonometric`, `loops_hyperbolic` and `loops_logical`)
for Highway's EMU128 target. Their loops gave the results of the reference
compiler's EMU128 build for 1308 combinations of length, stride and values.
The unmodified `abort.cc` compiles as well. Its warnings, callbacks and abort
status match those of the reference build.

With the same overrides the two `highway_qsort` units compile. A driver sorted
245 inputs for each of the nine element types, with NaNs and infinities, and
the results are those of the reference compiler's EMU128 build. One change was
needed for `half`: `npysort/quicksort.hpp` uses `np::BitScanReverse`, whose
32-bit overload in `common/utils.hpp` has a template parameter that no call can
deduce. The generic 64-bit version then calls itself without end. Compilers
that define `__GNUC__`, `__clang__` or `_MSC_VER` never reach that version. That
probe predated the GNU compatibility definitions. The driver used a copy
that calls `BitScanReverse<int>`. The current scalar build uses the original file.

## Evidence and reference discipline

`test_cpp_pointers.py` checks pointer identity, diagnostics and C AST lowering;
`test_cpp_pointer_execution.py` executes 25 pointer/const/sequencing programs
and one separate-translation-unit program twice through the host-owned
C++ frontend, C generator, self object emitter and ELF linker, comparing exact
stdout bytes, status and stderr against an explicit G++17 oracle. Ordinary
checks compare repeated IR/object/executable bytes and prevent unsupported
semantics from reaching object emission. A separate ABI test compares owned
object exports with G++17 assembly exports, and two public-driver cases execute
the actual `--emit-obj` artifacts. This is not native pcc1, bootstrap fixed-point,
standard-library or NumPy build qualification.

One deliberately separate owned execution test covers `!nullptr`. N4659
[`[expr.unary.op]/9`](https://timsong-cpp.github.io/cppwp/n4659/expr.unary.op),
[`[conv]/4`](https://timsong-cpp.github.io/cppwp/n4659/conv) and
[`[conv.bool]/1`](https://timsong-cpp.github.io/cppwp/n4659/conv.bool) require
contextual bool conversion, tested as direct-initialization. G++14.2 with
`-std=c++17 -pedantic-errors -O0` instead rejects unary `!nullptr` while accepting
`if(nullptr)`, `bool(nullptr)` and `nullptr || false`; GCC's
[PR c++/123087 fix](https://gcc.gnu.org/pipermail/gcc-patches/2026-March/711221.html)
documents that discrepancy. This owned-only case is not counted as G++ agreement
and the target semantics are not weakened to copy that diagnostic.

`tests/cpp/test_cpp_frontend.py`, `test_cpp_overload.py` and
`test_cpp_templates.py` are host-development parser/Sema/C-lowering tests.
They exercise actual selected calls, instantiated bodies and conversion
instructions in the existing C generator, not only declarations. Six template
programs separately passed host-owned ELF execution (twice each) and an explicit
G++17 byte/status/stderr oracle, including definition-point overload lookup and
post-instantiation arithmetic promotion. These do not prove the public pcc1 C++
driver or complete template semantics.

`test_cpp_void.py` adds 20 host-development checks for void signatures,
parameter-list normalization, return diagnostics, dependent instantiation and
actual C IR containing the retained call followed by `ret void`. Eight new
void programs also passed actual host-owned ELF execution and separate G++17
byte/status/stderr comparison. A generic test-only ABI observer records call
count and value, proving returned void calls execute exactly once and early
`return;` does not execute subsequent calls. The helper implements only the
external observation API, not C++ return semantics; the source body still goes
through PCC's parser/Sema/C generator and owned object/link path.
`native_void_probe.py` is a changed-shape native parser gate, but has not yet
been run with pcc1. The earlier successful native probes do not qualify this
newer closure.

`test_cpp_control_flow.py` adds 19 host parser/Sema/C-IR checks for C++ bool
overload selection, operator precedence, short-circuit C nodes, lexical scopes,
loop exits and instantiated control flow. `native_control_probe.py` covers the
changed parser/model shape, but has not yet been run with pcc1; host test results
must not be relabeled as native parser or C++ execution qualification.

The first parser at `287bc4a` was also compiled and executed with the restored
Linux x86-64 Stage1 `pcc1` from `bf8c03e`. The bounded run used that compiler's
real matching runtime archive/source provenance, an empty target `PATH`, no
libpython, and owned object/link settings. Compilation took 208.9 seconds with
925 MB peak tree RSS; the emitted static ELF printed exactly
`cpp-scope-ok\n_Z3addii\n`. The essential commands, with `PCC1` and `OUT` pointing
to that compiler and an isolated output directory, are:

```sh
"$PCC1" tests/cpp/native_parser_probe.py -o "$OUT/parser-probe" \
  --backend self --python-libpython off
"$OUT/parser-probe"
```

Set `PCC_RUNTIME_ARCHIVE`, `PCC_RUNTIME_DIR`, `PCC_SOURCE_ROOT` and `PCC_REPO_ROOT`
to the matching **compiler** artifacts/source, not a fabricated runtime stamp or
the changed program's source identity. Keep the original compile/run/tree-RSS
bounds (300 seconds / 30 seconds / 4 GiB). This proves native execution of that
new parser closure, not that the old compiler contains the new C++ frontend.

`tests/cpp/native_overload_probe.py` is a separate changed-shape gate for the new
overload selection, conversion ASTs and ambiguity diagnostic. This increment's
probe also passed with that bf8 Stage1/compiler-runtime pair and the same owned
settings/bounds: 259.9 seconds compilation, 929 MB peak tree RSS, then an executed
ELF producing exactly `cpp-overload-ok\n_Z1fi\n_Z1fd\n_Z1fx\nambiguous-rejected\n`.
It checks integral and floating promotions, distinct long-long identity,
target-aware arithmetic types, and rejection of incomparable overloads. Use the
same commands above with `native_overload_probe.py` for this changed-shape gate.

Running either probe under CPython does not qualify a native path. Neither probe
compiles the parsed C++ program, and neither is a pcc1→pcc2→pcc3 fixed point.
Separately, five arithmetic-overload programs were compiled by the host frontend
through the owned C generator/object emitter/ELF linker, executed twice each,
and matched a separately invoked G++17 oracle in output bytes, status and stderr.
That is host-compiler/owned-target execution, not a pcc1 C++ compilation claim.
Complete C++17, the standard library and the owned NumPy build remain unqualified.

The first combined `native_template_probe.py` attempt, with one frontend
worker, reached its 300-second compile deadline before producing an ELF.
That failed attempt remains distinct: no template native execution occurred in
it, and generated object files do not change the result.

A separately authorized **two-frontend-worker** configuration then compiled the
reviewed template/declarator closure in 255.2 seconds with 1.60 GB peak tree RSS.
Its static ELF ran in 0.204 seconds and produced the exact expected selected
`tag(long)`, distinct `twice<int>`/`twice<double>`, selected-body-error and
declarator-shape observations. The same bf8 Stage1 compiler/runtime, original
300-second compile / 30-second run / 4-GiB bounds, no-cache settings and owned
chain were retained; only `PCC_PY_FRONTEND_JOBS=2` was selected, while
`PCC_SELF_BACKEND_JOBS=1` prevented nested parallelism. Source identities were
stable during this run. The reviewed source differs from the failed attempt
only in a parser docstring and import wrapping, so this is a scheduling
configuration validation, not an algorithm improvement or strict same-source
speed comparison. It qualifies native execution of this parser/model closure,
not native compilation of the parsed C++ TU, the public CLI or a fixed point.

Both attempts used the strengthened process-name watchdog from `c62f3f36`.
Its sampling checks are an ownership guard, not an exhaustive audit of every
possible exec event. No wall-clock/RSS bound was widened. Later void/control-flow
increments require their own changed-shape native validation.

External C++ compilers may be explicit, separate reference oracles. Acceptance
compares outputs as bytes, exit status and diagnostics, then grows through real
translation units. Successful parsing, emitted Python passing `compile()`, or
declaring a template without executing overload/instantiation semantics does
not establish C++17 conformance or NumPy support.

For development-only corpus reconnaissance, the optional external LibClang
inventory is separate from the owned chain:

```sh
uv run python scripts/cpp_feature_inventory.py --libclang /path/to/libclang.so \
  --source /path/to/unit.cpp --output /tmp/features.json -- -x c++ -std=c++17
```

Pass the real include/generated-header options after `--`. The first NumPy 2.4.4
source-level superset inventory yielded 25 partial units because generated
headers were unavailable. A later explicitly external Linux development
configuration generated the real headers and selected 131 objects for
`_multiarray_umath` (110 C and 21 C++). Adding the production FFT/linalg inputs
gave 23 C++ units; all 23 then parsed with LibClang19. This configuration-specific
observation is not the entire NumPy build or evidence of PCC semantic support.
AST feature counts remain observations, not instantiated-template counts or a
complete requirement list. `parsed`, `partial` and `unavailable` stay distinct;
the inventory/oracle dependencies do not enter the owned target chain.

Reference designs consulted (no third-party source copied in this increment):

- [Clang internals](https://clang.llvm.org/docs/InternalsManual.html),
  [tentative parsing](https://github.com/llvm/llvm-project/blob/main/clang/lib/Parse/ParseTentative.cpp)
  and [Sema lookup](https://github.com/llvm/llvm-project/blob/main/clang/lib/Sema/SemaLookup.cpp):
  keep parsing/name lookup coordinated and semantic lowering separate. Any
  later source port needs pinned provenance, notices and Apache-2.0 WITH
  LLVM-exception license compliance, not a runtime dependency on Clang.
- [Clang 20.1.3 overload comparison](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaOverload.cpp#L10532-L10578)
  and [best viable function validation](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaOverload.cpp#L10898-L10947),
  alongside its [overload-call regressions](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/test/SemaCXX/overload-call.cpp),
  are references for candidate viability, per-argument ordering and ambiguity.
  This implementation and its regressions are independently authored; it does
  not port the remainder of Clang's conversion/template machinery by implication.
- [Clang type-parameter deduction](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaTemplateDeduction.cpp#L1639-L1744)
  and [function-body instantiation](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaTemplateInstantiateDecl.cpp#L5279-L5336)
  distinguish consistent type substitution from body checking. The present
  by-value scalar pattern/instance implementation is not a port of their full
  dependent-language machinery. [Itanium template parameter mangling](https://itanium-cxx-abi.github.io/cxx-abi/abi.html#mangle.template-param)
  is a separate ABI requirement; scalar storage equality does not erase template
  parameter identity in a specialization's name.
- TagStack's TAG grammar is a syntax checklist; its expression traversal,
  cleanup model and native differential-test structure are design references.
  Its permissive legacy Python text transformations are not C++ semantics.
  PCC already owns target-aware scalar layout/conversion rules; do not copy a
  fixed LP64 type table over them.
- [cxxheaderparser declarators](https://github.com/robotpy/cxxheaderparser/blob/f2759fb6bd8723d70f7fdd99c6d145350f302f45/cxxheaderparser/parser.py#L2763-L2909)
  and bounded streams are useful references, but declaration extraction drops
  function bodies and is not semantic analysis. Source licensing and test
  provenance differ; regressions here are independently authored.

The void return checks were independently implemented after consulting
[Clang's `BuildReturnStmt`](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaStmt.cpp#L3995-L4075).
That reference distinguishes dependent checks, void return expressions and
missing values; no Clang source is copied or called by the owned frontend.

The scalar control-flow slice was also checked against Clang's independently
implemented [shift operand promotions](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaExpr.cpp#L11515-L11575)
and [logical operand checks](https://github.com/llvm/llvm-project/blob/923a5c4f83d2b3675bb88e9fe441daeaa4d69488/clang/lib/Sema/SemaExpr.cpp#L13169-L13298).
The C++ bool projection and lazy evaluation are implemented in PCC's existing
C AST/IR path; no Clang runtime dependency or copied implementation is added.

### Non-inline static member function boundary

Static member declarations and out-of-class bodies use the same nominal class
scope, access checks, explicit-parameter overload resolution and Itanium name
encoding as ordinary members. They have no implicit object ABI parameter and
cannot use `this` or unqualified non-static members without an object. Calls
through a class-qualified name need no object; object-qualified calls preserve
the base expression's effects before evaluating arguments without reading the
class value. A dot base whose discarded evaluation has not been modeled remains
an explicit capability error.

The first static-function slice admits homogeneous static overload sets.
Same-signature static/non-static declarations are invalid; distinct-signature
mixed overload sets remain explicitly unsupported pending implicit-object
ranking. In-class inline bodies, member templates, static data, function
pointers and their ODR/lifetime requirements are not implied by this slice.
The original TinyXML2 `XMLUtil` static declaration shapes are useful focused
inputs, but their admission is not compilation of TinyXML2's original header,
translation unit, inline definitions or project.

The authored ordinary and execution/reference cases are in
`test_cpp_static_members.py` and `test_cpp_static_member_execution.py`.
They distinguish no-object ABI, class access/lookup, effects ordering and
cross-translation-unit calls. The rules follow C++17 N4659
[class.static](https://timsong-cpp.github.io/cppwp/n4659/class.static),
[class.static.mfct](https://timsong-cpp.github.io/cppwp/n4659/class.static.mfct)
and [over.load](https://timsong-cpp.github.io/cppwp/n4659/over.load).


### Complete-object construction and normal-exit destruction

Non-inline constructor declarations and out-of-class definitions now lower to
complete-object C1 entry points using the existing class layout and explicit
`this` ABI. Automatic direct/default construction initializes scalar/pointer
fields in declaration order, irrespective of mem-initializer spelling order.
Explicit empty member initializers value-initialize; omitted scalar members
remain indeterminate, never receive invented zero stores. Const member
initialization is distinct from a later assignment. Default member initializers,
copy/list construction, arrays, bases, delegation and nontrivial subobjects are
not included in this published boundary.

Non-inline destructor declarations and out-of-class definitions lower to D1.
Completed automatic objects are registered in lexical lifetime scopes, including
implicit single-statement scopes. Fallthrough, return, break and continue clean
up in reverse construction order; return-value conversion and capture happen
before destructor effects. A for-init object survives continue and is destroyed
once on loop exit. Switch entry cannot bypass initialization. Exceptions
follow the same scopes (see above). This does not cover delete/D0, base/D2, virtual dispatch, temporary materialization or inline/COMDAT ownership.
Unsupported lifetime paths fail before emission rather than lose cleanup.

`constructors.py`, `destructors.py` and `lifetimes.py` own these rules and reuse
the C AST/control backend. Ordinary and same-original G++17 execution pairs live
in `test_cpp_constructors.py`, `test_cpp_constructor_execution.py`,
`test_cpp_destructors.py` and `test_cpp_destructor_execution.py`; two-TU tests
exercise actual C1/D1 linkage. These host-pcc0 results do not qualify native
pcc1, full bootstrap, NumPy or unmodified TinyXML2. Its
in-class constructor/method bodies still require genuine inline/ODR support.
Rules follow N4659 [class.base.init], [class.dtor], [stmt.jump] and [stmt.return].

### Qualified namespace function declarations

An already-declared non-template namespace function can be defined or
redeclared through an explicit namespace qualifier, including namespace aliases
and a unique inline-namespace owner. The return type is looked up before the
qualified name in the lexical declaration context; parameters, defaults and the
body use the function's namespace. Definitions preserve the existing canonical
overload, C/C++ language linkage, default-argument union and mangled name.
Using-directives may locate a namespace qualifier but do not authorize defining
an imported function as a member of another namespace. A new overload cannot be
introduced by a qualified definition.

The CI obligations in `test_cpp_qualified_namespace_functions.py` include the
unchanged former unsupported original, two translation units, independent
argument-slot checks and same-original G++17 comparisons. Namespace-object
definitions, grouped qualified declarators and overload sets spread across
multiple inline namespace owners remain explicit boundaries. No local test
execution or whole-project acceptance is claimed by these source additions.
Rules: N4659 [namespace.memdef]/2, [namespace.qual]/7 and [basic.lookup.qual]/3.


### `std::launder` and aligned allocation in the owned `<new>`

`std::launder` returns its argument, also in a constant expression, and refuses functions and
`void`. `new` and `delete` of a class or type that needs more than 16 bytes of alignment call the allocation
functions with `std::align_val_t`. A class can have its own allocation functions, and `new` passes them its placement
arguments (`class_allocation.py`, [tests](../tests/cpp/test_cpp_allocation_functions.py)). Allocation function templates
at global scope are diagnosed.


### Namespace-scope static functions

N4659 [basic.link]/3-4 and [dcl.stc]: an ordinary namespace-scope static
function has internal linkage. Its declaration and later definition share
one canonical overload even if later declared without static or with
extern; a static declaration cannot replace prior external linkage.
Storage and inline specifiers are collected independently of their order.
The Itanium local-source-name marker belongs to the function name inside
a namespace as well as in the global namespace. The shared C projection
emits TU-local symbols and does not introduce external or weak ODR
linkage for internal inline functions. This supports forward prototypes,
qualified definitions of a declared namespace function, independent
overloads, and internal inline in an unnamed namespace. A referenced
missing local definition cannot bind to another TU's same-name function.

Eleven original programs match Linux g++ with exact execution streams.
Cross-TU tests also inspect independent local ELF bindings. Unimplemented
static function-template instantiation linkage, internal names with C
function language linkage, inline objects, and unadmitted external-inline
ODR shapes remain explicit boundaries. This is host pcc0 execution, not
native pcc1 or full-project qualification.


### Namespace arrays of trivial aggregates

An array at namespace scope can initialize complete, trivial aggregate records
with explicit braces. N4659 [basic.start.static], [dcl.array] and
[dcl.init.aggr] govern storage, bound and element initializers. Existing scalar
conversion and constant proofs cover integral/enum fields and static pointers;
the C aggregate emitter zero-fills omitted records without runtime
initialization or destruction. Nontrivial special members and dynamic
initialization retain their separate boundaries.


### Local static const-char pointers

A block-scope static const-char pointer can take an ordinary string
literal via an equals expression or a single-element copy-list. N4659
[stmt.dcl], [basic.start.static]
and [conv.array] govern persistent storage and the address initializer.
The existing scalar pointer constant owner and the C static-storage
projection are used without a dynamic initialization guard. A reassigned
pointer persists between calls without changing a separately declared
pointer. Array, direct-list and nonliteral pointer cases remain separate.


### Local static arrays of const-char pointers

One-dimensional block-static const-char pointer arrays use the existing
explicit-brace initializer and normal bound deduction. String addresses
and null pointer constants are checked before emitting the static
aggregate. The Linux pcc0 execution matches g++ across two calls after
reassigning an element. General pointer expressions, multidimensional
pointer arrays, dynamic initialization and external-inline sharing remain
outside this slice.


### Destructor exception specifications

N4659 [except.spec]/1,2,5,8: a destructor without an explicit exception
specifier takes the implicit exception specification of its potentially
constructed member and direct base subobjects. This is decided at class
completion, not the destructor's declaration position or its body.
The existing integral constant-expression evaluator binds `noexcept(expr)`;
`noexcept` and `throw()` are non-throwing. Out-of-class declarations must
agree on their effective specification. Concrete class-template
specializations bind the same rule. A virtual overrider cannot loosen
a non-throwing base destructor's specification.

Unqualified virtual destruction selects the actual D1 vtable slot. An
explicit call, an automatic object, a member and `delete` accept a
potentially-throwing destructor. `delete` frees the storage also when the
destructor throws ([expr.delete]/7).

### Destruction in a derived class

The [single-inheritance checks](../tests/cpp/test_cpp_single_inheritance.py)
exercise [class.dtor] and [except.ctor]. A derived class with external
linkage and one nontrivial base destructor supports an implicit public
destructor with the same access checks, deletion rules and cleanup order
as a defaulted definition. A nonvirtual destructor needs no vtable slot.
Its body is emitted only on use.

Failure in the first direct base call leaves no constructed predecessor
when it is the entire initialization and has no temporary cleanup.
An exception after successful base construction destroys the base.

### Implicit and defaulted virtual destructors

For a class with a polymorphic base, an inherited virtual
destructor introduces a public implicit final overrider when the class
declares none (N4659 [class.dtor], [class.virtual]). An explicitly defaulted
virtual destructor retains its declared access. Both forms occupy the
complete-object D1 slot. A unit that creates an object emits the table, which
requires a definition even when no direct call appears in the unit. Class completion checks final
overriders, exception specifications and subobject access before requesting
the deferred body. It destroys members in reverse order, then the base.

The [inheritance tests](../tests/cpp/test_cpp_polymorphic_inheritance.py)
check table contents and compare cleanup order with C++17.

### User-provided constructor exception specifications

The D1 and C1 declaration owners now share the special-member exception
specifier grammar (N4659 [except.spec]/1–3). A user-provided C1 without a
specifier is potentially throwing, whatever its body does.
The supported `noexcept`, integral constant-expression `noexcept(expr)`
and `throw()` forms are retained on inline, out-of-class, and instantiated
class-template constructors. The definition must match the declared effective
specification; the selected overload carries its own contract.

The contract covers neither the arguments of the call nor expanded default
arguments. An exception from the body of a non-throwing constructor terminates
the program.

### C++17 platform reference qualification

Run [45643044565](https://github.com/ikshengmin/pcc/actions/runs/45643044565),
source `5f101c6160d8301d9d3fd5f1e82e0686e38b7f23`, dedicated
Linux job [139306814071](https://github.com/ikshengmin/pcc/actions/runs/45643044565/job/139306814071):
artifact `15035827358` has 193 ordinary, 172 cross-object and all 86 owned
native nodes passing; the G++ 13.3 reference is 85/86. The sole failed node is
`test_cpp_platform_explicit_cpp17_reference[class-const-empty-default-construction-cwg2394]`.
Its original `const Outer` contains a `const Empty` member; G++ rejects its
default construction. [WG21 CWG2394](https://cplusplus.github.io/CWG/issues/2394.html)
was accepted as a defect correction in February 2019. The
[GCC DR table](https://gcc.gnu.org/projects/cxx-dr-status.html) does not
identify an implementing GCC release for that correction; the
[Clang DR table](https://clang.llvm.org/cxx_dr_status.html) records Clang 15.
The same run's Darwin artifact `15037941529` has Apple Clang 17.0.0 executing
all 86 original reference nodes successfully, including CWG2394.

The dedicated normative C++17 platform gate now names its real comparator:
Ubuntu 24.04 `clang++-18` and macOS `clang++`. The
[hosted Ubuntu image inventory](https://github.com/actions/runner-images/blob/main/images/ubuntu/Ubuntu2404-Readme.md)
includes Clang 18.1.3, and the same run's Linux source reference artifact
`15036234690` records the actual installed Clang 18.1.3 C driver. C++ invocation
spelling remains distinct from its resolved executable path. Within the existing
90 s / 1 GiB guarded reference phase, `scripts/ci_validation_cpp_reference.py`
requires the exact bound compiler identity, Clang 15 or later, successful
compilation and execution of a CWG2394 positive probe, and rejection of a
non-const-default-constructible negative control. It then executes every
original platform reference node using that same qualified compiler. No
per-node fallback, tolerated reference error, changed source or relaxed pytest
policy is introduced. Linux G++ runs the same capability probes as an
independent diagnostic and retains its actual raw results and mismatch label;
its rejection is not an acceptance result. The historical G++ job cannot
qualify a fresh performance A/B baseline for this renamed mandatory gate.

Local Linux validation on this change: 441 CI/AB contract tests, all 6060
ordinary C++ tests and 49 subtests, and all 86 native owned ELF platform nodes
passed under the existing gate limits. The unchanged 86-node external G++
14.2 reference remains 85/86, with the same sole CWG2394 rejection. G++ 14.2
also fails the new positive capability probe while rejecting the negative
control as required; the strict qualifier records `CAPABILITY_MISMATCH`.
This environment has no Linux Clang installation; the new Linux Clang
capability and 86-node reference run remain hosted-CI obligations, not a
local pass. The independent Linux Source / cpp / reference lane retains its
G++ binding and all obligations: artifact `15036234690` records 9 failures
among 1207 nodes, including CWG2394. No full-source reference or TinyXML2 pass
follows from changing the dedicated platform comparator.


The next hosted run [45663526933](https://github.com/ikshengmin/pcc/actions/runs/45663526933)
(artifact `15046868002`) confirmed Ubuntu Clang 18.1.3's normative
capability: the positive native probe returned 42 and the negative was rejected.
G++ remained a separately labeled mismatch. The reference phase itself hit
`MEMORY_LIMIT` at 1,281,925,120 bytes (8.35 s), not a language disagreement:
the peak process sample contained six external Clang drivers, six cc1 children,
and all six pytest workers. The platform case now acquires the existing portable
file lock at the common local-xdist session root for identity hashing and
external compilation only. Both native executions remain outside that lock.
No workflow resource limit, worker count, case identity, source, compiler
option or expectation changes. Each compile receipt records its admission
interval; failures release the same lock and remain failures.

Local Linux G++ 14.2 diagnostic, exact original 86 nodes with
`pytest -n6 --dist loadgroup -x --maxfail=0 -m integration
tests/cpp/test_cpp_platform_execution.py::test_cpp_platform_explicit_cpp17_reference`
under the 90 s / 1 GiB tree guard: completed in 6.64 s with 440,233,984 B peak.
86 receipts came from all six workers, with one shared lock path and no
overlapping compiler admission intervals; 170 reference executions agreed.
The sole compile failure remains G++'s CWG2394 rejection (85 passed, 1 failed).
Three admission regressions failed on the previous code and passed after this
change. Whole ordinary C++ plus the CI validation and qualification contracts:
6290 passed and 49 subtests passed, guard peak 183,455,744 B. These are local
diagnostic and host-test observations, not a Linux Clang or macOS pass; the
next hosted cycle must execute all 86 qualified reference nodes.


### Ordinary class-head `final`

For ordinary non-template class definitions, the contextual class-virt-specifier
`final` is retained on the canonical class identity after the actual definition.
A forward declaration or type alias does not create a second identity or erase
that fact. Every already-admitted direct base-specifier resolves its nominal
class first, then rejects derivation from a final class before layout or object
emission ([class]/2, [class.derived]). `final` remains an ordinary identifier
when used as the class name; a final derived class itself is legal. This change
does not alter C projection, constructor, virtual-dispatch or ABI layout rules,
and does not admit template class-head final or new base-specifier shapes.

The bounded NumPy 2.4.4 test authenticates the original `half.hpp` and extracts
its exact `class Half final {` head and private `uint16_t bits_;` member,
then uses an explicitly authored ordinary class body with those tokens. This
does not compile the full original Half class or any generated NumPy config.
