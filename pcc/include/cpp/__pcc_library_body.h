// The body of an ordinary (non-template) library function in a header.
// A target that cannot coalesce external inline definitions keeps a true
// declaration, so including the header stays valid there and a use that needs
// the definition fails at link time instead of publishing duplicate symbols.
#ifndef _PCC_CXX_LIBRARY_BODY
#define _PCC_CXX_LIBRARY_BODY
#ifdef __PCC_CXX_NO_EXTERNAL_ODR
#define _PCC_LIBRARY_BODY(...) ;
#else
#define _PCC_LIBRARY_BODY(...) __VA_ARGS__
#endif
#endif
