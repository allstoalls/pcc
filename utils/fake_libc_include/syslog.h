#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__APPLE__) || defined(__linux__)
#define LOG_EMERG 0
#define LOG_ALERT 1
#define LOG_CRIT 2
#define LOG_ERR 3
#define LOG_WARNING 4
#define LOG_NOTICE 5
#define LOG_INFO 6
#define LOG_DEBUG 7
#define LOG_DAEMON (3 << 3)
#define LOG_PID 1
#define LOG_CONS 2
#define LOG_NDELAY 8
void openlog(const char *, int, int);
void syslog(int, const char *, ...);
void closelog(void);
#endif
