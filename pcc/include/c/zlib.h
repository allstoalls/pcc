#ifndef PCC_ZLIB_H
#define PCC_ZLIB_H
#include <stddef.h>

/* zlib stream ABI, shared with pcc/stdlib/zlib.py on LP64 targets. */
typedef unsigned char Byte;
typedef Byte Bytef;
typedef unsigned int uInt;
typedef unsigned long uLong;
typedef void *voidpf;
typedef voidpf (*alloc_func)(voidpf, uInt, uInt);
typedef void (*free_func)(voidpf, voidpf);
struct internal_state;
typedef struct z_stream_s {
    Bytef *next_in;
    uInt avail_in;
    uLong total_in;
    Bytef *next_out;
    uInt avail_out;
    uLong total_out;
    char *msg;
    struct internal_state *state;
    alloc_func zalloc;
    free_func zfree;
    voidpf opaque;
    int data_type;
    uLong adler, reserved;
} z_stream;
typedef z_stream *z_streamp;

#define ZLIB_VERSION "1.2.12"
#define Z_NULL 0
#define Z_NO_FLUSH 0
#define Z_SYNC_FLUSH 2
#define Z_FULL_FLUSH 3
#define Z_FINISH 4
#define Z_OK 0
#define Z_STREAM_END 1
#define Z_NEED_DICT 2
#define Z_ERRNO (-1)
#define Z_STREAM_ERROR (-2)
#define Z_DATA_ERROR (-3)
#define Z_MEM_ERROR (-4)
#define Z_BUF_ERROR (-5)
#define Z_VERSION_ERROR (-6)
#define Z_NO_COMPRESSION 0
#define Z_BEST_SPEED 1
#define Z_BEST_COMPRESSION 9
#define Z_DEFAULT_COMPRESSION (-1)
#define Z_DEFLATED 8
#define Z_DEFAULT_STRATEGY 0
#define Z_FILTERED 1
#define Z_HUFFMAN_ONLY 2
#define Z_RLE 3
#define Z_FIXED 4

const char *zlibVersion(void);
int deflateInit_(z_streamp, int, const char *, int);
int deflateInit2_(z_streamp, int, int, int, int, int, const char *, int);
int deflateSetDictionary(z_streamp, const Bytef *, uInt);
int deflate(z_streamp, int);
int deflateEnd(z_streamp);
int inflateInit_(z_streamp, const char *, int);
int inflateInit2_(z_streamp, int, const char *, int);
int inflateSetDictionary(z_streamp, const Bytef *, uInt);
int inflate(z_streamp, int);
int inflateEnd(z_streamp);
#define deflateInit(s, level) deflateInit_((s), (level), ZLIB_VERSION, sizeof(z_stream))
#define deflateInit2(s, level, method, window, mem, strategy) \
    deflateInit2_((s), (level), (method), (window), (mem), (strategy), ZLIB_VERSION, sizeof(z_stream))
#define inflateInit(s) inflateInit_((s), ZLIB_VERSION, sizeof(z_stream))
#define inflateInit2(s, window) inflateInit2_((s), (window), ZLIB_VERSION, sizeof(z_stream))
#endif
