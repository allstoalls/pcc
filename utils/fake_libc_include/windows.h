#ifndef _PCC_WINDOWS_H
#define _PCC_WINDOWS_H

/* The part of the Windows API that portable C programs use for themselves:
 * libraries, error texts, files, processes and time. Each function is one
 * that the PE linker knows the DLL of (pcc/backend/pe_x86_64.py). x64 has
 * one calling convention, so the words for it are empty. */
#ifndef _WIN32
#error windows.h is for Windows targets
#endif
#include <stddef.h>
#include <stdint.h>

#define WINAPI
#define APIENTRY
#define CALLBACK

typedef int BOOL;
typedef unsigned char BYTE;
typedef unsigned short WORD;
typedef unsigned int DWORD;
typedef unsigned int UINT;
typedef int INT;
typedef int LONG;
typedef unsigned int ULONG;
typedef long long LONGLONG;
typedef unsigned long long ULONGLONG;
typedef unsigned long long DWORD64;
typedef intptr_t INT_PTR;
typedef uintptr_t UINT_PTR;
typedef uintptr_t ULONG_PTR;
typedef intptr_t LONG_PTR;
typedef size_t SIZE_T;
typedef char CHAR;
typedef wchar_t WCHAR;
typedef void VOID;
typedef void *PVOID;
typedef void *LPVOID;
typedef const void *LPCVOID;
typedef char *LPSTR;
typedef const char *LPCSTR;
typedef wchar_t *LPWSTR;
typedef const wchar_t *LPCWSTR;
typedef DWORD *LPDWORD;
typedef void *HANDLE;
typedef HANDLE HMODULE;
typedef HANDLE HINSTANCE;
typedef HANDLE HLOCAL;
typedef INT_PTR (*FARPROC)(void);
typedef struct { DWORD dwLowDateTime, dwHighDateTime; } FILETIME;
typedef union { struct { DWORD LowPart; LONG HighPart; }; LONGLONG QuadPart; } LARGE_INTEGER;

#ifndef TRUE
#define TRUE 1
#define FALSE 0
#endif
#define MAX_PATH 260
#define INFINITE 0xFFFFFFFFu
#define INVALID_HANDLE_VALUE ((HANDLE)(intptr_t)-1)
#define STD_INPUT_HANDLE ((DWORD)-10)
#define STD_OUTPUT_HANDLE ((DWORD)-11)
#define STD_ERROR_HANDLE ((DWORD)-12)

#define ERROR_SUCCESS 0u
#define ERROR_FILE_NOT_FOUND 2u
#define ERROR_PATH_NOT_FOUND 3u
#define ERROR_ACCESS_DENIED 5u
#define ERROR_INSUFFICIENT_BUFFER 122u
#define ERROR_ALREADY_EXISTS 183u

#define FORMAT_MESSAGE_ALLOCATE_BUFFER 0x0100u
#define FORMAT_MESSAGE_IGNORE_INSERTS 0x0200u
#define FORMAT_MESSAGE_FROM_SYSTEM 0x1000u
#define LOAD_WITH_ALTERED_SEARCH_PATH 0x0008u
#define LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR 0x0100u
#define LOAD_LIBRARY_SEARCH_APPLICATION_DIR 0x0200u
#define LOAD_LIBRARY_SEARCH_USER_DIRS 0x0400u
#define LOAD_LIBRARY_SEARCH_SYSTEM32 0x0800u
#define LOAD_LIBRARY_SEARCH_DEFAULT_DIRS 0x1000u

DWORD GetLastError(void);
void SetLastError(DWORD code);
DWORD FormatMessageA(DWORD flags, LPCVOID source, DWORD message, DWORD language, LPSTR buffer, DWORD size, void *arguments);
DWORD FormatMessageW(DWORD flags, LPCVOID source, DWORD message, DWORD language, LPWSTR buffer, DWORD size, void *arguments);
HLOCAL LocalFree(HLOCAL memory);

HMODULE LoadLibraryA(LPCSTR name);
HMODULE LoadLibraryW(LPCWSTR name);
HMODULE LoadLibraryExA(LPCSTR name, HANDLE file, DWORD flags);
HMODULE LoadLibraryExW(LPCWSTR name, HANDLE file, DWORD flags);
BOOL FreeLibrary(HMODULE module);
FARPROC GetProcAddress(HMODULE module, LPCSTR name);
DWORD GetModuleFileNameA(HMODULE module, LPSTR name, DWORD size);
DWORD GetModuleFileNameW(HMODULE module, LPWSTR name, DWORD size);
HMODULE GetModuleHandleA(LPCSTR name);
HMODULE GetModuleHandleW(LPCWSTR name);

HANDLE GetStdHandle(DWORD stream);
BOOL ReadFile(HANDLE file, LPVOID buffer, DWORD size, LPDWORD count, void *overlapped);
BOOL WriteFile(HANDLE file, LPCVOID buffer, DWORD size, LPDWORD count, void *overlapped);
BOOL CloseHandle(HANDLE object);
int MultiByteToWideChar(UINT page, DWORD flags, LPCSTR text, int size, LPWSTR wide, int count);
int WideCharToMultiByte(UINT page, DWORD flags, LPCWSTR wide, int count, LPSTR text, int size, LPCSTR unknown, BOOL *used);

HANDLE GetCurrentProcess(void);
DWORD GetCurrentProcessId(void);
DWORD GetCurrentThreadId(void);
void ExitProcess(UINT status);
void Sleep(DWORD milliseconds);
DWORD WaitForSingleObject(HANDLE object, DWORD milliseconds);
void OutputDebugStringA(LPCSTR text);

#define CP_ACP 0
#define CP_UTF8 65001
#define FormatMessage FormatMessageA
#define LoadLibrary LoadLibraryA
#define LoadLibraryEx LoadLibraryExA
#define GetModuleFileName GetModuleFileNameA
#define GetModuleHandle GetModuleHandleA

#endif
