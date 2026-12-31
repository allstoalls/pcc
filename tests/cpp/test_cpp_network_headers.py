"""Network and system headers for macOS and Linux: sockets, addresses, names, polling, limits, <Availability.h>.

The numbers and layouts are those of the macOS SDK and of glibc 2.36. The functions are those of the C library.
"""
import inspect
import re
import sys

import pytest

from pcc.backend import macho_exec
from pcc.backend.darwin_c_library import DARWIN_C_LIBRARY
from pcc.backend.darwin_platform_abi import DARWIN_SYSTEM_ABI
from pcc.frontends.cpp import CppDiagnostic, CppParser
from pcc.frontends.cpp.driver import preprocess_cpp
from tests.cpp.darwin_execution import (
    RECORDER, REFERENCE_UNAVAILABLE, UNAVAILABLE, reference_rejects, run_owned_cpp, run_reference_cpp,
)
from tests.cpp.owned_execution import TRAPPING_LIBRARY, compile_host_cpp
from tests.cpp.test_cpp_owned_execution import owned_only

DARWIN = 'arm64-apple-darwin'
LINUX = ('x86_64-unknown-linux-gnu', 'aarch64-unknown-linux-gnu')
# expression = value on macOS arm64, value on 64-bit Linux; "-" where the platform has no such name.
FACTS = """
UIO_MAXIOV = - 1024; AF_UNSPEC = 0 0; AF_UNIX = 1 1; AF_LOCAL = 1 1; AF_INET = 2 2; PF_UNSPEC = 0 0; PF_UNIX = 1 1;
PF_LOCAL = 1 1; PF_INET = 2 2; PF_INET6 = 30 10; SOCK_STREAM = 1 1; SOCK_DGRAM = 2 2; SOCK_RAW = 3 3;
SOCK_SEQPACKET = 5 5; MSG_OOB = 1 1; MSG_PEEK = 2 2; MSG_DONTROUTE = 4 4; SCM_RIGHTS = 1 1; SHUT_RD = 0 0;
SHUT_WR = 1 1; SHUT_RDWR = 2 2; AF_INET6 = 30 10; SOL_SOCKET = 65535 1; SO_DEBUG = 1 1; SO_ACCEPTCONN = 2 30;
SO_REUSEADDR = 4 2; SO_KEEPALIVE = 8 9; SO_DONTROUTE = 16 5; SO_BROADCAST = 32 6; SO_LINGER = 128 13;
SO_OOBINLINE = 256 10; SO_REUSEPORT = 512 15; SO_TIMESTAMP = 1024 29; SO_SNDBUF = 4097 7; SO_RCVBUF = 4098 8;
SO_SNDLOWAT = 4099 19; SO_RCVLOWAT = 4100 18; SO_SNDTIMEO = 4101 21; SO_RCVTIMEO = 4102 20; SO_ERROR = 4103 4;
SO_TYPE = 4104 3; SO_NREAD = 4128 -; SO_NOSIGPIPE = 4130 -; SO_NWRITE = 4132 -; SO_LINGER_SEC = 4224 -;
SOMAXCONN = 128 4096; MSG_EOR = 8 128; MSG_TRUNC = 16 32; MSG_CTRUNC = 32 8; MSG_WAITALL = 64 256;
MSG_DONTWAIT = 128 64; MSG_NOSIGNAL = 524288 16384; SOCK_NONBLOCK = - 2048; SOCK_CLOEXEC = - 524288;
SO_PEERCRED = - 17; SO_TIMESTAMPING = - 37; SO_PROTOCOL = - 38; SO_DOMAIN = - 39; SO_ZEROCOPY = - 60;
SCM_TIMESTAMPING = - 37; MSG_ERRQUEUE = - 8192; MSG_MORE = - 32768; MSG_ZEROCOPY = - 67108864;
MSG_CMSG_CLOEXEC = - 1073741824; IPPROTO_IP = 0 0; IPPROTO_ICMP = 1 1; IPPROTO_TCP = 6 6; IPPROTO_UDP = 17 17;
IPPROTO_IPV6 = 41 41; IPPROTO_ICMPV6 = 58 58; IPPROTO_RAW = 255 255; IPPORT_RESERVED = 1024 1024;
INET_ADDRSTRLEN = 16 16; INET6_ADDRSTRLEN = 46 46; INADDR_ANY = 0 0; INADDR_LOOPBACK = 2130706433 2130706433;
INADDR_BROADCAST = 4294967295 4294967295; INADDR_NONE = 4294967295 4294967295; IP_TOS = 3 1; IP_TTL = 4 2;
IP_MULTICAST_IF = 9 32; IP_MULTICAST_TTL = 10 33; IP_MULTICAST_LOOP = 11 34; IP_ADD_MEMBERSHIP = 12 35;
IP_DROP_MEMBERSHIP = 13 36; IP_PKTINFO = 26 8; IPV6_UNICAST_HOPS = 4 16; IPV6_MULTICAST_IF = 9 17;
IPV6_MULTICAST_HOPS = 10 18; IPV6_MULTICAST_LOOP = 11 19; IPV6_JOIN_GROUP = 12 20; IPV6_LEAVE_GROUP = 13 21;
IPV6_V6ONLY = 27 26; IPV6_TCLASS = 36 67; IP_RECVERR = - 11; IPV6_RECVERR = - 25; IPV6_RECVPKTINFO = - 49;
IPV6_PKTINFO = - 50; TCP_NODELAY = 1 1; TCP_MAXSEG = 2 2; TCP_NOPUSH = 4 -; TCP_KEEPALIVE = 16 -;
TCP_CONNECTIONTIMEOUT = 32 -; TCP_KEEPINTVL = 257 5; TCP_KEEPCNT = 258 6; TCP_FASTOPEN = 261 23;
TCP_NOTSENT_LOWAT = 513 25; TCP_CORK = - 3; TCP_KEEPIDLE = - 4; TCP_DEFER_ACCEPT = - 9; TCP_INFO = - 11;
TCP_QUICKACK = - 12; TCP_CONGESTION = - 13; TCP_USER_TIMEOUT = - 18; AI_PASSIVE = 1 1; AI_CANONNAME = 2 2;
AI_NUMERICHOST = 4 4; NI_MAXHOST = 1025 1025; NI_MAXSERV = 32 32; HOST_NOT_FOUND = 1 1; TRY_AGAIN = 2 2;
NO_RECOVERY = 3 3; NO_DATA = 4 4; NO_ADDRESS = 4 4; AI_NUMERICSERV = 4096 1024; AI_ALL = 256 16;
AI_V4MAPPED = 2048 8; AI_ADDRCONFIG = 1024 32; NI_NOFQDN = 1 4; NI_NUMERICHOST = 2 1; NI_NAMEREQD = 4 8;
NI_NUMERICSERV = 8 2; NI_DGRAM = 16 16; EAI_AGAIN = 2 -3; EAI_BADFLAGS = 3 -1; EAI_FAIL = 4 -4; EAI_FAMILY = 5 -6;
EAI_MEMORY = 6 -10; EAI_NODATA = 7 -5; EAI_NONAME = 8 -2; EAI_SERVICE = 9 -8; EAI_SOCKTYPE = 10 -7;
EAI_SYSTEM = 11 -11; EAI_OVERFLOW = 14 -12; POLLIN = 1 1; POLLPRI = 2 2; POLLOUT = 4 4; POLLERR = 8 8;
POLLHUP = 16 16; POLLNVAL = 32 32; POLLRDNORM = 64 64; POLLRDBAND = 128 128; POLLWRNORM = 4 256;
POLLWRBAND = 256 512; POLLRDHUP = - 8192; IF_NAMESIZE = 16 16; IFNAMSIZ = 16 16; IFF_UP = 1 1; IFF_BROADCAST = 2 2;
IFF_LOOPBACK = 8 8; IFF_POINTOPOINT = 16 16; IFF_RUNNING = 64 64; IFF_MULTICAST = 32768 4096;
FIOCLEX = 536897025 21585; FIONCLEX = 536897026 21584; FIONREAD = 1074030207 21531; FIONBIO = 2147772030 21537;
FIOASYNC = 2147772029 21586; TIOCGWINSZ = 1074295912 21523; TIOCSWINSZ = 2148037735 21524; RLIMIT_CPU = 0 0;
RLIMIT_FSIZE = 1 1; RLIMIT_DATA = 2 2; RLIMIT_STACK = 3 3; RLIMIT_CORE = 4 4; RUSAGE_SELF = 0 0;
RUSAGE_CHILDREN = -1 -1; PRIO_PROCESS = 0 0; PRIO_PGRP = 1 1; PRIO_USER = 2 2; RLIMIT_AS = 5 9; RLIMIT_RSS = 5 5;
RLIMIT_MEMLOCK = 6 8; RLIMIT_NPROC = 7 6; RLIMIT_NOFILE = 8 7; RLIM_INFINITY = 9223372036854775807 -1;
RUSAGE_THREAD = - 1; GRND_NONBLOCK = - 1; GRND_RANDOM = - 2; sizeof(struct sockaddr) = 16 16;
sizeof(struct sockaddr_storage) = 128 128; sizeof(struct sockaddr_un) = 106 110;
sizeof(struct sockaddr_in) = 16 16; sizeof(struct sockaddr_in6) = 28 28; sizeof(struct in_addr) = 4 4;
sizeof(struct in6_addr) = 16 16; sizeof(struct ip_mreq) = 8 8; sizeof(struct ipv6_mreq) = 20 20;
sizeof(struct in_pktinfo) = 12 12; sizeof(struct iovec) = 16 16; sizeof(struct msghdr) = 48 56;
sizeof(struct cmsghdr) = 12 16; sizeof(struct linger) = 8 8; sizeof(struct addrinfo) = 48 48;
sizeof(struct hostent) = 32 32; sizeof(struct servent) = 32 32; sizeof(struct pollfd) = 8 8;
sizeof(struct if_nameindex) = 16 16; sizeof(struct ifaddrs) = 56 56; sizeof(struct winsize) = 8 8;
sizeof(struct rlimit) = 16 16; sizeof(struct rusage) = 144 144; sizeof(struct utsname) = 1280 390;
sizeof(nfds_t) = 4 8; sizeof(rlim_t) = 8 8; sizeof(sem_t) = 4 32; sizeof(sa_family_t) = 1 2;
sizeof(socklen_t) = 4 4; alignof(sem_t) = 4 8; offsetof(struct sockaddr, sa_family) = 1 0;
offsetof(struct sockaddr, sa_data) = 2 2; offsetof(struct sockaddr_storage, ss_family) = 1 0;
offsetof(struct sockaddr_un, sun_family) = 1 0; offsetof(struct sockaddr_un, sun_path) = 2 2;
offsetof(struct sockaddr_in, sin_family) = 1 0; offsetof(struct sockaddr_in, sin_port) = 2 2;
offsetof(struct sockaddr_in, sin_addr) = 4 4; offsetof(struct sockaddr_in, sin_zero) = 8 8;
offsetof(struct sockaddr_in6, sin6_family) = 1 0; offsetof(struct sockaddr_in6, sin6_port) = 2 2;
offsetof(struct sockaddr_in6, sin6_flowinfo) = 4 4; offsetof(struct sockaddr_in6, sin6_addr) = 8 8;
offsetof(struct sockaddr_in6, sin6_scope_id) = 24 24; offsetof(struct ipv6_mreq, ipv6mr_interface) = 16 16;
offsetof(struct in_pktinfo, ipi_spec_dst) = 4 4; offsetof(struct in_pktinfo, ipi_addr) = 8 8;
offsetof(struct iovec, iov_len) = 8 8; offsetof(struct msghdr, msg_name) = 0 0;
offsetof(struct msghdr, msg_namelen) = 8 8; offsetof(struct msghdr, msg_iov) = 16 16;
offsetof(struct msghdr, msg_iovlen) = 24 24; offsetof(struct msghdr, msg_control) = 32 32;
offsetof(struct msghdr, msg_controllen) = 40 40; offsetof(struct msghdr, msg_flags) = 44 48;
offsetof(struct cmsghdr, cmsg_len) = 0 0; offsetof(struct cmsghdr, cmsg_level) = 4 8;
offsetof(struct cmsghdr, cmsg_type) = 8 12; offsetof(struct linger, l_linger) = 4 4;
offsetof(struct addrinfo, ai_socktype) = 8 8; offsetof(struct addrinfo, ai_protocol) = 12 12;
offsetof(struct addrinfo, ai_addrlen) = 16 16; offsetof(struct addrinfo, ai_canonname) = 24 32;
offsetof(struct addrinfo, ai_addr) = 32 24; offsetof(struct addrinfo, ai_next) = 40 40;
offsetof(struct hostent, h_aliases) = 8 8; offsetof(struct hostent, h_addrtype) = 16 16;
offsetof(struct hostent, h_length) = 20 20; offsetof(struct hostent, h_addr_list) = 24 24;
offsetof(struct servent, s_aliases) = 8 8; offsetof(struct servent, s_port) = 16 16;
offsetof(struct servent, s_proto) = 24 24; offsetof(struct pollfd, events) = 4 4;
offsetof(struct pollfd, revents) = 6 6; offsetof(struct if_nameindex, if_name) = 8 8;
offsetof(struct ifaddrs, ifa_name) = 8 8; offsetof(struct ifaddrs, ifa_flags) = 16 16;
offsetof(struct ifaddrs, ifa_addr) = 24 24; offsetof(struct ifaddrs, ifa_netmask) = 32 32;
offsetof(struct ifaddrs, ifa_dstaddr) = 40 40; offsetof(struct ifaddrs, ifa_data) = 48 48;
offsetof(struct winsize, ws_col) = 2 2; offsetof(struct winsize, ws_ypixel) = 6 6;
offsetof(struct rlimit, rlim_max) = 8 8; offsetof(struct rusage, ru_stime) = 16 16;
offsetof(struct rusage, ru_maxrss) = 32 32; offsetof(struct rusage, ru_nivcsw) = 136 136;
offsetof(struct utsname, nodename) = 256 65; offsetof(struct utsname, machine) = 1024 260;
sizeof(msghdr::msg_iovlen) = 4 8; sizeof(msghdr::msg_controllen) = 4 8; sizeof(cmsghdr::cmsg_len) = 4 8;
CMSG_LEN(4) = 16 20; CMSG_SPACE(4) = 16 24; CMSG_SPACE(9) = 24 32;
O_CREAT = 512 64; O_EXCL = 2048 128; O_TRUNC = 1024 512; O_APPEND = 8 1024; O_NONBLOCK = 4 2048;
O_CLOEXEC = 16777216 524288; F_GETOWN = 5 9; F_GETLK = 7 5; F_RDLCK = 1 0; F_WRLCK = 3 1; F_UNLCK = 2 2;
AT_FDCWD = -2 -100; AT_SYMLINK_NOFOLLOW = 32 256; AT_REMOVEDIR = 128 512; LOCK_EX = 2 2; PATH_MAX = 1024 4096;
NAME_MAX = 255 255; PIPE_BUF = 512 4096; IOV_MAX = 1024 1024; MAP_ANON = 4096 32; MAP_NORESERVE = 64 16384;
MADV_FREE = 5 8; MS_SYNC = 16 4; WUNTRACED = 2 2; WCONTINUED = 16 8; _SC_PAGESIZE = 29 30;
_SC_NPROCESSORS_ONLN = 58 84; ITIMER_PROF = 2 2; DT_REG = 8 8; RTLD_GLOBAL = 8 256; ENOTEMPTY = 66 39;
ECONNRESET = 54 104; ETIMEDOUT = 60 110; EPROCLIM = 67 -; EUCLEAN = - 117; sizeof(struct stat) = 144 -;
sizeof(struct flock) = 24 32; sizeof(struct timeval) = 16 16; sizeof(struct itimerval) = 32 32;
sizeof(struct dirent) = 1048 280; sizeof(Dl_info) = 32 32; offsetof(struct flock, l_type) = 20 0;
offsetof(struct dirent, d_type) = 20 18; offsetof(struct dirent, d_name) = 21 19;
NS_PACKETSZ = 512 512; NS_MAXDNAME = 1025 1025; NS_MAXMSG = 65535 65535; NS_MAXCDNAME = 255 255;
NS_MAXLABEL = 63 63; NS_HFIXEDSZ = 12 12; NS_QFIXEDSZ = 4 4; NS_RRFIXEDSZ = 10 10; NS_INT32SZ = 4 4;
NS_INT16SZ = 2 2; NS_INADDRSZ = 4 4; NS_IN6ADDRSZ = 16 16; NS_CMPRSFLGS = 192 192; NS_DEFAULTPORT = 53 53;
ns_s_qd = 0 0; ns_s_zn = 0 0; ns_s_an = 1 1; ns_s_pr = 1 1; ns_s_ns = 2 2; ns_s_ud = 2 2; ns_s_ar = 3 3;
ns_s_max = 4 4; ns_f_qr = 0 0; ns_f_opcode = 1 1; ns_f_aa = 2 2; ns_f_tc = 3 3; ns_f_rd = 4 4; ns_f_ra = 5 5;
ns_f_z = 6 6; ns_f_ad = 7 7; ns_f_cd = 8 8; ns_f_rcode = 9 9; ns_f_max = 10 10; ns_o_query = 0 0;
ns_o_iquery = 1 1; ns_o_status = 2 2; ns_o_notify = 4 4; ns_o_update = 5 5; ns_o_max = 6 6; ns_r_noerror = 0 0;
ns_r_formerr = 1 1; ns_r_servfail = 2 2; ns_r_nxdomain = 3 3; ns_r_notimpl = 4 4; ns_r_refused = 5 5;
ns_r_yxdomain = 6 6; ns_r_yxrrset = 7 7; ns_r_nxrrset = 8 8; ns_r_notauth = 9 9; ns_r_notzone = 10 10;
ns_r_max = 11 11; ns_r_badvers = 16 16; ns_r_badsig = 16 16; ns_r_badkey = 17 17; ns_r_badtime = 18 18;
ns_t_invalid = 0 0; ns_t_a = 1 1; ns_t_ns = 2 2; ns_t_md = 3 3; ns_t_mf = 4 4; ns_t_cname = 5 5; ns_t_soa = 6 6;
ns_t_mb = 7 7; ns_t_mg = 8 8; ns_t_mr = 9 9; ns_t_null = 10 10; ns_t_wks = 11 11; ns_t_ptr = 12 12;
ns_t_hinfo = 13 13; ns_t_minfo = 14 14; ns_t_mx = 15 15; ns_t_txt = 16 16; ns_t_rp = 17 17; ns_t_afsdb = 18 18;
ns_t_x25 = 19 19; ns_t_isdn = 20 20; ns_t_rt = 21 21; ns_t_nsap = 22 22; ns_t_nsap_ptr = 23 23; ns_t_sig = 24 24;
ns_t_key = 25 25; ns_t_px = 26 26; ns_t_gpos = 27 27; ns_t_aaaa = 28 28; ns_t_loc = 29 29; ns_t_nxt = 30 30;
ns_t_eid = 31 31; ns_t_nimloc = 32 32; ns_t_srv = 33 33; ns_t_atma = 34 34; ns_t_naptr = 35 35; ns_t_kx = 36 36;
ns_t_cert = 37 37; ns_t_a6 = 38 38; ns_t_dname = 39 39; ns_t_sink = 40 40; ns_t_opt = 41 41; ns_t_apl = 42 42;
ns_t_tkey = 249 249; ns_t_tsig = 250 250; ns_t_ixfr = 251 251; ns_t_axfr = 252 252; ns_t_mailb = 253 253;
ns_t_maila = 254 254; ns_t_any = 255 255; ns_t_max = 65536 65536; ns_c_invalid = 0 0; ns_c_in = 1 1;
ns_c_2 = 2 2; ns_c_chaos = 3 3; ns_c_hs = 4 4; ns_c_none = 254 254; ns_c_any = 255 255; ns_c_max = 65536 65536;
QUERY = 0 0; IQUERY = 1 1; STATUS = 2 2; NS_NOTIFY_OP = 4 4; NS_UPDATE_OP = 5 5; NOERROR = 0 0; FORMERR = 1 1;
SERVFAIL = 2 2; NXDOMAIN = 3 3; REFUSED = 5 5; YXDOMAIN = 6 6; YXRRSET = 7 7; NXRRSET = 8 8; NOTAUTH = 9 9;
NOTZONE = 10 10; NOTIMP = 4 4; T_A = 1 1; T_NS = 2 2; T_MD = 3 3; T_MF = 4 4; T_CNAME = 5 5; T_SOA = 6 6;
T_MB = 7 7; T_MG = 8 8; T_MR = 9 9; T_NULL = 10 10; T_WKS = 11 11; T_PTR = 12 12; T_HINFO = 13 13;
T_MINFO = 14 14; T_MX = 15 15; T_TXT = 16 16; T_RP = 17 17; T_AFSDB = 18 18; T_X25 = 19 19; T_ISDN = 20 20;
T_RT = 21 21; T_NSAP = 22 22; T_NSAP_PTR = 23 23; T_SIG = 24 24; T_KEY = 25 25; T_AAAA = 28 28; T_SRV = 33 33;
T_NAPTR = 35 35; T_IXFR = 251 251; T_AXFR = 252 252; T_MAILB = 253 253; T_MAILA = 254 254; T_ANY = 255 255;
T_PX = 26 26; T_GPOS = 27 27; T_LOC = 29 29; T_NXT = 30 30; T_EID = 31 31; T_NIMLOC = 32 32; T_ATMA = 34 34;
T_OPT = 41 41; C_IN = 1 1; C_CHAOS = 3 3; C_HS = 4 4; C_NONE = 254 254; C_ANY = 255 255; INDIR_MASK = 192 192;
NAMESERVER_PORT = 53 53; sizeof(HEADER) = 12 12;
AF_LINK = 18 -; AF_PACKET = - 17; IP_ADD_SOURCE_MEMBERSHIP = 70 39; IP_DROP_SOURCE_MEMBERSHIP = 71 40;
IP_BLOCK_SOURCE = 72 38; IP_UNBLOCK_SOURCE = 73 37; MCAST_JOIN_GROUP = 80 42; MCAST_LEAVE_GROUP = 81 45;
MCAST_JOIN_SOURCE_GROUP = 82 46; MCAST_LEAVE_SOURCE_GROUP = 83 47; MCAST_BLOCK_SOURCE = 84 43;
MCAST_UNBLOCK_SOURCE = 85 44; sizeof(struct ip_mreq_source) = 12 12; offsetof(struct ip_mreq_source, imr_sourceaddr) = 4 8;
sizeof(struct group_req) = 132 136; offsetof(struct group_req, gr_group) = 4 8; sizeof(struct group_source_req) = 260 264;
offsetof(struct group_source_req, gsr_source) = 132 136; TIOCSCTTY = 536900705 21518; TIOCGPGRP = 1074033783 21519;
TIOCSPGRP = 2147775606 21520; TIOCNOTTY = 536900721 -; TIOCOUTQ = 1074033779 -; TIOCSTI = 2147578994 -;
TIOCPTYGNAME = 1082160211 -; _POSIX_VDISABLE = 255 0; F_ULOCK = 0 0; F_LOCK = 1 1; F_TLOCK = 2 2; F_TEST = 3 3;
_PC_LINK_MAX = 1 0; _PC_MAX_CANON = 2 -; _PC_MAX_INPUT = 3 -; _PC_NAME_MAX = 4 3; _PC_PATH_MAX = 5 4; _PC_PIPE_BUF = 6 5;
_PC_CHOWN_RESTRICTED = 7 -; _PC_NO_TRUNC = 8 -; _PC_VDISABLE = 9 -; _PC_CASE_SENSITIVE = 11 -; _PC_FILESIZEBITS = 18 -;
_PC_SYMLINK_MAX = 24 -; _CS_PATH = 1 -;
"""
FACT_HEADERS = ''.join(f'#include <{name}>\n' for name in (
    'stddef.h', 'sys/uio.h', 'sys/socket.h', 'sys/un.h', 'netinet/in.h', 'netinet/tcp.h', 'netdb.h', 'poll.h',
    'net/if.h', 'ifaddrs.h', 'sys/ioctl.h', 'sys/resource.h', 'sys/random.h', 'sys/utsname.h', 'semaphore.h',
    'arpa/inet.h', 'dirent.h', 'dlfcn.h', 'errno.h', 'fcntl.h', 'limits.h', 'strings.h', 'sys/file.h', 'sys/mman.h',
    'sys/stat.h', 'sys/time.h', 'sys/wait.h', 'unistd.h', 'arpa/nameser.h', 'arpa/nameser_compat.h'))
