"""abi::__cxa_demangle: the names of the Itanium C++ ABI, section 5.1.5, as C++ writes them.

<cxxabi.h> defines the function itself, so a program needs no library for it.
Clang gives the same text for every row of NAMES and refuses REFUSED. OWN has
the texts that differ from Clang's, and the gaps.
"""
import pytest

from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import REFERENCE_UNAVAILABLE, UNAVAILABLE, run_owned_cpp, run_reference_cpp
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

LIBRARY = TRAPPING_LIBRARY + ''.join('.globl %s\n%s:\n  ud2\n' % (name, name)
                                     for name in ('memcmp', 'realloc', 'strcspn', 'strlen'))
NAMES = (
    ('i', 'int'),
    ('PKc', 'char const*'),
    ('N3c106DeviceE', 'c10::Device'),
    ('St6vectorIiSaIiEE', 'std::vector<int, std::allocator<int>>'),
    ('_Z1fv', 'f()'),
    ('_Z3addii', 'add(int, int)'),
    ('_ZN1n1SIiE1fERPKi', 'n::S<int>::f(int const*&)'),
    ('_ZN1n1SIiEC1Ei', 'n::S<int>::S(int)'),
    ('_ZN1n1SIiED0Ev', 'n::S<int>::~S()'),
    ('_ZTIN3c106DeviceE', 'typeinfo for c10::Device'),
    ('_ZTV1A', 'vtable for A'),
    ('_ZTS1A', 'typeinfo name for A'),
    ('_ZGVZ1fvE1x', 'guard variable for f()::x'),
    ('_ZZ1fvE1x', 'f()::x'),
    ('_ZZ1fvE1x_0', 'f()::x'),
    ('_ZZ1fvE1x__12_', 'f()::x'),
    ('_ZNSsC1EPKcRKSaIcE', 'std::basic_string<char, std::char_traits<char>, std::allocator<char>>::basic_string(char const*, std::allocator<char> const&)'),
    ('_ZNSs6appendERKSs', 'std::string::append(std::string const&)'),
    ('_ZNKSt6vectorIiSaIiEE4sizeEv', 'std::vector<int, std::allocator<int>>::size() const'),
    ('_ZN12_GLOBAL__N_11fEv', '(anonymous namespace)::f()'),
    ('_Z1fPFivE', 'f(int (*)())'),
    ('_Z1fPFiPFvcEiEPA3_i', 'f(int (*)(void (*)(char), int), int (*) [3])'),
    ('_Z1fRA3_KiOA4_A5_c', 'f(int const (&) [3], char (&&) [4][5])'),
    ('_Z1fM1AiMS_FivEMS_KFvvE', 'f(int A::*, int (A::*)(), void (A::*)() const)'),
    ('_Z1fIiEvT_', 'void f<int>(int)'),
    ('_Z1fIiET_S0_S0_', 'int f<int>(int, int)'),
    ('_Z1fIJicdEEvDpT_', 'void f<int, char, double>(int, char, double)'),
    ('_Z1fIJEEvDpT_', 'void f<>()'),
    ('_Z1fIJicdEEvDpRKT_', 'void f<int, char, double>(int const&, char const&, double const&)'),
    ('_Z1fIJicEEvDpPFT_iE', 'void f<int, char>(int (*)(int), char (*)(int))'),
    ('_Z1gIiJicEEvT_DpT0_', 'void g<int, int, char>(int, int, char)'),
    ('_Z1fILi3EEvv', 'void f<3>()'),
    ('_Z1fILin3EEvv', 'void f<-3>()'),
    ('_Z1fILj3ELl4ELm5ELx6ELy7ELc97ELs8EEvv', 'void f<3u, 4l, 5ul, 6ll, 7ull, (char)97, (short)8>()'),
    ('_Z1fILb1ELb0EEvv', 'void f<true, false>()'),
    ('_Z1fILN1n5ColorE3EEvv', 'void f<(n::Color)3>()'),
    ('_Z1fILDn0EEvv', 'void f<nullptr>()'),
    ('_Z1fIXadL_Z1gvEEEvv', 'void f<&g()>()'),
    ('_Z1fIL_Z1xEEvv', 'void f<x>()'),
    ('_ZN1AcviEv', 'A::operator int()'),
    ('_ZN1AcvT_IiEEv', 'A::operator int<int>()'),
    ('_ZNK1AcvbEv', 'A::operator bool() const'),
    ('_ZN1AplERKS_', 'A::operator+(A const&)'),
    ('_ZN1AaSEOS_', 'A::operator=(A&&)'),
    ('_ZN1AixEm', 'A::operator[](unsigned long)'),
    ('_ZN1AclEv', 'A::operator()()'),
    ('_ZnwmSt11align_val_t', 'operator new(unsigned long, std::align_val_t)'),
    ('_ZdaPv', 'operator delete[](void*)'),
    ('_Zli2_kPKc', 'operator"" _k(char const*)'),
    ('_ZN1AleERKS_', 'A::operator<=(A const&)'),
    ('_ZNR1A1fEv', 'A::f() &'),
    ('_ZNO1A1fEv', 'A::f() &&'),
    ('_ZNVK1A1fEv', 'A::f() const volatile'),
    ('_Z1fPrKi', 'f(int const restrict*)'),
    ('_Z1fPVKi', 'f(int const volatile*)'),
    ('_Z1fRKPKc', 'f(char const* const&)'),
    ('_Z1fDn', 'f(std::nullptr_t)'),
    ('_Z1fDsDiDu', 'f(char16_t, char32_t, char8_t)'),
    ('_Z1fz', 'f(...)'),
    ('_Z1fiz', 'f(int, ...)'),
    ('_Z1fnogt', 'f(__int128, unsigned __int128, __float128, unsigned short)'),
    ('_Z1fCdCf', 'f(double complex, float complex)'),
    ('_Z1fDv4_f', 'f(float vector[4])'),
    ('_ZTv0_n24_N1C1fEv', 'virtual thunk to C::f()'),
    ('_ZThn16_N1C1fEv', 'non-virtual thunk to C::f()'),
    ('_ZTch0_h16_N1C1fEv', 'covariant return thunk to C::f()'),
    ('_ZTC1D0_1B', 'construction vtable for B-in-D'),
    ('_ZTT1D', 'VTT for D'),
    ('_ZTW1x', 'thread-local wrapper routine for x'),
    ('_ZTH1x', 'thread-local initialization routine for x'),
    ('_ZGR1x_', 'reference temporary for x'),
    ('_ZGR1x0_', 'reference temporary for x'),
    ('_ZZ1fvENKUlvE_clEv', "f()::'lambda'()::operator()() const"),
    ('_ZZ1fvENKUliE0_clEi', "f()::'lambda0'(int)::operator()(int) const"),
    ('_ZZ1fvENKUlT_E_clIiEEDaS_', "auto f()::'lambda'(auto)::operator()<int>(auto) const"),
    ('_ZZN1A1fEvEN1B1gEv', 'A::f()::B::g()'),
    ('_ZN1A1BUt_E', "A::B::'unnamed'"),
    ('_ZZ1fvENUt_C1Ev', "f()::'unnamed'::()"),
    ('_ZZ1fvEs', 'f()::string literal'),
    ('_ZZ1fvEs_0', 'f()::string literal'),
    ('_ZZ1fiEd_NKUlvE_clEv', "f(int)::'lambda'()::operator()() const"),
    ('_ZN1fB3abcEv', 'f[abi:abc]()'),
    ('_Z1fB3abcB3defv', 'f[abi:abc][abi:def]()'),
    ('_Z1fv.cold', 'f() (.cold)'),
    ('_Z1fv.isra.0', 'f() (.isra.0)'),
    ('_ZNSt3__16vectorIiNS_9allocatorIiEEE9push_backEOi', 'std::__1::vector<int, std::__1::allocator<int>>::push_back(int&&)'),
    ('_ZNSt3__112basic_stringIcNS_11char_traitsIcEENS_9allocatorIcEEEC1ERKS5_', 'std::__1::basic_string<char, std::__1::char_traits<char>, std::__1::allocator<char>>::basic_string(std::__1::basic_string<char, std::__1::char_traits<char>, std::__1::allocator<char>> const&)'),
    ('_ZNSolsEi', 'std::ostream::operator<<(int)'),
    ('_ZNSoC1Ev', 'std::basic_ostream<char, std::char_traits<char>>::basic_ostream()'),
    ('_ZNSt12_GLOBAL__N_11fEv', 'std::(anonymous namespace)::f()'),
    ('_Z1fIiEDTplfp_fp0_ET_S1_', 'decltype(fp + fp0) f<int>(int, int)'),
    ('_Z1fIiEDTcl1gfp_EET_', 'decltype(g(fp)) f<int>(int)'),
    ('_Z1fIiENSt9enable_ifIXsr3std11is_integralIT_EE5valueEiE4typeES1_', 'std::enable_if<std::is_integral<int>::value, int>::type f<int>(int)'),
    ('_Z1fIiEvNSt9enable_ifIXgtstT_Li4EEvE4typeE', 'void f<int>(std::enable_if<(sizeof (int) > 4), void>::type)'),
    ('_Z1fIiLi3EEvRAT0__T_', 'void f<int, 3>(int (&) [3])'),
    ('_Z1fIiEvPA10_T_', 'void f<int>(int (*) [10])'),
    ('_Z1fIRiEvOT_', 'void f<int&>(int&)'),
    ('_Z1fIOiEvRT_', 'void f<int&&>(int&)'),
    ('_Z1fIPFvvEEvT_', 'void f<void (*)()>(void (*)())'),
    ('_Z1fIA3_iEvRT_', 'void f<int [3]>(int (&) [3])'),
    ('_Z1fIFviEEvPT_', 'void f<void (int)>(void (*)(int))'),
    ('_Z1fPDoFvvE', 'f(void (*)() noexcept)'),
    ('_Z1fPKFvvE', 'f(void (*)() const)'),
    ('_Z1fM1AKDoFvvE', 'f(void (A::*)() const noexcept)'),
    ('_ZN1AIiE1BIcE1fEv', 'A<int>::B<char>::f()'),
    ('_ZN1AIiE1fIcEEvT_', 'void A<int>::f<char>(char)'),
    ('_Z1fI1BIiEEvT_', 'void f<B<int>>(B<int>)'),
    ('_Z1fI1BEvT_IiE', 'void f<B>(B<int>)'),
    ('_Z4funcSs', 'func(std::string)'),
    ('_Z4funcRSoRSiRSd', 'func(std::ostream&, std::istream&, std::iostream&)'),
    ('_Z1fN1a1bENS_1cE', 'f(a::b, a::c)'),
    ('_Z1fN1a1bES0_PS0_RKS0_S3_', 'f(a::b, a::b, a::b*, a::b const&, a::b const&)'),
    ('_ZN5boost6detailL1xE', 'boost::detail::x'),
    ('_ZL1fv', 'f()'),
    ('_ZSt4moveIRiEONSt16remove_referenceIT_E4typeEOS2_', 'std::remove_reference<int&>::type&& std::move<int&>(int&)'),
    ('_ZSt7forwardIiEOT_RNSt16remove_referenceIS0_E4typeE', 'int&& std::forward<int>(std::remove_reference<int>::type&)'),
    ('_ZNSt8functionIFivEEC1IPS0_vEET_', 'std::function<int ()>::function<int (*)(), void>(int (*)())'),
    ('_Z1fU3AS1Pi', 'f(int* AS1)'),
    ('_Z1fPU3AS1i', 'f(int AS1*)'),
    ('_Z1fu5__foo', 'f(__foo)'),
    ('_Z1fDF16_', 'f(_Float16)'),
    ('_Z1fDF16b', 'f(std::bfloat16_t)'),
    ('_Z1fDB12_', 'f(_BitInt(12))'),
    ('_Z1fIiE1AIXntsrT_1bEES0_', 'A<!int::b> f<int>(A)'),
    ('_Z1fILi1ELi2EEvPA_c', 'void f<1, 2>(char (*) [])'),
    ('_Z1fPA_i', 'f(int (*) [])'),
    ('_ZN1AC2Ev', 'A::A()'),
    ('_ZN1AIiED1Ev', 'A<int>::~A()'),
    ('_ZN1AC1IiEET_', 'A::A<int>(int)'),
    ('_Z1fIJicEEv1AIJDpT_EE', 'void f<int, char>(A<int, char>)'),
    ('_Z1fIJicEEvPFvDpT_E', 'void f<int, char>(void (*)(int, char))'),
    ('_Z1fIJicEEv1AIJPDpT_EE', 'void f<int, char>(A<int, char*>)'),
    ('_Z1fIiEvT_PS0_PKS0_', 'void f<int>(int, int*, int const*)'),
    ('_Z1fPPPPPPPPPPi', 'f(int**********)'),
    ('_Z1fIiE', 'f<int>'),
    ('_Z1fIiTnT_Li3EEvv', 'void f<int, 3>()'),
    ('_Z1fIiTyiEvv', 'void f<int, int>()'),
    ('_ZN1a1bIiE1cIfEEvT_S3_', 'void a::b<int>::c<float>(float, float)'),
    ('_ZN1aC1IiEERKNS_1bIT_EE', 'a::a<int>(a::b<int> const&)'),
    ('_ZlsRSoRKN3c106DeviceE', 'operator<<(std::ostream&, c10::Device const&)'),
    ('_ZN1AaSERKS_', 'A::operator=(A const&)'),
    ('_ZN1AptEv', 'A::operator->()'),
    ('_ZN1AdeEv', 'A::operator*()'),
    ('_ZN1AppEi', 'A::operator++(int)'),
    ('_ZN1AntEv', 'A::operator!()'),
    ('_ZN1AcmERKS_', 'A::operator,(A const&)'),
    ('_ZN1AssERKS_', 'A::operator<=>(A const&)'),
    ('_ZN1AawEv', 'A::operator co_await()'),
    ('_ZN1AngEv', 'A::operator-()'),
    ('_ZN1A4sizeEv.123', 'A::size() (.123)'),
    ('_Z1fIJLi1ELi2ELi3EEEvv', 'void f<1, 2, 3>()'),
    ('_Z1fIiJcdEiEvT_DpT0_T1_', 'void f<int, char, double, int>(int, char, double, int)'),
    ('_Z1fPA3_PFivE', 'f(int (* (*) [3])())'),
    ('_Z1fPFPA3_ivE', 'f(int (* (*)()) [3])'),
    ('_Z1fPFPFivEvE', 'f(int (* (*)())())'),
    ('_Z1gIiEPFT_vES0_', 'int (*g<int>(int))()'),
    ('_Z1gIiEPA3_T_S0_', 'int (*g<int>(int)) [3]'),
    ('_Z1fMN1A1BEFivE', 'f(int (A::B::*)())'),
    ('_Z1fOKi', 'f(int const&&)'),
    ('_ZN1AIXstiEE1fEv', 'A<sizeof (int)>::f()'),
    ('_ZN1AIXplLi1ELi2EEE1fEv', 'A<1 + 2>::f()'),
    ('_ZN1AIXquLb1ELi2ELi3EEE1fEv', 'A<true ? 2 : 3>::f()'),
    ('_ZN1AIXaaLb1EntLb0EEE1fEv', 'A<true && !false>::f()'),
    ('_Z1fIiEDTcvT__EEv', 'decltype((int)()) f<int>()'),
    ('_Z1fIiEDTcvT_Li1EEv', 'decltype((int)(1)) f<int>()'),
    ('_Z1fIiEDTtlT_Li1ELi2EEEv', 'decltype(int{1, 2}) f<int>()'),
    ('_Z1fIiEDTdtfp_1xET_', 'decltype(fp.x) f<int>(int)'),
    ('_Z1fIiEDTptfp_1xET_', 'decltype(fp->x) f<int>(int)'),
    ('_Z1fIiEDTixfp_Li0EET_', 'decltype(fp[0]) f<int>(int)'),
    ('_Z1fIiEDTscT_Li1EEv', 'decltype(static_cast<int>(1)) f<int>()'),
    ('_Z1fIiEDTnxLi1EEv', 'decltype(noexcept (1)) f<int>()'),
    ('_Z1fIJiiEEvDpNSt9enable_ifIXsrT_1vEiE4typeE', 'void f<int, int>(std::enable_if<int::v, int>::type, std::enable_if<int::v, int>::type)'),
    ('_Z1fIJiiEEDTcl1gspfp_EEDpT_', 'decltype(g(fp...)) f<int, int>(int, int)'),
    ('_Z1fIJiiEEDTsZT_Ev', 'decltype(sizeof...(int, int)) f<int, int>()'),
    ('_Z1fIJiiEEvPA_iAsZT__c', 'void f<int, int>(int (*) [], char [sizeof...(int, int)])'),
    ('_ZN1AIiEC2IcEET_', 'A<int>::A<char>(char)'),
    ('_ZN1A1BC1Ev', 'A::B::B()'),
    ('_ZN1AIiE1BC1ES1_', 'A<int>::B::B(A<int>::B)'),
    ('_ZNKSt3mapIiiE4findERKi', 'std::map<int, int>::find(int const&) const'),
    ('_ZNSaIcEC1Ev', 'std::allocator<char>::allocator()'),
    ('_ZNSbIwSt11char_traitsIwESaIwEEC1Ev', 'std::basic_string<wchar_t, std::char_traits<wchar_t>, std::allocator<wchar_t>>::basic_string()'),
    ('_ZZN3c104impl1fEvENKUlRKT_E_clINS_6DeviceEEEDaS3_', "auto c10::impl::f()::'lambda'(auto const&)::operator()<c10::Device>(auto const&) const"),
    ('_ZZZ1fvENKUlvE_clEvENKUlvE_clEv', "f()::'lambda'()::operator()() const::'lambda'()::operator()() const"),
    ('_ZNSt5__pcc4listIiSt9allocatorIiEE1fEv', 'std::__pcc::list<int, std::allocator<int>>::f()'),
    ('_Z1fDTfL0p_E', 'f(decltype(fp))'),
    ('_Z3fooILPKc0EEvv', 'void foo<(char const*)0>()'),
    ('_Z1fIJicEEvSt5tupleIJDpT_EE', 'void f<int, char>(std::tuple<int, char>)'),
    ('_Z1fv.', 'f() (.)'),
    ('_Z1fv.a.b', 'f() (.a.b)'),
    ('_ZTv0_n24_NK1C1fEv', 'virtual thunk to C::f() const'),
    ('_ZGVN1A1xE', 'guard variable for A::x'),
    ('_ZTIPKc', 'typeinfo for char const*'),
    ('_ZTIFivE', 'typeinfo for int ()'),
    ('_ZTSPFivE', 'typeinfo name for int (*)()'),
    ('_ZN9__gnu_cxxeqIPKcSsEEbRKNS_17__normal_iteratorIT_T0_EES8_', 'bool __gnu_cxx::operator==<char const*, std::string>(__gnu_cxx::__normal_iterator<char const*, std::string> const&, __gnu_cxx::__normal_iterator<char const*, std::string> const&)'),
    ('_ZNK1AcvPT_IiEEv', 'A::operator int*<int>() const'),
    ('_ZN1AcvPFivEEv', 'A::operator int (*)()()'),
    ('_ZN1AcvMS_iEv', 'A::operator int A::*()'),
    ('_Z1fPKA3_i', 'f(int const (*) [3])'),
    ('_Z1fRKA3_A4_i', 'f(int const (&) [3][4])'),
    ('_ZL1fILi1EEvv', 'void f<1>()'),
    ('_ZN1A1fEPFvS_E', 'A::f(void (*)(A))'),
    ('_Z1fPrVKi', 'f(int const volatile restrict*)'),
    ('_Z1fPKPVi', 'f(int volatile* const*)'),
    ('_Z1fIPKcEvT_', 'void f<char const*>(char const*)'),
    ('_Z1fIKiEvPT_', 'void f<int const>(int const*)'),
    ('_Z1fIKFivEEvPT_', 'void f<int () const>(int (*)() const)'),
    ('_Z1fIA_iEvRKT_', 'void f<int []>(int const (&) [])'),
    ('_ZN1AIiEaSERKS0_', 'A<int>::operator=(A<int> const&)'),
    ('_ZN1AIiEaSIcEERS0_RKS_IT_E', 'A<int>& A<int>::operator=<char>(A<char> const&)'),
    ('_Z1fU8__strongP11objc_object', 'f(objc_object* __strong)'),
    ('_ZN1n1fIiEEvT_NS_1AIS1_EE', 'void n::f<int>(int, n::A<int>)'),
    ('_ZN5clone1xE.llvm.123', 'clone::x (.llvm.123)'),
    ('_Z1xB5cxx11', 'x[abi:cxx11]'),
    ('_ZNSt7__cxx1112basic_stringIcSt11char_traitsIcESaIcEEC1Ev', 'std::__cxx11::basic_string<char, std::char_traits<char>, std::allocator<char>>::basic_string()'),
    ('_Z1fPDxFvvE', 'f(void (*)())'),
    ('_Z1fPFvvEz', 'f(void (*)(), ...)'),
    ('_ZTAXtl1ALi1EEE', 'template parameter object for A{1}'),
    ('_Z1fIXtl1ALi1EEEEvv', 'void f<A{1}>()'),
    ('_ZDC1a1bE', '[a, b]'),
    ('_ZNDC1a1bEE', '[a, b]'),
    ('_ZN1SUt0_1fEv', "S::'unnamed0'::f()"),
    ('_ZN1ACI11BEi', 'A::A(int)'),
    ('_ZZ1fvENUlvE_C1Ev', "f()::'lambda'()::()"),
    ('_ZZ1fvENUlvE_D1Ev', "f()::'lambda'()::~()"),
    ('_ZN1AIXanorLi1ELi2ELi3EEE1fEv', 'A<(1 | 2) & 3>::f()'),
    ('_ZN1AIXmlplLi1ELi2ELi3EEE1fEv', 'A<(1 + 2) * 3>::f()'),
    ('_ZN1AIXplLi1EmlLi2ELi3EEE1fEv', 'A<1 + 2 * 3>::f()'),
    ('_ZN1AIXmiLi1EmiLi2ELi3EEE1fEv', 'A<1 - (2 - 3)>::f()'),
    ('_ZN1AIXmimiLi1ELi2ELi3EEE1fEv', 'A<1 - 2 - 3>::f()'),
    ('_ZN1AIXooaaLb1ELb1ELb1EEE1fEv', 'A<true && true || true>::f()'),
    ('_ZN1AIXaaooLb1ELb1ELb1EEE1fEv', 'A<(true || true) && true>::f()'),
    ('_ZN1AIXngplLi1ELi2EEE1fEv', 'A<-(1 + 2)>::f()'),
    ('_ZN1AIXeqltLi1ELi2ELb1EEE1fEv', 'A<1 < 2 == true>::f()'),
    ('_ZN1AIXltLi1EgtLi2ELi3EEE1fEv', 'A<1 < (2 > 3)>::f()'),
    ('_ZN1AIXrsLi8ELi1EEE1fEv', 'A<(8 >> 1)>::f()'),
    ('_ZN1AIXgtLi8ELi1EEE1fEv', 'A<(8 > 1)>::f()'),
    ('_ZN1AIXaagtLi8ELi1ELb1EEE1fEv', 'A<(8 > 1) && true>::f()'),
    ('_ZN1AIXssLi8ELi1EEE1fEv', 'A<8 <=> 1>::f()'),
    ('_ZN1AIXaSL_Z1xELi1EEE1fEv', 'A<x = 1>::f()'),
    ('_ZN1AIXcmLi8ELi1EEE1fEv', 'A<(8, 1)>::f()'),
    ('_Z1fIiEDTcl1gIXgtLi1ELi2EEEfp_EET_', 'decltype(g<(1 > 2)>(fp)) f<int>(int)'),
    ('_ZN1AIXppL_Z1xEEE1fEv', 'A<x++>::f()'),
    ('_ZN1AIXpp_L_Z1xEEE1fEv', 'A<++x>::f()'),
    ('_ZN1AIXdsLi1ELi2EEE1fEv', 'A<1.*2>::f()'),
    ('_ZN1AIXaaLb1Entsr3stdE1vIiEEE1fEv', 'A<true && !std::v<int>>::f()'),
    ('_ZN3c10plIdiTnNSt9enable_ifIXaasr3stdE19is_floating_point_vIT_Esr3stdE13is_integral_vIT0_EEiE4typeELi0EEENS_7complexIS2_EERKS3_RKS7_', 'c10::complex<double> c10::operator+<double, int, 0>(int const&, c10::complex<double> const&)'),
    ('_ZSt7forwardISt14default_deleteIN3c1017AllocationPlannerEEEOT_RNSt16remove_referenceIS4_E4typeE', 'std::default_delete<c10::AllocationPlanner>&& std::forward<std::default_delete<c10::AllocationPlanner>>(std::remove_reference<std::default_delete<c10::AllocationPlanner>>::type&)'),
    ('_ZN3c10dvIfsTnNSt9enable_ifIXaasr3stdE19is_floating_point_vIT_Esr3stdE13is_integral_vIT0_EEiE4typeELi0EEENS_7complexIS2_EERKS3_RKS7_', 'c10::complex<float> c10::operator/<float, short, 0>(short const&, c10::complex<float> const&)'),
    ('_ZNK3c106SymInt22operator_mod_slow_pathERKS0_', 'c10::SymInt::operator_mod_slow_path(c10::SymInt const&) const'),
    ('_ZNSt5__pcc10shared_ptrIN3c1014FakeTensorModeEEaSERKS3_', 'std::__pcc::shared_ptr<c10::FakeTensorMode>::operator=(std::__pcc::shared_ptr<c10::FakeTensorMode> const&)'),
    ('_ZN3c107DataPtrC1EOS0_', 'c10::DataPtr::DataPtr(c10::DataPtr&&)'),
    ('_ZN3c1011ThreadLocalISt12basic_stringIcSt11char_traitsIcESt9allocatorIcEEEptEv', 'c10::ThreadLocal<std::basic_string<char, std::char_traits<char>, std::allocator<char>>>::operator->()'),
    ('_ZNSt4pairIxNSt5__pcc10shared_ptrIxEEEC1EOS3_', 'std::pair<long long, std::__pcc::shared_ptr<long long>>::pair(std::pair<long long, std::__pcc::shared_ptr<long long>>&&)'),
    ('_ZN6caffe26detail11_PickDeleteIN3c1015Float8_e4m3fnuzEEEPFvPvEv', 'void (*caffe2::detail::_PickDelete<c10::Float8_e4m3fnuz>())(void*)'),
    ('_ZSt8exchangeISt8optionalIN3c109ExtraMeta12FakeItemMemoEES3_ET_RS5_OT0_', 'std::optional<c10::ExtraMeta::FakeItemMemo> std::exchange<std::optional<c10::ExtraMeta::FakeItemMemo>, c10::ExtraMeta::FakeItemMemo>(std::optional<c10::ExtraMeta::FakeItemMemo>&, c10::ExtraMeta::FakeItemMemo&&)'),
    ('_ZN3c10plEjRKNS_6SymIntE', 'c10::operator+(unsigned int, c10::SymInt const&)'),
    ('_ZN3c10miIdaTnNSt9enable_ifIXaasr3stdE19is_floating_point_vIT_Esr3stdE13is_integral_vIT0_EEiE4typeELi0EEENS_7complexIS2_EERKS3_RKS7_', 'c10::complex<double> c10::operator-<double, signed char, 0>(signed char const&, c10::complex<double> const&)'),
    ('_ZNSt5__pcc10shared_ptrIN3c1013DebugInfoBaseEEC1EOS3_', 'std::__pcc::shared_ptr<c10::DebugInfoBase>::shared_ptr(std::__pcc::shared_ptr<c10::DebugInfoBase>&&)'),
    ('_ZSt7forwardIN3c109ExtraMeta11FakeSymMemoEEOT_RNSt16remove_referenceIS3_E4typeE', 'c10::ExtraMeta::FakeSymMemo&& std::forward<c10::ExtraMeta::FakeSymMemo>(std::remove_reference<c10::ExtraMeta::FakeSymMemo>::type&)'),
    ('_ZSt8exchangeIPN3c104impl3cow17COWDeleterContextEDnET_RS5_OT0_', 'c10::impl::cow::COWDeleterContext* std::exchange<c10::impl::cow::COWDeleterContext*, std::nullptr_t>(c10::impl::cow::COWDeleterContext*&, std::nullptr_t&&)'),
    ('_ZNSt5__pcc10shared_ptrIN3c107monitor6detail23DynamicCounterBackendIfEEC1EOS5_', 'std::__pcc::shared_ptr<c10::monitor::detail::DynamicCounterBackendIf>::shared_ptr(std::__pcc::shared_ptr<c10::monitor::detail::DynamicCounterBackendIf>&&)'),
    ('_ZNKSt10less_equalIN3c106SymIntEEclERKS1_S4_', 'std::less_equal<c10::SymInt>::operator()(c10::SymInt const&, c10::SymInt const&) const'),
    ('_ZN3c10gtERKNS_6SymIntEd', 'c10::operator>(c10::SymInt const&, double)'),
    ('_ZN3c10plERKNS_6SymIntEy', 'c10::operator+(c10::SymInt const&, unsigned long long)'),
    ('_ZN3c10gtERKNS_6SymIntEi', 'c10::operator>(c10::SymInt const&, int)'),
    ('_ZSt4moveIRN3c107StorageEEONSt16remove_referenceIT_E4typeEOS4_', 'std::remove_reference<c10::Storage&>::type&& std::move<c10::Storage&>(c10::Storage&)'),
    ('_ZNK3c107complexIfEcvSt7complexIT_EIfEEv', 'c10::complex<float>::operator std::complex<float><float>() const'),
    ('_ZN3c1012sum_integersINSt5__pcc15__list_iteratorIiiEETnNSt9enable_ifIXsr3stdE13is_integral_vINSt15iterator_traitsIT_E10value_typeEEEiE4typeELi0EEExS6_S6_', 'long long c10::sum_integers<std::__pcc::__list_iterator<int, int>, 0>(std::__pcc::__list_iterator<int, int>, std::__pcc::__list_iterator<int, int>)'),
    ('_ZN3c106detail15RangeEnumeratorI12CStringRangeEC1EOS2_', 'c10::detail::RangeEnumerator<CStringRange>::RangeEnumerator(CStringRange&&)'),
    ('_ZN3c10leERKNS_6SymIntEj', 'c10::operator<=(c10::SymInt const&, unsigned int)'),
)
REFUSED = (
    '_ZN3c1013intrusive_ptrINS_11SymNodeImplENS_6detail34intrusive_target_default_null_typeIS1_EEE8reset_Ev',
    '_ZN1A1fEUa9enable_ifv',
    '_Z1fIiEvDTnwT_E',
    'main',
    'clone',
    '_Z',
    '_Zf',
    '_ZN',
    '_ZN1A',
    '_Z1',
    '_Z99x',
    '_Z1fS_',
    '_Z1fT_',
    'x1',
    '_ZN1AIE',
    '_ZNE',
    'S_',
    'St',
    '_ZSt',
    '_ZS_',
    '_Z0v',
    '_Z1fI',
    '_Z1fIiEv',
    '_Z1fvv',
    '_Z1fvi',
    '_Z1fILZ1gvE1xEEvv',
    '_Z1fDpT_',
    '_Z1fDTnullE',
    '_ZN1AIdLd0EE1fEv',
    '_ZN1SD9Ev',
    '_ZN1SC9Ev',
    '_ZN1AIXanLi8EoLi1EEE1fEv',
    '_ZN1AIXfplT_EEE1fEv',
    '',
)
OWN = (
    # `>` needs parentheses only in a list of template arguments, and there it needs them.
    ('_ZN1AIXquLb1EquLb1ELi2ELi3EquLb0ELi1ELi2EEE1fEv', 'A<true ? (true ? 2 : 3) : (false ? 1 : 2)>::f()'),
    ('_ZN1AIXstN1BIXgtLi1ELi2EEEEEE1fEv', 'A<sizeof (B<(1 > 2)>)>::f()'),
    ('_Z1fIiEDTgtfp_Li1EET_', 'decltype(fp > 1) f<int>(int)'),
    ('_Z1fILi3EEvRAgtT_Li2E_i', 'void f<3>(int (&) [3 > 2])'),
    ('_ZN1AIXdeadL_Z1xEEE1fEv', 'A<*&x>::f()'),
    # A floating literal and a closure with its own template parameters are not read.
    ('_Z1fILf3f800000EEvv', None),
    ('_ZZ1fvEUlTyT_E_', None),
)

