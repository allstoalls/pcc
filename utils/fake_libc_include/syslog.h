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
#if defined(__linux__)
#define LOG_KERN (0 << 3)
#define LOG_USER (1 << 3)
#define LOG_MAIL (2 << 3)
#define LOG_AUTH (4 << 3)
#define LOG_SYSLOG (5 << 3)
#define LOG_CRON (9 << 3)
#define LOG_LOCAL0 (16 << 3)
#define LOG_LOCAL7 (23 << 3)
#define LOG_ODELAY 4
#define LOG_NOWAIT 16
#define LOG_PERROR 32
#endif
void openlog(const char *, int, int);
void syslog(int, const char *, ...);
void closelog(void);
#endif