PROGRAMS = (
    ('loopback', 1428899955, r'''
#include <arpa/inet.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <unistd.h>
''' + RECORDER + r'''
int cpp_test_entry() {
  int server = socket(AF_INET, SOCK_STREAM, 0), on = 1, value = 0, error = -1;
  sockaddr_in here = {};
  here.sin_family = AF_INET;
  here.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
  socklen_t size = sizeof here;
  printf("%d ", setsockopt(server, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on));
  printf("%d %d\n", bind(server, (sockaddr *)&here, size), listen(server, 1));
  getsockname(server, (sockaddr *)&here, &size);
  char text[INET_ADDRSTRLEN];
  printf("%s %d %u\n", inet_ntop(AF_INET, &here.sin_addr, text, sizeof text), ntohs(here.sin_port) != 0, size);
  pollfd item = {server, POLLIN, 0};
  printf("%d\n", poll(&item, 1, 0));
  int client = socket(AF_INET, SOCK_STREAM, 0);
  printf("%d ", connect(client, (const sockaddr *)&here, sizeof here));
  printf("%d %d\n", poll(&item, 1, 5000), item.revents == POLLIN);
  sockaddr_storage from;
  size = sizeof from;
  int peer = accept(server, (sockaddr *)&from, &size);
  printf("%d %u %s\n", from.ss_family == AF_INET, size, inet_ntoa(((sockaddr_in *)&from)->sin_addr));
  setsockopt(client, IPPROTO_TCP, TCP_NODELAY, &on, sizeof on);
  size = sizeof value;
  getsockopt(client, IPPROTO_TCP, TCP_NODELAY, &value, &size);
  getsockopt(client, SOL_SOCKET, SO_ERROR, &error, &size);
  printf("%d %d\n", value != 0, error);
  char in[8] = {};
  printf("%ld ", (long)send(client, "hello", 5, 0));
  printf("%ld ", (long)recv(peer, in, 2, MSG_PEEK));
  printf("%ld %s ", (long)recv(peer, in, 5, MSG_WAITALL), in);
  printf("%d ", shutdown(client, SHUT_WR));
  printf("%ld\n", (long)recv(peer, in, sizeof in, 0));
  close(peer);
  close(client);
  close(server);
  return recorded();
}
'''),
    ('messages', 940568324, r'''
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/uio.h>
#include <sys/un.h>
#include <unistd.h>
''' + RECORDER + r'''
int cpp_test_entry() {
  int pair[2], ends[2], waiting = 0;
  printf("%d %d\n", socketpair(AF_UNIX, SOCK_STREAM, 0, pair), pipe(ends));
  char first[] = "ab", second[] = "cde", got[4] = {}, rest[4] = {};
  iovec out[2] = {{first, 2}, {second, 3}}, in[2] = {{got, 3}, {rest, 3}};
  printf("%ld ", (long)writev(pair[0], out, 2));
  printf("%d %d ", ioctl(pair[1], FIONREAD, &waiting), waiting);
  printf("%ld %s %s\n", (long)readv(pair[1], in, 2), got, rest);
  // The write end of the pipe travels to the other socket.
  alignas(cmsghdr) char control[CMSG_SPACE(sizeof(int))] = {};
  msghdr message = {};
  message.msg_iov = out;
  message.msg_iovlen = 1;
  message.msg_control = control;
  message.msg_controllen = sizeof control;
  cmsghdr *item = CMSG_FIRSTHDR(&message);
  item->cmsg_level = SOL_SOCKET;
  item->cmsg_type = SCM_RIGHTS;
  item->cmsg_len = CMSG_LEN(sizeof(int));
  memcpy(CMSG_DATA(item), &ends[1], sizeof(int));
  printf("%ld ", (long)sendmsg(pair[0], &message, 0));
  memset(control, 0, sizeof control);
  message.msg_iov = in;
  message.msg_controllen = sizeof control;
  printf("%ld ", (long)recvmsg(pair[1], &message, 0));
  int received = -1, items = 0;
  for (item = CMSG_FIRSTHDR(&message); item; item = CMSG_NXTHDR(&message, item), items++)
    if (item->cmsg_level == SOL_SOCKET && item->cmsg_type == SCM_RIGHTS)
      memcpy(&received, CMSG_DATA(item), sizeof received);
  close(ends[1]);
  char byte = 0;
  printf("%d %d %ld ", items, received >= 0 && received != ends[1], (long)write(received, "x", 1));
  printf("%ld %c\n", (long)read(ends[0], &byte, 1), byte);
  char folder[] = "/tmp/pcc_net_XXXXXX";
  mkdtemp(folder);
  sockaddr_un name = {};
  name.sun_family = AF_UNIX;
  strcpy(name.sun_path, folder);
  strcat(name.sun_path, "/s");
  int server = socket(AF_LOCAL, SOCK_STREAM, 0), client = socket(AF_LOCAL, SOCK_STREAM, 0);
  printf("%d ", bind(server, (sockaddr *)&name, sizeof name));
  printf("%d ", listen(server, 1));
  printf("%d ", connect(client, (sockaddr *)&name, sizeof name));
  sockaddr_un peer = {};
  socklen_t size = sizeof peer;
  getpeername(client, (sockaddr *)&peer, &size);
  printf("%d\n", strcmp(peer.sun_path, name.sun_path));
  unlink(name.sun_path);
  rmdir(folder);
  close(server);
  close(client);
  return recorded();
}
'''),
    ('names', 1914829645, r'''
#include <arpa/inet.h>
#include <ifaddrs.h>
#include <net/if.h>
#include <netdb.h>
#include <string.h>
#include <strings.h>
''' + RECORDER + r'''
int cpp_test_entry() {
  addrinfo hints = {}, *found = nullptr;
  hints.ai_family = AF_UNSPEC;
  hints.ai_socktype = SOCK_STREAM;
  hints.ai_flags = AI_NUMERICHOST | AI_NUMERICSERV | AI_PASSIVE;
  printf("%d ", getaddrinfo("192.0.2.7", "8080", &hints, &found));
  sockaddr_in *four = (sockaddr_in *)found->ai_addr;
  printf("%d %u %d %x\n", found->ai_family == AF_INET, found->ai_addrlen, ntohs(four->sin_port), ntohl(four->sin_addr.s_addr));
  char host[NI_MAXHOST], service[NI_MAXSERV];
  int failed = getnameinfo(found->ai_addr, found->ai_addrlen, host, sizeof host, service, sizeof service, NI_NUMERICHOST | NI_NUMERICSERV);
  printf("%d %s %s\n", failed, host, service);
  freeaddrinfo(found);
  failed = getaddrinfo("not a number", nullptr, &hints, &found);
  printf("%d %d\n", failed == EAI_NONAME, strlen(gai_strerror(failed)) > 0);
  in6_addr six, mapped, local;
  char text[INET6_ADDRSTRLEN];
  printf("%d %d %d ", inet_pton(AF_INET6, "::1", &six), inet_pton(AF_INET6, "::ffff:10.1.2.3", &mapped), inet_pton(AF_INET6, "fe80::2", &local));
  printf("%d\n", inet_pton(AF_INET6, "zz", &local));
  inet_pton(AF_INET6, "fe80::2", &local);
  printf("%d %d %d %d\n", IN6_IS_ADDR_LOOPBACK(&six), IN6_IS_ADDR_V4MAPPED(&mapped), IN6_IS_ADDR_LINKLOCAL(&local), IN6_IS_ADDR_V4MAPPED(&six));
  printf("%d %d %d\n", memcmp(&six, &in6addr_loopback, sizeof six), IN6_IS_ADDR_UNSPECIFIED(&in6addr_any), IN6_IS_ADDR_MULTICAST(&six));
  printf("%s %d\n", inet_ntop(AF_INET6, &mapped, text, sizeof text), mapped.s6_addr[15]);
  ifaddrs *all = nullptr;
  int loopback = 0;
  printf("%d ", getifaddrs(&all));
  for (ifaddrs *a = all; a; a = a->ifa_next)
    if (a->ifa_addr && a->ifa_addr->sa_family == AF_INET && (a->ifa_flags & IFF_LOOPBACK)
        && ((sockaddr_in *)a->ifa_addr)->sin_addr.s_addr == htonl(INADDR_LOOPBACK)) {
      char name[IF_NAMESIZE] = {};
      unsigned int index = if_nametoindex(a->ifa_name);
      loopback = index > 0 && if_indextoname(index, name) && strcmp(name, a->ifa_name) == 0;
    }
  freeifaddrs(all);
  printf("%d %d %d\n", loopback, strcasecmp("Host", "hOST"), strncasecmp("abX", "ABy", 2));
  return recorded();
}
'''),
    ('address-classes', 1830635284, r'''
#include <arpa/inet.h>
#include <netinet/in.h>
''' + RECORDER + r'''
int cpp_test_entry() {
  static const char *texts[] = {"::", "::1", "::2", "::10.0.0.1", "::ffff:10.0.0.1", "fe80::1", "febf::1", "fec0::1",
                                "feff::1", "2001:db8::1", "ff01::1", "ff02::1", "ff05::1", "ff08::1", "ff0e::1",
                                "ff12::1", "ff32::1", "ff0f::1", "::1:0:0"};
  for (const char *text : texts) {
    in6_addr address;
    printf("%d:", inet_pton(AF_INET6, text, &address));
    const in6_addr *a = &address;
    printf("%d%d%d%d%d%d%d", !!IN6_IS_ADDR_UNSPECIFIED(a), !!IN6_IS_ADDR_LOOPBACK(a), !!IN6_IS_ADDR_V4MAPPED(a),
           !!IN6_IS_ADDR_V4COMPAT(a), !!IN6_IS_ADDR_LINKLOCAL(a), !!IN6_IS_ADDR_SITELOCAL(a), !!IN6_IS_ADDR_MULTICAST(a));
    bool local = IN6_IS_ADDR_MC_LINKLOCAL(a);
#ifdef __linux__  // macOS does not count the unicast-based ff32::/16.
    if (a->s6_addr[1] == 0x32) local = false;
#endif
    printf("%d%d%d%d%d ", !!IN6_IS_ADDR_MC_NODELOCAL(a), local, !!IN6_IS_ADDR_MC_SITELOCAL(a),
           !!IN6_IS_ADDR_MC_ORGLOCAL(a), !!IN6_IS_ADDR_MC_GLOBAL(a));
  }
  return recorded();
}
'''),
    ('system', 309874109, r'''
#include <fcntl.h>
#include <semaphore.h>
#include <string.h>
#include <sys/random.h>
#include <sys/resource.h>
#include <sys/utsname.h>
#include <unistd.h>
#if defined(__APPLE__)
#include <sys/sysctl.h>
#endif
''' + RECORDER + r'''
int cpp_test_entry() {
  utsname system;
  rlimit files, again;
  rusage used;
  printf("%d %d ", uname(&system), strlen(system.sysname) > 0 && strlen(system.release) > 0);
#if defined(__APPLE__)
  printf("%d\n", strcmp(system.sysname, "Darwin") + strcmp(system.machine, "arm64"));
#else
  printf("%d\n", strcmp(system.sysname, "Linux"));
#endif
  printf("%d ", getrlimit(RLIMIT_NOFILE, &files));
  rlimit lower = files;
  lower.rlim_cur = 64;
  printf("%d ", setrlimit(RLIMIT_NOFILE, &lower));
  getrlimit(RLIMIT_NOFILE, &again);
  printf("%d %d ", (int)again.rlim_cur, again.rlim_max == files.rlim_max);
  printf("%d\n", setrlimit(RLIMIT_NOFILE, &files));
  printf("%d %d %d\n", getrusage(RUSAGE_SELF, &used), used.ru_maxrss > 0, used.ru_utime.tv_usec < 1000000);
  char one[16] = {}, two[16] = {}, name[32];
  printf("%d %d ", getentropy(one, sizeof one), getentropy(two, sizeof two));
  printf("%d\n", memcmp(one, two, sizeof one) != 0);
  snprintf(name, sizeof name, "/pcc%d", (int)getpid());
  sem_t *gate = sem_open(name, O_CREAT | O_EXCL, 0600, 1);
  printf("%d ", gate != SEM_FAILED);
  printf("%d %d %d ", sem_wait(gate), sem_trywait(gate), sem_post(gate));
  printf("%d %d %d\n", sem_trywait(gate), sem_close(gate), sem_unlink(name));
#if defined(__APPLE__)
  int count = 0, names[2] = {CTL_HW, HW_NCPU}, byname = 0;
  size_t size = sizeof count;
  printf("%d ", sysctl(names, 2, &count, &size, nullptr, 0));
  printf("%d %d\n", sysctlbyname("hw.ncpu", &byname, &size, nullptr, 0), count > 0 && count == byname);
#endif
  return recorded();
}
'''),
    ('name-server-messages', 377111111, r'''
#include <arpa/nameser.h>
#include <arpa/nameser_compat.h>
#include <arpa/inet.h>
#include <string.h>
static int question(unsigned char *message, const char *name, ns_type type) {
    HEADER header;
    memset(&header, 0, sizeof header);
    header.id = htons(0x1234), header.rd = 1, header.opcode = QUERY, header.qdcount = htons(1);
    memcpy(message, &header, NS_HFIXEDSZ);
    unsigned char *at = message + HFIXEDSZ;
    while (*name) {
        const char *dot = strchr(name, '.');
        int size = dot ? int(dot - name) : int(strlen(name));
        *at++ = (unsigned char)size;
        memcpy(at, name, size);
        at += size, name += size + (dot != nullptr);
    }
    *at++ = 0;
    NS_PUT16(type, at);
    PUTSHORT(C_IN, at);
    NS_PUT32(0xC0A80001u, at);
    return int(at - message);
}
int cpp_test_entry() {
    unsigned char message[NS_PACKETSZ];
    int size = question(message, "pcc.example.org", ns_t_aaaa), type, kind, total = 0;
    HEADER header;
    memcpy(&header, message, sizeof header);
    total = (ntohs(header.id) == 0x1234) + header.rd * 10 + ntohs(header.qdcount) * 100 + (message[2] == 1) * 1000;
    const unsigned char *at = message + size - QFIXEDSZ - NS_INT32SZ;
    unsigned int address;
    GETSHORT(type, at);
    NS_GET16(kind, at);
    GETLONG(address, at);
    return total + (type == T_AAAA) * 10000 + (kind == ns_c_in) * 100000 + (address == 0xC0A80001u) * 1000000 + size * 10000000
        + (at == message + size) * 2000000 + (ns_r_nxdomain == NXDOMAIN) * 4000000;
}
'''),
)
CALLED = """accept bind close connect freeaddrinfo freeifaddrs gai_strerror getaddrinfo getentropy getifaddrs getnameinfo getpeername
getpid getrlimit getrusage getsockname getsockopt if_indextoname if_nametoindex in6addr_any in6addr_loopback inet_ntoa inet_ntop
inet_pton ioctl listen memcmp mkdtemp pipe poll read readv recv recvmsg rmdir sem_close sem_open sem_post sem_trywait sem_unlink sem_wait send
sendmsg setrlimit setsockopt shutdown socket socketpair strcasecmp strcat strchr strcmp strcpy strlen strncasecmp uname unlink
write writev""".split()
LIBRARY = TRAPPING_LIBRARY + ''.join(f'.globl {name}\n{name}:\n  ud2\n' for name in CALLED)
INVALID = (
    '#include <sys/socket.h>\nint f(){return bind(0,1,2);}',
    '#include <poll.h>\nint f(pollfd p){return poll(p,1,0);}',
    '#include <netinet/in.h>\nint f(sockaddr_in a){return a.sin_address;}',
)
GAPS = (
    ('#include <netinet/tcp.h>\nstruct tcp_info i;', 'cpp.incomplete-class'),
)


