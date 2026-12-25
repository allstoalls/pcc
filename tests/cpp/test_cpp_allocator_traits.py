"""std::pointer_traits and std::allocator_traits, N4659 [pointer.traits], [allocator.traits].

Each optional member comes from the allocator if it has one, and else from the
default. The expected values come from the reference compiler.
"""
import pytest

from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY
PROGRAMS = (
    ('traits', 1437029389, r'''
#include <memory>
#include <type_traits>
''' + RECORDER + r'''
template <class T> struct Plain {
  using value_type = T;
  int id = 0;
  T *allocate(std::size_t n) { printf("allocate %d\n", int(n)); return static_cast<T *>(::operator new(n * sizeof(T))); }
  void deallocate(T *p, std::size_t n) { printf("deallocate %d\n", int(n)); ::operator delete(p); }
};
template <class T, class Tag> struct Full {
  using value_type = T;
  using pointer = T *;
  using const_pointer = const T *;
  using size_type = unsigned short;
  using difference_type = short;
  using propagate_on_container_copy_assignment = std::true_type;
  using propagate_on_container_swap = std::true_type;
  using is_always_equal = std::false_type;
  T *allocate(size_type n) { return static_cast<T *>(::operator new(n * sizeof(T))); }
  T *allocate(size_type n, const void *hint) { printf("hint %d\n", hint != nullptr); return allocate(n); }
  void deallocate(T *p, size_type) { ::operator delete(p); }
  template <class U, class... A> void construct(U *p, A &&...a) { printf("construct %d\n", int(sizeof...(A))); ::new (static_cast<void *>(p)) U(static_cast<A &&>(a)...); }
  template <class U> void destroy(U *p) { printf("destroy\n"); p->~U(); }
  size_type max_size() const { return 77; }
  Full select_on_container_copy_construction() const { printf("select\n"); return Full(); }
};
struct Item { int a, b; Item(int x, int y) : a(x), b(y) {} ~Item() { printf("~%d%d\n", a, b); } };
template <class A> void facts() {
  using T = std::allocator_traits<A>;
  printf("%d%d%d%d%d%d%d%d\n", std::is_same<typename T::pointer, typename T::value_type *>::value,
         std::is_same<typename T::const_pointer, const typename T::value_type *>::value,
         std::is_same<typename T::void_pointer, void *>::value, std::is_same<typename T::const_void_pointer, const void *>::value,
         T::propagate_on_container_copy_assignment::value, T::propagate_on_container_move_assignment::value,
         T::propagate_on_container_swap::value, T::is_always_equal::value);
  printf("%d %d %d\n", int(sizeof(typename T::size_type)), int(sizeof(typename T::difference_type)),
         int(sizeof(typename T::template rebind_alloc<long>::value_type)));
}
template <class A> void run(A a) {
  using T = std::allocator_traits<A>;
  typename T::pointer p = T::allocate(a, 2), q = T::allocate(a, 1, p);
  T::construct(a, p, 1, 2);
  T::construct(a, q, 3, 4);
  printf("%d %d\n", p->a + p->b, q->a + q->b);
  T::destroy(a, p);
  T::destroy(a, q);
  T::deallocate(a, p, 2);
  T::deallocate(a, q, 1);
  A b = T::select_on_container_copy_construction(a);
  (void)b;
}
template <class T> struct Handle {
  T *p;
  static Handle pointer_to(T &x) { return Handle{&x}; }
};
int cpp_test_entry() {
  facts<std::allocator<Item>>();
  facts<Plain<Item>>();
  facts<Full<Item, char>>();
  run(std::allocator<Item>());
  run(Plain<Item>());
  run(Full<Item, char>());
  printf("%d %d\n", int(std::allocator_traits<Full<Item, char>>::max_size(Full<Item, char>())),
         std::allocator_traits<Plain<Item>>::max_size(Plain<Item>()) == std::size_t(-1) / sizeof(Item));
  static_assert(std::is_same<std::allocator_traits<Full<int, char>>::rebind_alloc<long>, Full<long, char>>::value, "");
  static_assert(std::is_same<std::allocator_traits<std::allocator<int>>::rebind_traits<long>, std::allocator_traits<std::allocator<long>>>::value, "");
  static_assert(std::is_same<std::pointer_traits<int *>::rebind<const char>, const char *>::value, "");
  static_assert(std::is_same<std::pointer_traits<Handle<int>>::element_type, int>::value, "");
  static_assert(std::is_same<std::pointer_traits<Handle<int>>::rebind<long>, Handle<long>>::value, "");
  static_assert(std::is_same<std::pointer_traits<Handle<int>>::difference_type, std::ptrdiff_t>::value, "");
  int x = 6;
  printf("%d %d\n", *std::pointer_traits<int *>::pointer_to(x), *std::pointer_traits<Handle<int>>::pointer_to(x).p);
  return recorded();
}
'''),
    ('member-rebind', 1783895723, r'''
#include <memory>
#include <type_traits>
''' + RECORDER + r'''
template <class T, int Tag> struct Tagged {
  using value_type = T;
  template <class U> struct rebind { using other = Tagged<U, Tag>; };
  T *allocate(std::size_t n) { return std::allocator<T>().allocate(n); }
  void deallocate(T *p, std::size_t n) { std::allocator<T>().deallocate(p, n); }
};
template <class A> struct Holder {
  using Byte = typename std::allocator_traits<A>::template rebind_alloc<char>;
  using Traits = std::allocator_traits<Byte>;
  static int size() { return sizeof(typename Traits::value_type); }
  static int use() {
    Byte bytes;
    typename Traits::pointer p = Traits::allocate(bytes, 3);
    Traits::construct(bytes, p + 1, 'x');
    int v = p[1];
    Traits::deallocate(bytes, p, 3);
    return v;
  }
};
int cpp_test_entry() {
  using Long = std::allocator_traits<Tagged<int, 5>>::rebind_alloc<long>;
  printf("%d %d\n", std::is_same_v<Long, Tagged<long, 5>>, (int)sizeof(std::allocator_traits<Long>::value_type));
  printf("%d %d\n", Holder<Tagged<int, 5>>::size(), Holder<Tagged<long, 2>>::use());
  return recorded();
}
'''),
)
INVALID = (
    '#include <memory>\nstruct A {}; std::allocator_traits<A>::pointer p;',
    '#include <memory>\nstruct A { using value_type = int; }; std::allocator_traits<A>::rebind_alloc<long> p;',
)
GAPS = (
    ('#include <memory>\nint f(std::allocator_arg_t) { return 1; }', 'cpp.undeclared'),
)


def units(source, target='arm64-apple-darwin', standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(linux, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, expected, source, tmp_path, monkeypatch):
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_returns_the_same_value(name, expected, source, tmp_path):
    assert run_reference_cpp((('unit.cpp', source),), tmp_path, 'c++20') == expected


@pytest.mark.parametrize('source', INVALID)
def test_invalid_programs_are_rejected(source):
    with pytest.raises(CppDiagnostic):
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser('arm64-apple-darwin').parse(units(source)[0][1])
    assert caught.value.code == code
