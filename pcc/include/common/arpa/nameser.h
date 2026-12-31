/* <arpa/nameser.h>: the numbers of DNS messages. The functions of the resolver library that parse them are not declared. */
#ifndef _PCC_ARPA_NAMESER_H
#define _PCC_ARPA_NAMESER_H
#include <sys/types.h>
#define NS_PACKETSZ 512
#define NS_MAXDNAME 1025
#define NS_MAXMSG 65535
#define NS_MAXCDNAME 255
#define NS_MAXLABEL 63
#define NS_HFIXEDSZ 12
#define NS_QFIXEDSZ 4
#define NS_RRFIXEDSZ 10
#define NS_INT32SZ 4
#define NS_INT16SZ 2
#define NS_INADDRSZ 4
#define NS_IN6ADDRSZ 16
#define NS_CMPRSFLGS 0xc0
#define NS_DEFAULTPORT 53
#define NS_INT8SZ 1
typedef enum __ns_sect {
    ns_s_qd = 0, ns_s_zn = 0, ns_s_an = 1, ns_s_pr = 1, ns_s_ns = 2, ns_s_ud = 2, ns_s_ar = 3, ns_s_max = 4
} ns_sect;
typedef enum __ns_flag {
    ns_f_qr = 0, ns_f_opcode = 1, ns_f_aa = 2, ns_f_tc = 3, ns_f_rd = 4, ns_f_ra = 5, ns_f_z = 6, ns_f_ad = 7,
    ns_f_cd = 8, ns_f_rcode = 9, ns_f_max = 10
} ns_flag;
typedef enum __ns_opcode {
    ns_o_query = 0, ns_o_iquery = 1, ns_o_status = 2, ns_o_notify = 4, ns_o_update = 5, ns_o_max = 6
} ns_opcode;
typedef enum __ns_rcode {
    ns_r_noerror = 0, ns_r_formerr = 1, ns_r_servfail = 2, ns_r_nxdomain = 3, ns_r_notimpl = 4,
    ns_r_refused = 5, ns_r_yxdomain = 6, ns_r_yxrrset = 7, ns_r_nxrrset = 8, ns_r_notauth = 9,
    ns_r_notzone = 10, ns_r_max = 11, ns_r_badvers = 16, ns_r_badsig = 16, ns_r_badkey = 17,
    ns_r_badtime = 18
} ns_rcode;
typedef enum __ns_type {
    ns_t_invalid = 0, ns_t_a = 1, ns_t_ns = 2, ns_t_md = 3, ns_t_mf = 4, ns_t_cname = 5, ns_t_soa = 6,
    ns_t_mb = 7, ns_t_mg = 8, ns_t_mr = 9, ns_t_null = 10, ns_t_wks = 11, ns_t_ptr = 12, ns_t_hinfo = 13,
    ns_t_minfo = 14, ns_t_mx = 15, ns_t_txt = 16, ns_t_rp = 17, ns_t_afsdb = 18, ns_t_x25 = 19,
    ns_t_isdn = 20, ns_t_rt = 21, ns_t_nsap = 22, ns_t_nsap_ptr = 23, ns_t_sig = 24, ns_t_key = 25,
    ns_t_px = 26, ns_t_gpos = 27, ns_t_aaaa = 28, ns_t_loc = 29, ns_t_nxt = 30, ns_t_eid = 31,
    ns_t_nimloc = 32, ns_t_srv = 33, ns_t_atma = 34, ns_t_naptr = 35, ns_t_kx = 36, ns_t_cert = 37,
    ns_t_a6 = 38, ns_t_dname = 39, ns_t_sink = 40, ns_t_opt = 41, ns_t_apl = 42, ns_t_tkey = 249,
    ns_t_tsig = 250, ns_t_ixfr = 251, ns_t_axfr = 252, ns_t_mailb = 253, ns_t_maila = 254, ns_t_any = 255,
    ns_t_max = 65536
} ns_type;
typedef enum __ns_class {
    ns_c_invalid = 0, ns_c_in = 1, ns_c_2 = 2, ns_c_chaos = 3, ns_c_hs = 4, ns_c_none = 254, ns_c_any = 255,
    ns_c_max = 65536
} ns_class;
/* A number in network byte order at `cp`, which moves past it. */
#define NS_GET16(s, cp) \
    do { \
        const unsigned char *__pcc_from = (cp); \
        (s) = __pcc_from[0] << 8 | __pcc_from[1]; \
        (cp) += NS_INT16SZ; \
    } while (0)
#define NS_GET32(l, cp) \
    do { \
        const unsigned char *__pcc_from = (cp); \
        (l) = (unsigned int)__pcc_from[0] << 24 | __pcc_from[1] << 16 | __pcc_from[2] << 8 | __pcc_from[3]; \
        (cp) += NS_INT32SZ; \
    } while (0)
#define NS_PUT16(s, cp) \
    do { \
        unsigned int __pcc_value = (s); \
        *(cp)++ = (unsigned char)(__pcc_value >> 8); \
        *(cp)++ = (unsigned char)__pcc_value; \
    } while (0)
#define NS_PUT32(l, cp) \
    do { \
        unsigned int __pcc_value = (l); \
        *(cp)++ = (unsigned char)(__pcc_value >> 24); \
        *(cp)++ = (unsigned char)(__pcc_value >> 16); \
        *(cp)++ = (unsigned char)(__pcc_value >> 8); \
        *(cp)++ = (unsigned char)__pcc_value; \
    } while (0)
/* macOS leaves the older names out unless they are asked for. */
#if !defined(__APPLE__) || defined(BIND_8_COMPAT)
#include <arpa/nameser_compat.h>
#endif
#endif