def units(source, target=DARWIN, standard='c++20'):
    return (('unit.cpp', preprocess_cpp(source, target_triple=target, source_name='unit.cpp',
                                        cpp_args=['-std=' + standard])),)


def facts(column, names_are_exact):
    """The table as static assertions; names_are_exact also asserts the absent names."""
    lines = [FACT_HEADERS]
    for row in FACTS.replace('\n', ' ').split(';')[:-1]:
        expression, values = row.rsplit(' = ', 1)
        value = values.split()[column]
        if value != '-':
            lines.append(f'static_assert((long long)({expression}) == {value}LL);\n')
        elif names_are_exact:
            lines.append(f'#ifdef {expression}\n#error {expression.strip()} is not a name of this platform\n#endif\n')
    return ''.join(lines)


@pytest.mark.parametrize('target', (DARWIN, *LINUX))
def test_numbers_and_layouts(target):
    CppParser(target).parse(units(facts(int(target != DARWIN), True), target, 'c++17')[0][1])


@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_the_platform_has_the_same_numbers_and_layouts(tmp_path):
    rejected, message = reference_rejects((('unit.cpp', facts(int(sys.platform == 'linux'), False)),), tmp_path)
    assert not rejected, message


def declared(headers):
    text = preprocess_cpp(headers, target_triple=DARWIN, source_name='unit.cpp', cpp_args=['-std=c++17'], line_markers=False)
    return set(re.findall(r'^(?!inline|using|static)[a-z][\w ]*[ *](\w+)\([^;{]*\)\s*;', text, re.M))


