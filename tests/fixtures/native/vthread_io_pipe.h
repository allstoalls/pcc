#ifndef PCC_TEST_VTHREAD_IO_PIPE_H
#define PCC_TEST_VTHREAD_IO_PIPE_H

#include <stdint.h>

#ifdef _WIN32
/* The Windows scheduler polls PCC descriptor IDs, not CRT fds or raw
 * Win32 HANDLEs. Create the pipe in the same registry used by poll_fd. */
extern int64_t pcc_win_open_pipe(int32_t *ends);
extern int64_t pcc_platform_write(int64_t fd, const void *buffer, int64_t size);
extern int64_t pcc_platform_close(int64_t fd);
extern int64_t pcc_platform_sleep_ns(int64_t delay_ns);
#define FIXTURE_POLLIN 1
#define fixture_pipe(ends) pcc_win_open_pipe(ends)
#define fixture_write(fd, buf, size) pcc_platform_write(fd, buf, size)
#define fixture_close(fd) pcc_platform_close(fd)
#define fixture_pause() pcc_platform_sleep_ns(1000000)
#define fixture_allow_descriptors(count) 0
#else
#include <poll.h>
#include <sys/resource.h>
#include <unistd.h>
#define FIXTURE_POLLIN POLLIN
#define fixture_pipe(ends) pipe(ends)
#define fixture_write(fd, buf, size) write(fd, buf, size)
#define fixture_close(fd) close(fd)
#define fixture_pause() poll(NULL, 0, 1)

/* Let this process hold `count` descriptors: a login shell may allow 256. */
static inline int fixture_allow_descriptors(rlim_t count) {
    struct rlimit files;
    if (getrlimit(RLIMIT_NOFILE, &files)) return -1;
    if (files.rlim_cur >= count) return 0;
    files.rlim_cur = count;
    return setrlimit(RLIMIT_NOFILE, &files);
}
#endif

#endif