PROGRAM = '''
#include <cxxabi.h>
#include <cstdlib>
#include <cstring>
struct Row { const char *name, *text; };
static const Row rows[] = {
%s};
// The number of the first row with another text, or 0.
int cpp_test_entry() {
  int number = 0;
  for (const Row &row : rows) {
    ++number;
    int status = 1; std::size_t size = 0;
    char *text = abi::__cxa_demangle(row.name, nullptr, &size, &status);
    bool same = row.text ? status == 0 && text && !strcmp(text, row.text) && size == strlen(text) + 1
                         : status == -2 && text == nullptr;
    free(text);
    if (!same) return number;
  }
  return 0;
}
'''
BUFFERS = '''
#include <cxxabi.h>
#include <cstdlib>
#include <cstring>
int cpp_test_entry() {
  int status = 5, result = 0; std::size_t size = 8;
  result += abi::__cxa_demangle(nullptr, nullptr, nullptr, &status) == nullptr && status == -3;
  char *buffer = (char *)malloc(size);
  result += (abi::__cxa_demangle("i", buffer, nullptr, &status) == nullptr && status == -3) << 1;
  char *text = abi::__cxa_demangle("i", buffer, &size, &status);
  result += (text == buffer && status == 0 && !strcmp(text, "int")) << 2;
  size = 8;
  text = abi::__cxa_demangle("_Z8functionPKcS0_S0_S0_S0_S0_S0_S0_", text, &size, &status);
  result += (status == 0 && strlen(text) > 100 && size > 100 && !strcmp(text + strlen(text) - 13, " char const*)")) << 3;
  free(text);
  text = abi::__cxa_demangle("PKc", nullptr, nullptr, nullptr);
  result += !strcmp(text, "char const*") << 4;
  free(text);
  return result;
}
'''