def test_every_declared_function_has_a_provider_on_macos():
    extra = '#include <arpa/inet.h>\n#include <strings.h>\n#include <sys/sysctl.h>\n'
    names = declared(FACT_HEADERS + extra) - declared('#include <time.h>\n')
    assert {'socket', 'inet_ntop', 'sem_open', 'getifaddrs', 'strcasecmp', 'sysctl'} <= names
    assert sorted(name for name in names if '_' + name not in DARWIN_SYSTEM_ABI | set(DARWIN_C_LIBRARY)) == []


def test_the_deployment_target_is_that_of_the_linker():
    major, minor = inspect.signature(macho_exec.link_executable).parameters['minos'].default
    version = major * 10000 + minor * 100
    CppParser(DARWIN).parse(units(f'''
#include <AvailabilityMacros.h>
#include <TargetConditionals.h>
static_assert(__MAC_OS_X_VERSION_MIN_REQUIRED == {version} && __MAC_OS_X_VERSION_MAX_ALLOWED == {version});
static_assert(MAC_OS_X_VERSION_MIN_REQUIRED >= MAC_OS_X_VERSION_10_15 && TARGET_OS_OSX);
void f() __API_AVAILABLE(macos(11.0));
''')[0][1])
    with pytest.raises(Exception, match='Availability.h'):
        units('#include <Availability.h>', LINUX[0])


@pytest.mark.parametrize('name,expected,source', PROGRAMS, ids=[row[0] for row in PROGRAMS])
def test_programs_compile_to_stable_linux_artifacts(owned_only, name, expected, source):
    linux = units(source, LINUX[0])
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
        CppParser(DARWIN).parse(units(source)[0][1])


@pytest.mark.parametrize('source', INVALID)
@pytest.mark.xdist_group(name='cpp-darwin-native')
@pytest.mark.pcc_gate(unavailable=REFERENCE_UNAVAILABLE)
def test_reference_compiler_rejects_the_same_programs(source, tmp_path):
    rejected, message = reference_rejects((('unit.cpp', source),), tmp_path, 'c++20')
    assert rejected, message


@pytest.mark.parametrize('source,code', GAPS)
def test_unimplemented_parts_stay_diagnosed(source, code):
    with pytest.raises(CppDiagnostic) as caught:
        CppParser(DARWIN).parse(units(source)[0][1])
    assert caught.value.code == code