def program(rows):
    def quoted(text):
        return 'nullptr' if text is None else '"' + text.replace('\\', '\\\\').replace('"', '\\"') + '"'
    return PROGRAM % ''.join('  {%s, %s},\n' % (quoted(name), quoted(text)) for name, text in rows)


SAME = NAMES + tuple((name, None) for name in REFUSED)
PROGRAMS = {'names': (program(SAME), 0), 'own-names': (program(OWN), 0), 'buffers': (BUFFERS, 31)}


def units(source, target='arm64-apple-darwin'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp')),)


@pytest.mark.parametrize('name', PROGRAMS)
def test_programs_compile_to_stable_linux_artifacts(owned_only, name):
    source = units(PROGRAMS[name][0], 'x86_64-unknown-linux-gnu')
    artifact = compile_host_cpp(source, owned_support_assembly=(LIBRARY,))
    assert artifact == compile_host_cpp(source, owned_support_assembly=(LIBRARY,))


@pytest.mark.parametrize('name', PROGRAMS)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_source_group(legacy='cpp-darwin-native', name='cpp-darwin-owned')
@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_programs_run_natively_with_owned_compile_assemble_and_link(name, tmp_path, monkeypatch):
    source, expected = PROGRAMS[name]
    assert run_owned_cpp(units(source), tmp_path, monkeypatch) == expected


@pytest.mark.parametrize('name', ('names', 'buffers'))
@pytest.mark.xdist_group(name='cpp-darwin-native')
# The expected texts are those of libc++abi; libstdc++ writes some of them differently.
@pytest.mark.pcc_gate(platforms=('darwin',), unavailable=REFERENCE_UNAVAILABLE)
def test_reference_library_gives_the_same_text(name, tmp_path):
    source, expected = PROGRAMS[name]
    assert run_reference_cpp((('unit.cpp', source),), tmp_path) == expected
