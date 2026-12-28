// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

/* sin, cos, sincos, tan, atan2, atan, asin, acos, cbrt, hypot, expm1, cbrtf, asinf, acosf: ported from LLVM libc
   (libc/src/__support/math/sin.h, cos.h, sincos.h, sincos_eval.h, range_reduction_double_fma.h,
   range_reduction_double_common.h, atan2.h, atan_utils.h, cbrt.h, hypot_double_eval.h, expm1.h, exp_constants.h,
   cbrtf.h, asinf.h, acosf.h, asin_utils.h), changed for FTLC.
   Part of the LLVM Project, under the Apache License v2.0 with LLVM Exceptions.
   See https://llvm.org/LICENSE.txt for license information.
   SPDX-License-Identifier: Apache-2.0 WITH LLVM-exception */
struct __ftl_d2 { double lo, hi; };
__attribute__((always_inline)) static const struct __ftl_d2* __ftl_sin_kpi128_get(void) {
  static const struct __ftl_d2 t[256] = {
  {0, 0}, {-0x1.b1d63091a013p-64, 0x1.92155f7a3667ep-6}, {-0x1.912bd0d569a9p-61, 0x1.91f65f10dd814p-5},
  {-0x1.9a088a8bf6b2cp-59, 0x1.2d52092ce19f6p-4}, {-0x1.e2718d26ed688p-60, 0x1.917a6bc29b42cp-4},
  {0x1.a2704729ae56dp-59, 0x1.f564e56a9730ep-4}, {0x1.13000a89a11ep-58, 0x1.2c8106e8e613ap-3},
  {0x1.531ff779ddac6p-57, 0x1.5e214448b3fc6p-3}, {-0x1.26d19b9ff8d82p-57, 0x1.8f8b83c69a60bp-3},
  {-0x1.af1439e521935p-62, 0x1.c0b826a7e4f63p-3}, {-0x1.42deef11da2c4p-57, 0x1.f19f97b215f1bp-3},
  {0x1.824c20ab7aa9ap-56, 0x1.111d262b1f677p-2}, {-0x1.5d28da2c4612dp-56, 0x1.294062ed59f06p-2},
  {0x1.0c97c4afa2518p-56, 0x1.4135c94176601p-2}, {-0x1.efdc0d58cf62p-62, 0x1.58f9a75ab1fddp-2},
  {-0x1.44b19e0864c5dp-56, 0x1.7088530fa459fp-2}, {-0x1.72cedd3d5a61p-57, 0x1.87de2a6aea963p-2},
  {0x1.6da81290bdbabp-57, 0x1.9ef7943a8ed8ap-2}, {0x1.5b362cb974183p-57, 0x1.b5d1009e15ccp-2},
  {0x1.6850e59c37f8fp-58, 0x1.cc66e9931c45ep-2}, {0x1.e0d891d3c6841p-58, 0x1.e2b5d3806f63bp-2},
  {-0x1.2ec1fc1b776b8p-60, 0x1.f8ba4dbf89abap-2}, {-0x1.a5a014347406cp-55, 0x1.073879922ffeep-1},
  {-0x1.ef23b69abe4f1p-55, 0x1.11eb3541b4b23p-1}, {0x1.b25dd267f66p-55, 0x1.1c73b39ae68c8p-1},
  {-0x1.5da743ef3770cp-55, 0x1.26d054cdd12dfp-1}, {-0x1.efcc626f74a6fp-57, 0x1.30ff7fce17035p-1},
  {0x1.e3e25e3954964p-56, 0x1.3affa292050b9p-1}, {0x1.8076a2cfdc6b3p-57, 0x1.44cf325091dd6p-1},
  {0x1.3c293edceb327p-57, 0x1.4e6cabbe3e5e9p-1}, {-0x1.75720992bfbb2p-55, 0x1.57d69348cecap-1},
  {-0x1.251b352ff2a37p-56, 0x1.610b7551d2cdfp-1}, {-0x1.bdd3413b26456p-55, 0x1.6a09e667f3bcdp-1},
  {0x1.0d4ef0f1d915cp-55, 0x1.72d0837efff96p-1}, {-0x1.0f537acdf0ad7p-56, 0x1.7b5df226aafafp-1},
  {-0x1.6f420f8ea3475p-56, 0x1.83b0e0bff976ep-1}, {-0x1.2c5e12ed1336dp-55, 0x1.8bc806b151741p-1},
  {0x1.3d419a920df0bp-55, 0x1.93a22499263fbp-1}, {-0x1.30ee286712474p-55, 0x1.9b3e047f38741p-1},
  {-0x1.128bb015df175p-56, 0x1.a29a7a0462782p-1}, {0x1.9f630e8b6dac8p-60, 0x1.a9b66290ea1a3p-1},
  {-0x1.926da300ffccep-55, 0x1.b090a581502p-1}, {-0x1.bc69f324e6d61p-55, 0x1.b728345196e3ep-1},
  {-0x1.825a732ac700ap-55, 0x1.bd7c0ac6f952ap-1}, {-0x1.6e0b1757c8d07p-56, 0x1.c38b2f180bdb1p-1},
  {-0x1.2fb761e946603p-58, 0x1.c954b213411f5p-1}, {-0x1.e7b6bb5ab58aep-58, 0x1.ced7af43cc773p-1},
  {-0x1.4ef5295d25af2p-55, 0x1.d4134d14dc93ap-1}, {0x1.457e610231ac2p-56, 0x1.d906bcf328d46p-1},
  {0x1.83c37c6107db3p-55, 0x1.ddb13b6ccc23cp-1}, {-0x1.014c76c126527p-55, 0x1.e212104f686e5p-1},
  {-0x1.16b56f2847754p-57, 0x1.e6288ec48e112p-1}, {0x1.760b1e2e3f81ep-55, 0x1.e9f4156c62ddap-1},
  {0x1.e82c791f59cc2p-56, 0x1.ed740e7684963p-1}, {0x1.52c7adc6b4989p-56, 0x1.f0a7efb9230d7p-1},
  {-0x1.d7bafb51f72e6p-56, 0x1.f38f3ac64e589p-1}, {0x1.562172a361fd3p-56, 0x1.f6297cff75cbp-1},
  {0x1.ab256778ffcb6p-56, 0x1.f8764fa714ba9p-1}, {-0x1.7a0a8ca13571fp-55, 0x1.fa7557f08a517p-1},
  {0x1.1ec8668ecaceep-55, 0x1.fc26470e19fd3p-1}, {-0x1.87df6378811c7p-55, 0x1.fd88da3d12526p-1},
  {0x1.521ecd0c67e35p-57, 0x1.fe9cdad01883ap-1}, {-0x1.c57bc2e24aa15p-57, 0x1.ff621e3796d7ep-1},
  {-0x1.1354d4556e4cbp-55, 0x1.ffd886084cd0dp-1}, {0, 1}, {-0x1.1354d4556e4cbp-55, 0x1.ffd886084cd0dp-1},
  {-0x1.c57bc2e24aa15p-57, 0x1.ff621e3796d7ep-1}, {0x1.521ecd0c67e35p-57, 0x1.fe9cdad01883ap-1},
  {-0x1.87df6378811c7p-55, 0x1.fd88da3d12526p-1}, {0x1.1ec8668ecaceep-55, 0x1.fc26470e19fd3p-1},
  {-0x1.7a0a8ca13571fp-55, 0x1.fa7557f08a517p-1}, {0x1.ab256778ffcb6p-56, 0x1.f8764fa714ba9p-1},
  {0x1.562172a361fd3p-56, 0x1.f6297cff75cbp-1}, {-0x1.d7bafb51f72e6p-56, 0x1.f38f3ac64e589p-1},
  {0x1.52c7adc6b4989p-56, 0x1.f0a7efb9230d7p-1}, {0x1.e82c791f59cc2p-56, 0x1.ed740e7684963p-1},
  {0x1.760b1e2e3f81ep-55, 0x1.e9f4156c62ddap-1}, {-0x1.16b56f2847754p-57, 0x1.e6288ec48e112p-1},
  {-0x1.014c76c126527p-55, 0x1.e212104f686e5p-1}, {0x1.83c37c6107db3p-55, 0x1.ddb13b6ccc23cp-1},
  {0x1.457e610231ac2p-56, 0x1.d906bcf328d46p-1}, {-0x1.4ef5295d25af2p-55, 0x1.d4134d14dc93ap-1},
  {-0x1.e7b6bb5ab58aep-58, 0x1.ced7af43cc773p-1}, {-0x1.2fb761e946603p-58, 0x1.c954b213411f5p-1},
  {-0x1.6e0b1757c8d07p-56, 0x1.c38b2f180bdb1p-1}, {-0x1.825a732ac700ap-55, 0x1.bd7c0ac6f952ap-1},
  {-0x1.bc69f324e6d61p-55, 0x1.b728345196e3ep-1}, {-0x1.926da300ffccep-55, 0x1.b090a581502p-1},
  {0x1.9f630e8b6dac8p-60, 0x1.a9b66290ea1a3p-1}, {-0x1.128bb015df175p-56, 0x1.a29a7a0462782p-1},
  {-0x1.30ee286712474p-55, 0x1.9b3e047f38741p-1}, {0x1.3d419a920df0bp-55, 0x1.93a22499263fbp-1},
  {-0x1.2c5e12ed1336dp-55, 0x1.8bc806b151741p-1}, {-0x1.6f420f8ea3475p-56, 0x1.83b0e0bff976ep-1},
  {-0x1.0f537acdf0ad7p-56, 0x1.7b5df226aafafp-1}, {0x1.0d4ef0f1d915cp-55, 0x1.72d0837efff96p-1},
  {-0x1.bdd3413b26456p-55, 0x1.6a09e667f3bcdp-1}, {-0x1.251b352ff2a37p-56, 0x1.610b7551d2cdfp-1},
  {-0x1.75720992bfbb2p-55, 0x1.57d69348cecap-1}, {0x1.3c293edceb327p-57, 0x1.4e6cabbe3e5e9p-1},
  {0x1.8076a2cfdc6b3p-57, 0x1.44cf325091dd6p-1}, {0x1.e3e25e3954964p-56, 0x1.3affa292050b9p-1},
  {-0x1.efcc626f74a6fp-57, 0x1.30ff7fce17035p-1}, {-0x1.5da743ef3770cp-55, 0x1.26d054cdd12dfp-1},
  {0x1.b25dd267f66p-55, 0x1.1c73b39ae68c8p-1}, {-0x1.ef23b69abe4f1p-55, 0x1.11eb3541b4b23p-1},
  {-0x1.a5a014347406cp-55, 0x1.073879922ffeep-1}, {-0x1.2ec1fc1b776b8p-60, 0x1.f8ba4dbf89abap-2},
  {0x1.e0d891d3c6841p-58, 0x1.e2b5d3806f63bp-2}, {0x1.6850e59c37f8fp-58, 0x1.cc66e9931c45ep-2},
  {0x1.5b362cb974183p-57, 0x1.b5d1009e15ccp-2}, {0x1.6da81290bdbabp-57, 0x1.9ef7943a8ed8ap-2},
  {-0x1.72cedd3d5a61p-57, 0x1.87de2a6aea963p-2}, {-0x1.44b19e0864c5dp-56, 0x1.7088530fa459fp-2},
  {-0x1.efdc0d58cf62p-62, 0x1.58f9a75ab1fddp-2}, {0x1.0c97c4afa2518p-56, 0x1.4135c94176601p-2},
  {-0x1.5d28da2c4612dp-56, 0x1.294062ed59f06p-2}, {0x1.824c20ab7aa9ap-56, 0x1.111d262b1f677p-2},
  {-0x1.42deef11da2c4p-57, 0x1.f19f97b215f1bp-3}, {-0x1.af1439e521935p-62, 0x1.c0b826a7e4f63p-3},
  {-0x1.26d19b9ff8d82p-57, 0x1.8f8b83c69a60bp-3}, {0x1.531ff779ddac6p-57, 0x1.5e214448b3fc6p-3},
  {0x1.13000a89a11ep-58, 0x1.2c8106e8e613ap-3}, {0x1.a2704729ae56dp-59, 0x1.f564e56a9730ep-4},
  {-0x1.e2718d26ed688p-60, 0x1.917a6bc29b42cp-4}, {-0x1.9a088a8bf6b2cp-59, 0x1.2d52092ce19f6p-4},
  {-0x1.912bd0d569a9p-61, 0x1.91f65f10dd814p-5}, {-0x1.b1d63091a013p-64, 0x1.92155f7a3667ep-6}, {0, 0},
  {0x1.b1d63091a013p-64, -0x1.92155f7a3667ep-6}, {0x1.912bd0d569a9p-61, -0x1.91f65f10dd814p-5},
  {0x1.9a088a8bf6b2cp-59, -0x1.2d52092ce19f6p-4}, {0x1.e2718d26ed688p-60, -0x1.917a6bc29b42cp-4},
  {-0x1.a2704729ae56dp-59, -0x1.f564e56a9730ep-4}, {-0x1.13000a89a11ep-58, -0x1.2c8106e8e613ap-3},
  {-0x1.531ff779ddac6p-57, -0x1.5e214448b3fc6p-3}, {0x1.26d19b9ff8d82p-57, -0x1.8f8b83c69a60bp-3},
  {0x1.af1439e521935p-62, -0x1.c0b826a7e4f63p-3}, {0x1.42deef11da2c4p-57, -0x1.f19f97b215f1bp-3},
  {-0x1.824c20ab7aa9ap-56, -0x1.111d262b1f677p-2}, {0x1.5d28da2c4612dp-56, -0x1.294062ed59f06p-2},
  {-0x1.0c97c4afa2518p-56, -0x1.4135c94176601p-2}, {0x1.efdc0d58cf62p-62, -0x1.58f9a75ab1fddp-2},
  {0x1.44b19e0864c5dp-56, -0x1.7088530fa459fp-2}, {0x1.72cedd3d5a61p-57, -0x1.87de2a6aea963p-2},
  {-0x1.6da81290bdbabp-57, -0x1.9ef7943a8ed8ap-2}, {-0x1.5b362cb974183p-57, -0x1.b5d1009e15ccp-2},
  {-0x1.6850e59c37f8fp-58, -0x1.cc66e9931c45ep-2}, {-0x1.e0d891d3c6841p-58, -0x1.e2b5d3806f63bp-2},
  {0x1.2ec1fc1b776b8p-60, -0x1.f8ba4dbf89abap-2}, {0x1.a5a014347406cp-55, -0x1.073879922ffeep-1},
  {0x1.ef23b69abe4f1p-55, -0x1.11eb3541b4b23p-1}, {-0x1.b25dd267f66p-55, -0x1.1c73b39ae68c8p-1},
  {0x1.5da743ef3770cp-55, -0x1.26d054cdd12dfp-1}, {0x1.efcc626f74a6fp-57, -0x1.30ff7fce17035p-1},
  {-0x1.e3e25e3954964p-56, -0x1.3affa292050b9p-1}, {-0x1.8076a2cfdc6b3p-57, -0x1.44cf325091dd6p-1},
  {-0x1.3c293edceb327p-57, -0x1.4e6cabbe3e5e9p-1}, {0x1.75720992bfbb2p-55, -0x1.57d69348cecap-1},
  {0x1.251b352ff2a37p-56, -0x1.610b7551d2cdfp-1}, {0x1.bdd3413b26456p-55, -0x1.6a09e667f3bcdp-1},
  {-0x1.0d4ef0f1d915cp-55, -0x1.72d0837efff96p-1}, {0x1.0f537acdf0ad7p-56, -0x1.7b5df226aafafp-1},
  {0x1.6f420f8ea3475p-56, -0x1.83b0e0bff976ep-1}, {0x1.2c5e12ed1336dp-55, -0x1.8bc806b151741p-1},
  {-0x1.3d419a920df0bp-55, -0x1.93a22499263fbp-1}, {0x1.30ee286712474p-55, -0x1.9b3e047f38741p-1},
  {0x1.128bb015df175p-56, -0x1.a29a7a0462782p-1}, {-0x1.9f630e8b6dac8p-60, -0x1.a9b66290ea1a3p-1},
  {0x1.926da300ffccep-55, -0x1.b090a581502p-1}, {0x1.bc69f324e6d61p-55, -0x1.b728345196e3ep-1},
  {0x1.825a732ac700ap-55, -0x1.bd7c0ac6f952ap-1}, {0x1.6e0b1757c8d07p-56, -0x1.c38b2f180bdb1p-1},
  {0x1.2fb761e946603p-58, -0x1.c954b213411f5p-1}, {0x1.e7b6bb5ab58aep-58, -0x1.ced7af43cc773p-1},
  {0x1.4ef5295d25af2p-55, -0x1.d4134d14dc93ap-1}, {-0x1.457e610231ac2p-56, -0x1.d906bcf328d46p-1},
  {-0x1.83c37c6107db3p-55, -0x1.ddb13b6ccc23cp-1}, {0x1.014c76c126527p-55, -0x1.e212104f686e5p-1},
  {0x1.16b56f2847754p-57, -0x1.e6288ec48e112p-1}, {-0x1.760b1e2e3f81ep-55, -0x1.e9f4156c62ddap-1},
  {-0x1.e82c791f59cc2p-56, -0x1.ed740e7684963p-1}, {-0x1.52c7adc6b4989p-56, -0x1.f0a7efb9230d7p-1},
  {0x1.d7bafb51f72e6p-56, -0x1.f38f3ac64e589p-1}, {-0x1.562172a361fd3p-56, -0x1.f6297cff75cbp-1},
  {-0x1.ab256778ffcb6p-56, -0x1.f8764fa714ba9p-1}, {0x1.7a0a8ca13571fp-55, -0x1.fa7557f08a517p-1},
  {-0x1.1ec8668ecaceep-55, -0x1.fc26470e19fd3p-1}, {0x1.87df6378811c7p-55, -0x1.fd88da3d12526p-1},
  {-0x1.521ecd0c67e35p-57, -0x1.fe9cdad01883ap-1}, {0x1.c57bc2e24aa15p-57, -0x1.ff621e3796d7ep-1},
  {0x1.1354d4556e4cbp-55, -0x1.ffd886084cd0dp-1}, {0, -1}, {0x1.1354d4556e4cbp-55, -0x1.ffd886084cd0dp-1},
  {0x1.c57bc2e24aa15p-57, -0x1.ff621e3796d7ep-1}, {-0x1.521ecd0c67e35p-57, -0x1.fe9cdad01883ap-1},
  {0x1.87df6378811c7p-55, -0x1.fd88da3d12526p-1}, {-0x1.1ec8668ecaceep-55, -0x1.fc26470e19fd3p-1},
  {0x1.7a0a8ca13571fp-55, -0x1.fa7557f08a517p-1}, {-0x1.ab256778ffcb6p-56, -0x1.f8764fa714ba9p-1},
  {-0x1.562172a361fd3p-56, -0x1.f6297cff75cbp-1}, {0x1.d7bafb51f72e6p-56, -0x1.f38f3ac64e589p-1},
  {-0x1.52c7adc6b4989p-56, -0x1.f0a7efb9230d7p-1}, {-0x1.e82c791f59cc2p-56, -0x1.ed740e7684963p-1},
  {-0x1.760b1e2e3f81ep-55, -0x1.e9f4156c62ddap-1}, {0x1.16b56f2847754p-57, -0x1.e6288ec48e112p-1},
  {0x1.014c76c126527p-55, -0x1.e212104f686e5p-1}, {-0x1.83c37c6107db3p-55, -0x1.ddb13b6ccc23cp-1},
  {-0x1.457e610231ac2p-56, -0x1.d906bcf328d46p-1}, {0x1.4ef5295d25af2p-55, -0x1.d4134d14dc93ap-1},
  {0x1.e7b6bb5ab58aep-58, -0x1.ced7af43cc773p-1}, {0x1.2fb761e946603p-58, -0x1.c954b213411f5p-1},
  {0x1.6e0b1757c8d07p-56, -0x1.c38b2f180bdb1p-1}, {0x1.825a732ac700ap-55, -0x1.bd7c0ac6f952ap-1},
  {0x1.bc69f324e6d61p-55, -0x1.b728345196e3ep-1}, {0x1.926da300ffccep-55, -0x1.b090a581502p-1},
  {-0x1.9f630e8b6dac8p-60, -0x1.a9b66290ea1a3p-1}, {0x1.128bb015df175p-56, -0x1.a29a7a0462782p-1},
  {0x1.30ee286712474p-55, -0x1.9b3e047f38741p-1}, {-0x1.3d419a920df0bp-55, -0x1.93a22499263fbp-1},
  {0x1.2c5e12ed1336dp-55, -0x1.8bc806b151741p-1}, {0x1.6f420f8ea3475p-56, -0x1.83b0e0bff976ep-1},
  {0x1.0f537acdf0ad7p-56, -0x1.7b5df226aafafp-1}, {-0x1.0d4ef0f1d915cp-55, -0x1.72d0837efff96p-1},
  {0x1.bdd3413b26456p-55, -0x1.6a09e667f3bcdp-1}, {0x1.251b352ff2a37p-56, -0x1.610b7551d2cdfp-1},
  {0x1.75720992bfbb2p-55, -0x1.57d69348cecap-1}, {-0x1.3c293edceb327p-57, -0x1.4e6cabbe3e5e9p-1},
  {-0x1.8076a2cfdc6b3p-57, -0x1.44cf325091dd6p-1}, {-0x1.e3e25e3954964p-56, -0x1.3affa292050b9p-1},
  {0x1.efcc626f74a6fp-57, -0x1.30ff7fce17035p-1}, {0x1.5da743ef3770cp-55, -0x1.26d054cdd12dfp-1},
  {-0x1.b25dd267f66p-55, -0x1.1c73b39ae68c8p-1}, {0x1.ef23b69abe4f1p-55, -0x1.11eb3541b4b23p-1},
  {0x1.a5a014347406cp-55, -0x1.073879922ffeep-1}, {0x1.2ec1fc1b776b8p-60, -0x1.f8ba4dbf89abap-2},
  {-0x1.e0d891d3c6841p-58, -0x1.e2b5d3806f63bp-2}, {-0x1.6850e59c37f8fp-58, -0x1.cc66e9931c45ep-2},
  {-0x1.5b362cb974183p-57, -0x1.b5d1009e15ccp-2}, {-0x1.6da81290bdbabp-57, -0x1.9ef7943a8ed8ap-2},
  {0x1.72cedd3d5a61p-57, -0x1.87de2a6aea963p-2}, {0x1.44b19e0864c5dp-56, -0x1.7088530fa459fp-2},
  {0x1.efdc0d58cf62p-62, -0x1.58f9a75ab1fddp-2}, {-0x1.0c97c4afa2518p-56, -0x1.4135c94176601p-2},
  {0x1.5d28da2c4612dp-56, -0x1.294062ed59f06p-2}, {-0x1.824c20ab7aa9ap-56, -0x1.111d262b1f677p-2},
  {0x1.42deef11da2c4p-57, -0x1.f19f97b215f1bp-3}, {0x1.af1439e521935p-62, -0x1.c0b826a7e4f63p-3},
  {0x1.26d19b9ff8d82p-57, -0x1.8f8b83c69a60bp-3}, {-0x1.531ff779ddac6p-57, -0x1.5e214448b3fc6p-3},
  {-0x1.13000a89a11ep-58, -0x1.2c8106e8e613ap-3}, {-0x1.a2704729ae56dp-59, -0x1.f564e56a9730ep-4},
  {0x1.e2718d26ed688p-60, -0x1.917a6bc29b42cp-4}, {0x1.9a088a8bf6b2cp-59, -0x1.2d52092ce19f6p-4},
  {0x1.912bd0d569a9p-61, -0x1.91f65f10dd814p-5}, {0x1.b1d63091a013p-64, -0x1.92155f7a3667ep-6},
  };
  return t;
}
__attribute__((always_inline)) static const double* __ftl_128_over_pi_get(void) {
  static const double t[256] = {
  0x1.0000000000014p5, 0x1.7cc1b727220a8p-49, 0x1.4fe13abe8fa9cp-101, -0x1.911f924eb5336p-153, 0x1.0000000145f3p5,
  0x1.b727220a94fep-49, 0x1.3abe8fa9a6eep-101, 0x1.b6c52b3278872p-155, 0x1.000145f306dc8p5, 0x1.c882a53f84ebp-47,
  -0x1.70565911f925p-101, 0x1.4acc9e21c821p-153, 0x1.45f306dc9c884p5, -0x1.5ac07b1505c14p-47,
  -0x1.96447e493ad4cp-99, -0x1.b0ef1bef806bap-152, -0x1.f246c6efab58p4, -0x1.ec5417056591p-49,
  -0x1.f924eb53361ep-101, 0x1.c820ff28b1d5fp-153, 0x1.391054a7f09d4p4, 0x1.f47d4d377036cp-48,
  0x1.8a5664f10e41p-100, 0x1.fe5163abdebbcp-154, 0x1.529fc2757d1f4p2, 0x1.34ddc0db62958p-50, 0x1.93c439041fe5p-102,
  0x1.63abdebbc561bp-154, -0x1.ec5417056591p-1, -0x1.f924eb53361ep-53, 0x1.c820ff28b1d6p-105,
  -0x1.0a21d4f246dc9p-157, -0x1.505c1596447e4p5, -0x1.275a99b0ef1cp-48, 0x1.07f9458eaf7bp-100,
  -0x1.0ea79236e4717p-152, -0x1.596447e493ad4p1, -0x1.9b0ef1bef806cp-52, 0x1.63abdebbc561cp-106,
  -0x1.1b7238b7b645ap-159, 0x1.bb81b6c52b328p5, -0x1.de37df00d74e4p-49, 0x1.5ef5de2b0db94p-101,
  -0x1.c8e2ded9169p-153, 0x1.b6c52b3278874p5, -0x1.f7c035d38a844p-47, 0x1.778ac36e48dc8p-99,
  -0x1.6f6c8b47fe6dbp-152, 0x1.2b3278872084p5, -0x1.ae9c5421443a8p-50, -0x1.e48db91c5bdb4p-102,
  0x1.d2e006492eea1p-154, -0x1.8778df7c035d4p5, 0x1.d5ef5de2b0db8p-49, 0x1.2371d2126e97p-101,
  0x1.924bba8274648p-160, -0x1.bef806ba71508p4, -0x1.443a9e48db91cp-50, -0x1.6f6c8b47fe6dcp-104,
  0x1.77504e8c90e7fp-157, -0x1.ae9c5421443a8p-2, -0x1.e48db91c5bdb4p-54, 0x1.d2e006492eeap-106,
  0x1.3a32439fc3bd6p-159, -0x1.38a84288753c8p5, -0x1.1b7238b7b645cp-47, 0x1.c00c925dd413cp-99,
  -0x1.cdbc603c429c7p-151, -0x1.0a21d4f246dc8p3, -0x1.c5bdb22d1ff9cp-50, 0x1.25dd413a32438p-103,
  0x1.fc3bd63962535p-155, -0x1.d4f246dc8e2ep3, 0x1.26e9700324978p-49, -0x1.5f62e6de301e4p-102,
  0x1.eb1cb129a73efp-154, -0x1.236e4716f6c8cp4, 0x1.700324977505p-49, -0x1.736f180f10a7p-101,
  -0x1.a76b2c608bbeep-153, 0x1.b8e909374b8p4, 0x1.924bba8274648p-48, 0x1.cfe1deb1cb128p-102,
  0x1.a73ee88235f53p-154, 0x1.09374b801924cp4, -0x1.15f62e6de302p-50, 0x1.deb1cb129a74p-102,
  -0x1.177dca0ad144cp-154, -0x1.68ffcdb688afcp3, 0x1.d1921cfe1debp-50, 0x1.cb129a73ee884p-102,
  -0x1.ca0ad144bb7b1p-154, 0x1.924bba8274648p0, 0x1.cfe1deb1cb128p-54, 0x1.a73ee88235f54p-106,
  -0x1.144bb7b16639p-158, -0x1.a22bec5cdbc6p5, -0x1.e214e34ed658cp-50, -0x1.177dca0ad144cp-106,
  0x1.213a671c09ad1p-160, 0x1.3a32439fc3bd8p1, -0x1.c69dacb1822fp-51, 0x1.1afa975da2428p-105,
  -0x1.6638fd94ba082p-158, -0x1.b78c0788538d4p4, 0x1.29a73ee88236p-50, -0x1.5a28976f62cc8p-103,
  0x1.c09ad17df904ep-156, 0x1.fc3bd63962534p5, 0x1.cfba208d7d4bcp-48, -0x1.12edec598e3f8p-100,
  0x1.ad17df904e647p-152, -0x1.4e34ed658c118p2, 0x1.046bea5d7689p-51, 0x1.3a671c09ad17cp-104,
  0x1.f904e64758e61p-156, 0x1.62534e7dd1048p5, -0x1.415a28976f62cp-47, -0x1.8e3f652e8207p-100,
  0x1.3991d63983534p-154, -0x1.63045df7282b4p4, -0x1.44bb7b16638fcp-50, -0x1.94ba081bec67p-102,
  0x1.d639835339f4ap-154, 0x1.d1046bea5d768p5, 0x1.213a671c09adp-48, 0x1.7df904e64759p-100,
  -0x1.9f2b3182d8defp-152, 0x1.afa975da24274p3, 0x1.9c7026b45f7e4p-50, 0x1.3991d63983534p-106,
  -0x1.82d8dee81d108p-160, -0x1.a28976f62cc7p5, -0x1.fb29741037d8cp-47, -0x1.b8a719f2b3184p-100,
  0x1.272117e2ef7e5p-152, -0x1.76f62cc71fb28p5, -0x1.741037d8cdc54p-47, 0x1.cc1a99cfa4e44p-101,
  -0x1.d03a21036be27p-153, 0x1.d338e04d68bfp5, -0x1.bec66e29c67ccp-50, 0x1.339f49c845f8cp-102,
  -0x1.081b5f13801dap-156, 0x1.c09ad17df905p4, -0x1.9b8a719f2b318p-48, -0x1.6c6f740e8840cp-103,
  -0x1.af89c00ed0004p-155, 0x1.68befc827323cp5, -0x1.38cf9598c16c8p-47, 0x1.08bf177bf2508p-99,
  -0x1.3801da00087eap-152, -0x1.037d8cdc538dp5, 0x1.a99cfa4e422fcp-49, 0x1.77bf250763ffp-103,
  0x1.2fffbc0b301fep-155, -0x1.8cdc538cf9598p5, -0x1.82d8dee81d108p-48, -0x1.b5f13801dap-104,
  -0x1.0fd33f8086877p-157, -0x1.4e33e566305bp3, -0x1.bdd03a21036cp-49, 0x1.d8ffc4bffef04p-101,
  -0x1.33f80868773a5p-153, -0x1.f2b3182d8dee8p4, -0x1.d1081b5f138p-52, -0x1.da00087e99fcp-104,
  -0x1.0d0ee74a5f593p-158, -0x1.8c16c6f740e88p5, -0x1.036be27003b4p-49, -0x1.0fd33f8086878p-109,
  0x1.8b5a0a6d1f6d3p-162, 0x1.3908bf177bf24p5, 0x1.0763ff12fffbcp-47, 0x1.6603fbcbc462cp-104,
  0x1.6829b47db4dap-156, 0x1.7e2ef7e4a0ec8p4, -0x1.da00087e99fcp-56, -0x1.0d0ee74a5f594p-110,
  0x1.1f6d367ecf27dp-162, -0x1.081b5f13801dcp4, 0x1.fff7816603fbcp-48, 0x1.788c5ad05369p-101,
  -0x1.25930261b069fp-155, -0x1.af89c00ed0004p5, -0x1.fa67f010d0ee8p-50, 0x1.6b414da3eda6cp-103,
  0x1.fb3c9f2c26dd4p-156, -0x1.c00ed00043f4cp5, -0x1.fc04343b9d298p-48, 0x1.4da3eda6cfdap-103,
  -0x1.b069ec9161738p-155, 0x1.2fffbc0b301fcp5, 0x1.e5e2316b414dcp-47, -0x1.c125930261b08p-99,
  0x1.6136e9e8c7ecdp-151, -0x1.0fd33f8086878p3, 0x1.8b5a0a6d1f6d4p-50, -0x1.30261b069ec9p-103,
  -0x1.61738132c3403p-155, -0x1.9fc04343b9d28p4, -0x1.7d64b824b2604p-48, -0x1.86c1a7b24585cp-101,
  -0x1.c09961a015d29p-154, -0x1.0d0ee74a5f594p2, 0x1.1f6d367ecf27cp-50, 0x1.6136e9e8c7eccp-103,
  0x1.3cbfd45aea4f7p-155, -0x1.dce94beb25c14p5, 0x1.a6cfd9e4f9614p-47, -0x1.22c2e70265868p-100,
  -0x1.5d28ad8453814p-158, -0x1.4beb25c12593p5, -0x1.30d834f648b0cp-50, 0x1.8fd9a797fa8b4p-104,
  0x1.d49eeb1faf97cp-156, 0x1.b47db4d9fb3c8p4, 0x1.f2c26dd3d18fcp-48, 0x1.9a797fa8b5d48p-100,
  0x1.eeb1faf97c5edp-152, -0x1.25930261b06ap5, 0x1.36e9e8c7ecd3cp-47, 0x1.7fa8b5d49eebp-100,
  0x1.faf97c5ecf41dp-152, 0x1.fb3c9f2c26dd4p4, -0x1.738132c3402bcp-51, 0x1.aea4f758fd7ccp-103,
  -0x1.d0985f18c10ebp-159, -0x1.b069ec9161738p5, -0x1.32c3402ba515cp-51, 0x1.eeb1faf97c5ecp-104,
  0x1.e839cfbc52949p-157, -0x1.ec9161738132cp5, -0x1.a015d28ad8454p-50, 0x1.faf97c5ecf41cp-104,
  0x1.cfbc529497536p-157, -0x1.61738132c3404p5, 0x1.45aea4f758fd8p-47, -0x1.a0e84c2f8c608p-102,
  -0x1.d6b5b45650128p-156, 0x1.fb34f2ff516bcp3, -0x1.6c229c0a0d074p-49, -0x1.30be31821d6b4p-104,
  -0x1.b4565012813b8p-156, 0x1.3cbfd45aea4f8p5, -0x1.4e050683a130cp-48, 0x1.ce7de294a4ba8p-104,
  0x1.afed7ec47e357p-156, -0x1.5d28ad8453814p2, -0x1.a0e84c2f8c608p-54, -0x1.d6b5b45650128p-108,
  -0x1.3b81ca8bdea7fp-164, -0x1.15b08a702834p5, -0x1.d0985f18c10ecp-47, 0x1.4a4ba9afed7ecp-100,
  0x1.1f8d5d0856033p-154

  };
  return t;
}
//@expand
#define __FTL_SINCOS_CORE(name, FMA)                                                                    \
  static unsigned name##_small(double x, struct __ftl_d2* u) {                                          \
    double kd = (x * 0x1.45f306dc9c883p5 + 0x1.8p52) - 0x1.8p52;                                        \
    double yh = FMA(kd, -0x1.921fb544p-6, x);                                                           \
    u->hi = FMA(kd, -0x1.0b4611a6p-40, yh);                                                             \
    u->lo = FMA(kd, -0x1.3198a2e037073p-75, FMA(kd, -0x1.0b4611a6p-40, yh - u->hi));                    \
    return (unsigned)(long)kd;                                                                          \
  }                                                                                                     \
  static unsigned name##_large(double x, struct __ftl_d2* u) {                                          \
    unsigned long xb = *(unsigned long*)&x;                                                             \
    int e = (int)((xb >> 52) & 0x7ff) - (1023 + 62);                                                    \
    const double* c = __ftl_128_over_pi_get() + 4 * ((e >> 4) + 3);                                     \
    xb = (xb & 0x800fffffffffffffUL) | (unsigned long)((e & 15) + 1023 + 62) << 52;                     \
    double xr = *(double*)&xb;                                                                          \
    double phh = xr * c[0], phl = FMA(xr, c[0], -phh);                                                  \
    double pmh = xr * c[1], pml = FMA(xr, c[1], -pmh);                                                  \
    double plh = xr * c[2], pll = FMA(xr, c[2], -plh);                                                  \
    double kd = ((phl + pmh) + 0x1.8p52) - 0x1.8p52;                                                    \
    double yh = (phl - kd) + pmh;                                                                       \
    double ymh = pml + plh, yml = plh - (ymh - pml);                                                    \
    double rh = yh + ymh, rl = (ymh - (rh - yh)) + (yml + FMA(xr, c[3], pll));                          \
    u->hi = rh * 0x1.921fb54442d18p-6;                                                                  \
    u->lo = FMA(rl, 0x1.921fb54442d18p-6, FMA(rh, 0x1.1a62633145c07p-60, FMA(rh, 0x1.921fb54442d18p-6, -u->hi))); \
    return (unsigned)(long)kd;                                                                          \
  }                                                                                                     \
  static void name##_eval(struct __ftl_d2 u, struct __ftl_d2* s, struct __ftl_d2* c) {                  \
    double s2 = u.hi * u.hi;                                                                            \
    double p1 = FMA(-s2, 0x1.a01a01a01a01ap-13, 0x1.1111111111111p-7);                                  \
    double q1 = FMA(s2, 0x1.5555555555555p-5, -0.5);                                                    \
    double p2 = FMA(s2, p1, -0x1.5555555555555p-3);                                                     \
    double q2 = FMA(s2, q1, 1.0);                                                                       \
    double sl = FMA(s2 * u.hi, p2, u.lo * q2);                                                          \
    double nh = -0.5 * u.hi;                                                                            \
    double ch = FMA(u.hi, nh, 1.0);                                                                     \
    double vl = FMA(u.hi, nh, 1.0 - ch);                                                                \
    double r1 = FMA(s2, 0x1.a01a01a01a01ap-16, -0x1.6c16c16c16c17p-10);                                 \
    double s1 = FMA(s2, 0x1.5555555555555p-3, -1.0);                                                    \
    double r2 = FMA(s2, r1, 0x1.5555555555555p-5);                                                      \
    double cl = FMA(s2 * s2, r2, FMA(u.hi * u.lo, s1, vl));                                             \
    s->hi = u.hi + sl, s->lo = sl - (s->hi - u.hi);                                                     \
    c->hi = ch + cl, c->lo = cl - (c->hi - ch);                                                         \
  }                                                                                                     \
  static double name##_mul(struct __ftl_d2 a, struct __ftl_d2 b, double* lo) {                          \
    double hi = a.hi * b.hi;                                                                            \
    *lo = FMA(a.lo, b.hi, FMA(a.hi, b.lo, FMA(a.hi, b.hi, -hi)));                                       \
    return hi;                                                                                          \
  }                                                                                                     \
  __attribute__((always_inline)) static double name##_rn(double x, int mode, double* cp) {              \
    unsigned long xb = *(unsigned long*)&x;                                                             \
    int xe = (int)((xb >> 52) & 0x7ff);                                                                 \
    struct __ftl_d2 u, su, cu;                                                                          \
    unsigned k;                                                                                         \
    if (xe < 1023 - 4 && mode != 3) {                                                                 \
      double x2 = x * x, x4 = x2 * x2, s, c;                                                            \
      if (xe < 1023 - 26) \
        s = __ftl_tiny(x);                                                                              \
      else                                                                                              \
        s = x + FMA(x4, FMA(x2, 0x1.71c24233f1bafp-19, -0x1.a01a00e16af3ep-13),                         \
                    FMA(x2, 0x1.111111110f491p-7, -0x1.5555555555555p-3)) * (x * x2);                   \
      c = 1.0 + FMA(x4, FMA(x2, 0x1.a00ffd769159ap-16, -0x1.6c16c1508bff1p-10),                         \
                    FMA(x2, 0x1.5555555555262p-5, -0.5)) * x2;                                          \
      if (mode == 2) *cp = c;                                                                           \
      return mode == 1 ? c : s;                                                                         \
    }                                                                                                   \
    if (xe < 1023 + 16)                                                                                 \
      k = name##_small(x, &u);                                                                          \
    else                                                                                                \
      k = name##_large(x, &u);                                                                          \
    name##_eval(u, &su, &cu);                                                                           \
    double sr = 0, cr = 0, sl = 0, cl = 0, al, bl, ah, bh;                                              \
    if (mode != 1) {                                                                                    \
      ah = name##_mul(cu, __ftl_sin_kpi128_get()[k & 255], &al);                                        \
      bh = name##_mul(su, __ftl_sin_kpi128_get()[(k + 64) & 255], &bl);                                 \
      sr = ah + bh, sl = (bh - (sr - ah)) + (al + bl);                                                  \
    }                                                                                                   \
    if (mode != 0) {                                                                                    \
      ah = name##_mul(cu, __ftl_sin_kpi128_get()[(k + 64) & 255], &al);                                 \
      bh = name##_mul(su, __ftl_sin_kpi128_get()[(k + 128) & 255], &bl);                                \
      cr = ah + bh, cl = (bh - (cr - ah)) + (al + bl);                                                  \
    }                                                                                                   \
    if (mode == 3) { \
      double q = sr / cr;                                                                               \
      return q + (FMA(-q, cr, sr) + FMA(-q, cl, sl)) / cr;                                              \
    }                                                                                                   \
    if (mode == 2) *cp = cr + cl;                                                                       \
    return mode == 1 ? cr + cl : sr + sl;                                                               \
  }                                                                                                     \
  __attribute__((noinline)) static double name##_directed(double x, int mode, double* cp) {             \
    int m = __ftl_nearest_begin();                                                                      \
    double r = name##_rn(x, mode, cp);                                                                  \
    __ftl_nearest_end(m);                                                                               \
    return r;                                                                                           \
  }                                                                                                     \
  __attribute__((always_inline)) static double name(double x, int mode, double* cp) {                   \
    unsigned long xb = *(unsigned long*)&x;                                                             \
    int e = (int)((xb >> 52) & 0x7ff);                                                                  \
    int tiny = e < 1023 - 26 && (mode == 0 || (mode == 3 && (xb & 0xfffffffffffffUL) < 0xccccccccccccdUL));    \
    if (e < 1023 - 27 || tiny) { \
      double c = 1.0;                                                                                   \
      if (mode == 2) *cp = c;                                                                           \
      return mode == 1 ? c : __ftl_tiny(x);                                                             \
    }                                                                                                   \
    if (e == 0x7ff) { \
      if (!(xb << 12)) errno = 33;                                                                      \
      double r = x != x ? x + x : x - x;                                                                \
      if (mode == 2) *cp = r;                                                                           \
      return r;                                                                                         \
    }                                                                                                   \
    return __ftl_directed() ? name##_directed(x, mode, cp) : name##_rn(x, mode, cp);                    \
  }
__FTL_SINCOS_CORE(__ftl_sincos_hw, __builtin_ftl_fma)
__FTL_SINCOS_CORE(__ftl_sincos_sw, __FTL_SW_FMA)
double __ftl_sincos2(double x, double* c) {
  return __FTL_IF_FMA(__ftl_sincos_hw(x, 2, c),
      (__builtin_ftl_isa() & 512) || (__ftl_fma_hw ? __ftl_fma_hw : __ftl_fma_check()) == 2
          ? __ftl_sincos_hw(x, 2, c) : __ftl_sincos_sw(x, 2, c));
}
void sincos(double x, double* s, double* c) {
  double co;
  double si = __ftl_sincos2(x, &co);
  *s = si;
  *c = co;
}
__FTL_FMA_DISPATCH(double, sin, (double x), (x), __ftl_sincos_hw(x, 0, 0), __ftl_sincos_sw(x, 0, 0))
__FTL_FMA_DISPATCH(double, cos, (double x), (x), __ftl_sincos_hw(x, 1, 0), __ftl_sincos_sw(x, 1, 0))
__FTL_FMA_DISPATCH(double, tan, (double x), (x), __ftl_sincos_hw(x, 3, 0), __ftl_sincos_sw(x, 3, 0))
__attribute__((always_inline)) static const struct __ftl_d2* __ftl_atan_i64_get(void) {
  static const struct __ftl_d2 t[65] = {
  {0.0, 0.0}, {-0x1.220c39d4dff5p-61, 0x1.fff555bbb729bp-7}, {-0x1.5ec431444912cp-60, 0x1.ffd55bba97625p-6},
  {-0x1.86ef8f794f105p-63, 0x1.7fb818430da2ap-5}, {-0x1.c934d86d23f1dp-60, 0x1.ff55bb72cfdeap-5},
  {0x1.ac4ce285df847p-58, 0x1.3f59f0e7c559dp-4}, {-0x1.cfb654c0c3d98p-58, 0x1.7ee182602f10fp-4},
  {0x1.f7b8f29a05987p-58, 0x1.be39ebe6f07c3p-4}, {-0x1.cd37686760c17p-59, 0x1.fd5ba9aac2f6ep-4},
  {-0x1.b485914dacf8cp-59, 0x1.1e1fafb043727p-3}, {0x1.61a3b0ce9281bp-57, 0x1.3d6eee8c6626cp-3},
  {-0x1.054ab2c010f3dp-58, 0x1.5c9811e3ec26ap-3}, {0x1.347b0b4f881cap-58, 0x1.7b97b4bce5b02p-3},
  {0x1.cf601e7b4348ep-59, 0x1.9a6a8e96c8626p-3}, {0x1.17b10d2e0e5abp-61, 0x1.b90d7529260a2p-3},
  {0x1.c648d1534597ep-57, 0x1.d77d5df205736p-3}, {0x1.8ab6e3cf7afbdp-57, 0x1.f5b75f92c80ddp-3},
  {0x1.62e47390cb865p-56, 0x1.09dc597d86362p-2}, {0x1.30ca4748b1bf9p-57, 0x1.18bf5a30bf178p-2},
  {-0x1.077cdd36dfc81p-56, 0x1.278372057ef46p-2}, {-0x1.963a544b672d8p-57, 0x1.362773707ebccp-2},
  {-0x1.5d5e43c55b3bap-56, 0x1.44aa436c2af0ap-2}, {-0x1.2566480884082p-57, 0x1.530ad9951cd4ap-2},
  {-0x1.a725715711fp-56, 0x1.614840309cfe2p-2}, {-0x1.c63aae6f6e918p-56, 0x1.6f61941e4def1p-2},
  {0x1.69c885c2b249ap-56, 0x1.7d5604b63b3f7p-2}, {0x1.b6d0ba3748fa8p-56, 0x1.8b24d394a1b25p-2},
  {0x1.9e6c988fd0a77p-56, 0x1.98cd5454d6b18p-2}, {-0x1.24dec1b50b7ffp-56, 0x1.a64eec3cc23fdp-2},
  {0x1.ae187b1ca504p-56, 0x1.b3a911da65c6cp-2}, {-0x1.cc1ce70934c34p-56, 0x1.c0db4c94ec9fp-2},
  {-0x1.a2cfa4418f1adp-56, 0x1.cde53432c1351p-2}, {0x1.a2b7f222f65e2p-56, 0x1.dac670561bb4fp-2},
  {0x1.0e53dc1bf3435p-56, 0x1.e77eb7f175a34p-2}, {-0x1.a3992dc382a23p-57, 0x1.f40dd0b541418p-2},
  {-0x1.b32c949c9d593p-55, 0x1.0039c73c1a40cp-1}, {-0x1.d5b495f6349e6p-56, 0x1.0657e94db30dp-1},
  {0x1.974fa13b5404fp-58, 0x1.0c6145b5b43dap-1}, {-0x1.2bdaee1c0ee35p-58, 0x1.1255d9bfbd2a9p-1},
  {0x1.c621cec00c301p-55, 0x1.1835a88be7c13p-1}, {-0x1.928df287a668fp-58, 0x1.1e00babdefeb4p-1},
  {0x1.c421c9f38224ep-57, 0x1.23b71e2cc9e6ap-1}, {-0x1.09e73b0c6c087p-56, 0x1.2958e59308e31p-1},
  {0x1.c5d5e9ff0cf8dp-55, 0x1.2ee628406cbcap-1}, {0x1.1021137c71102p-55, 0x1.345f01cce37bbp-1},
  {-0x1.2304331d8bf46p-55, 0x1.39c391cd4171ap-1}, {0x1.ecf8b492644fp-56, 0x1.3f13fb89e96f4p-1},
  {-0x1.f76d0163f79c8p-56, 0x1.445065b795b56p-1}, {0x1.2419a87f2a458p-56, 0x1.4978fa3269ee1p-1},
  {0x1.4a33dbeb3796cp-55, 0x1.4e8de5bb6ec04p-1}, {-0x1.1bb74abda520cp-55, 0x1.538f57b89061fp-1},
  {-0x1.5e5c9d8c5a95p-56, 0x1.587d81f732fbbp-1}, {0x1.0028e4bc5e7cap-57, 0x1.5d58987169b18p-1},
  {-0x1.2b785350ee8c1p-57, 0x1.6220d115d7b8ep-1}, {-0x1.6ea6febe8bbbap-56, 0x1.66d663923e087p-1},
  {-0x1.a80386188c50ep-55, 0x1.6b798920b3d99p-1}, {-0x1.8c34d25aadef6p-56, 0x1.700a7c5784634p-1},
  {0x1.7b2a6165884a1p-59, 0x1.748978fba8e0fp-1}, {0x1.406a08980374p-55, 0x1.78f6bbd5d315ep-1},
  {0x1.560821e2f3aa9p-55, 0x1.7d528289fa093p-1}, {-0x1.bf76229d3b917p-56, 0x1.819d0b7158a4dp-1},
  {0x1.6b66e7fc8b8c3p-57, 0x1.85d69576cc2c5p-1}, {-0x1.55b9a5e177a1bp-55, 0x1.89ff5ff57f1f8p-1},
  {-0x1.ec182ab042f61p-56, 0x1.8e17aa99cc05ep-1}, {0x1.1a62633145c07p-55, 0x1.921fb54442d18p-1},
  };
  return t;
}
//@expand
#define __FTL_ATAN2_CORE(name, FMA)                                                                     \
  static struct __ftl_d2 name##_eval(struct __ftl_d2 x) {                                               \
    struct __ftl_d2 p;                                                                                  \
    double s = x.hi * x.hi;                                                                             \
    double c0 = FMA(s, 0x1.999999999999ap-3, -0x1.5555555555555p-2);                                    \
    double c1 = FMA(s, 0x1.c71c71c71c71cp-4, -0x1.2492492492492p-3);                                    \
    double s4 = s * s;                                                                                  \
    double d0 = FMA(s4, c1, c0);                                                                        \
    double d1 = FMA(s4 - s, x.lo, x.lo);                                                                \
    p.hi = x.hi;                                                                                        \
    p.lo = FMA(s * x.hi, d0, d1);                                                                       \
    return p;                                                                                           \
  }                                                                                                     \
  static struct __ftl_d2 name##_add(struct __ftl_d2 a, struct __ftl_d2 b) {                             \
    double h = a.hi + b.hi, l = b.hi - (h - a.hi);                                                      \
    double rl = l + (a.lo + b.lo), rh = h + rl;                                                         \
    struct __ftl_d2 r = {rl - (rh - h), rh};                                                            \
    return r;                                                                                           \
  }                                                                                                     \
  static double name(double y, double x) {                                                              \
    static const double neg[2] = {1.0, -1.0};                                                           \
    static const struct __ftl_d2 adj[2][2][2] = {                                                       \
        {{{0.0, 0.0}, {-0x1.1a62633145c07p-54, -0x1.921fb54442d18p0}},                                  \
         {{-0.0, -0.0}, {-0x1.1a62633145c07p-54, -0x1.921fb54442d18p0}}},                               \
        {{{-0x1.1a62633145c07p-53, -0x1.921fb54442d18p+1}, {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}}, \
         {{-0x1.1a62633145c07p-53, -0x1.921fb54442d18p+1}, {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}}}}; \
    static const struct __ftl_d2 ex[3][3][2] = {                                                        \
        {{{0.0, 0.0}, {0x1.1a62633145c07p-53, 0x1.921fb54442d18p+1}},                                   \
         {{0.0, 0.0}, {0x1.1a62633145c07p-53, 0x1.921fb54442d18p+1}},                                   \
         {{0.0, 0.0}, {0x1.1a62633145c07p-53, 0x1.921fb54442d18p+1}}},                                  \
        {{{0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}, {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}},  \
         {{0.0, 0.0}, {0.0, 0.0}},                                                                      \
         {{0.0, 0.0}, {0x1.1a62633145c07p-53, 0x1.921fb54442d18p+1}}},                                  \
        {{{0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}, {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}},  \
         {{0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}, {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0}},  \
         {{0x1.1a62633145c07p-55, 0x1.921fb54442d18p-1}, {0x1.a79394c9e8a0ap-54, 0x1.2d97c7f3321d2p+1}}}}; \
    unsigned long xb = *(unsigned long*)&x, yb = *(unsigned long*)&y;                                   \
    int had = -1;                                                                                       \
    int xs = (int)(xb >> 63), ys = (int)(yb >> 63);                                                     \
    unsigned long xa = xb & 0x7fffffffffffffffUL, ya = yb & 0x7fffffffffffffffUL;                       \
    int recip = xa < ya;                                                                                \
    unsigned long mina = recip ? xa : ya, maxa = recip ? ya : xa;                                       \
    unsigned mine = (unsigned)(mina >> 52), maxe = (unsigned)(maxa >> 52);                              \
    double num = *(double*)&mina, den = *(double*)&maxa;                                                \
    if (__builtin_expect(maxe > 0x7ffU - 128U || mine < 128U, 0)) {                                     \
      if (x != x || y != y) return x + y;                                                               \
      unsigned xe = x == 0.0 ? 0 : xa == 0x7ff0000000000000UL ? 2 : 1;                                  \
      unsigned ye = y == 0.0 ? 0 : ya == 0x7ff0000000000000UL ? 2 : 1;                                  \
      if (xe != 1 || ye != 1) {                                                                         \
        struct __ftl_d2 r = ex[ye][xe][xs];                                                             \
        return neg[ys] * r.hi; \
      }                                                                                                 \
      int up = mine < 128U, down = maxe > 0x7ffU - 128U;                                                \
      had = fetestexcept(__FTL_FE_UNDERFLOW); \
      if (up) {                                                                                         \
        num *= 0x1.0p64;                                                                                \
        if (!down) den *= 0x1.0p64;                                                                     \
      } else if (down) {                                                                                \
        den *= 0x1.0p-64;                                                                               \
        if (!up) num *= 0x1.0p-64;                                                                      \
      }                                                                                                 \
      mina = *(unsigned long*)&num, maxa = *(unsigned long*)&den;                                       \
      mine = (unsigned)(mina >> 52), maxe = (unsigned)(maxa >> 52);                                     \
    }                                                                                                   \
    double sign = neg[(xs != ys) != recip];                                                             \
    struct __ftl_d2 ct = adj[xs][ys][recip];                                                            \
    if (__builtin_expect(maxe - mine > 54, 0)) {                                                        \
      if (ct.hi == 0) return __ftl_tiny(sign * (num / den));                                            \
      if (maxe - mine > 56) return sign * ct.hi; \
      return sign * ct.hi + sign * (ct.lo + num / den); \
    }                                                                                                   \
    unsigned idx = (unsigned)(64.0 * num / den + 0.5); \
    double k = (double)idx;                                                                             \
    k *= 0x1.0p-6;                                                                                      \
    double nkh = num * k, nkl = FMA(num, k, -nkh), dkh = den * k, dkl = FMA(den, k, -dkh);              \
    double nh = (num - dkh), nl = -dkl;                                                                 \
    double ah = nh + nl, al = nl - (ah - nh);                                                           \
    double bh = den + nkh, bl = nkh - (bh - den) + nkl;                                                 \
    double qi = 1.0 / bh;                                                                               \
    struct __ftl_d2 q;                                                                                  \
    q.hi = ah * qi;                                                                                     \
    q.lo = qi * (FMA(-bh, q.hi, ah) + FMA(-bl, q.hi, al));                                              \
    struct __ftl_d2 r = name##_add(ct, name##_add(__ftl_atan_i64_get()[idx], name##_eval(q)));          \
    double res = sign * r.hi + sign * r.lo;                                                             \
    if (__builtin_expect(had >= 0, 0) && !had && fabs(res) >= 0x1p-1022)                                \
      feclearexcept(__FTL_FE_UNDERFLOW);                                                                \
    return res;                                                                                         \
  }                                                                                                     \
  \
  static struct __ftl_d2 name##_dd(double yh, double yl, double xh, double xl) {                        \
    int recip = xh < yh;                                                                                \
    double nh = recip ? xh : yh, nl = recip ? xl : yl, dh = recip ? yh : xh, dl = recip ? yl : xl;      \
    unsigned idx = (unsigned)(64.0 * nh / dh + 0.5);                                                    \
    double k = (double)idx * 0x1.0p-6;                                                                  \
    double nkh = nh * k, nkl = FMA(nh, k, -nkh), dkh = dh * k, dkl = FMA(dh, k, -dkh);                  \
    double t = nh - dkh, ah = t - dkl, al = (-dkl - (ah - t)) + FMA(-k, dl, nl);                        \
    double bh = dh + nkh, bl = (nkh - (bh - dh)) + nkl + FMA(k, nl, dl);                                \
    double qi = 1.0 / bh;                                                                               \
    struct __ftl_d2 q;                                                                                  \
    q.hi = ah * qi;                                                                                     \
    q.lo = qi * (FMA(-bh, q.hi, ah) + FMA(-bl, q.hi, al));                                              \
    struct __ftl_d2 r = name##_add(__ftl_atan_i64_get()[idx], name##_eval(q));                          \
    if (recip) {                                                                                        \
      static const struct __ftl_d2 hp = {0x1.1a62633145c07p-54, 0x1.921fb54442d18p0};                   \
      r.hi = -r.hi, r.lo = -r.lo;                                                                       \
      r = name##_add(hp, r);                                                                            \
    }                                                                                                   \
    return r;                                                                                           \
  }
__FTL_ATAN2_CORE(__ftl_atan2_hw, __builtin_ftl_fma)
__FTL_ATAN2_CORE(__ftl_atan2_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(double, atan2, (double y, double x), (y, x), __ftl_atan2_hw(y, x), __ftl_atan2_sw(y, x))

static double __ftl_atan_x(double x, int hw) {
  unsigned long a = *(unsigned long*)&x & 0x7fffffffffffffffUL;
  if (a <= 0x3e40000000000000UL) return __ftl_tiny(x);
  if (a >= 0x434d02967c31cdb5UL && a <= 0x7ff0000000000000UL)
    return x < 0 ? -0x1.921fb54442d18p+0 : 0x1.921fb54442d18p+0;
  return hw ? __ftl_atan2_hw(x, 1.0) : __ftl_atan2_sw(x, 1.0);
}
__FTL_FMA_DISPATCH(double, atan, (double x), (x), __ftl_atan_x(x, 1), __ftl_atan_x(x, 0))

__attribute__((always_inline)) static const double* __ftl_cbrtf_coeffs(void) {
  static const double t[112] = {
    0x1.55555555554ebp-2, -0x1.c71c71c678c0cp-4, 0x1.f9add2776de81p-5, -0x1.511e10aa964a7p-5, 0x1.ee44165937fa2p-6,
    -0x1.7c5c9e059345dp-6, 0x1.047f75e0aff14p-6, 0x1.5555554d1149ap-2, -0x1.c71c676fcb5bp-4, 0x1.f9ab127dc57ebp-5,
    -0x1.50ea8fd1d4c15p-5, 0x1.e9d68f28ced43p-6, -0x1.60e0e1e661311p-6, 0x1.716eca1d6e3bcp-7, 0x1.5555546377d45p-2,
    -0x1.c71bc1c6d49d2p-4, 0x1.f9924cc0ed24dp-5, -0x1.4fea3beb53b3bp-5, 0x1.de028a9a07b1bp-6,
    -0x1.3b090d2233524p-6, 0x1.0aeca34893785p-7, 0x1.55554dce9f649p-2, -0x1.c7188b34b98f8p-4, 0x1.f93e1af34af49p-5,
    -0x1.4d9a06be75c63p-5, 0x1.cb943f4f68992p-6, -0x1.139a685a5e3c4p-6, 0x1.88410674c6a5dp-8, 0x1.5555347d211c3p-2,
    -0x1.c70f2a4b1a5fap-4, 0x1.f88420e8602c3p-5, -0x1.49becfa4ed3ep-5, 0x1.b475cd9013162p-6, -0x1.dcfee1dd2f8efp-7,
    0x1.249bb51a1c498p-8, 0x1.5554f01b33dbap-2, -0x1.c6facb929dbf1p-4, 0x1.f73fb7861252ep-5, -0x1.4459a4a0071fap-5,
    0x1.9a8df2b504fc2p-6, -0x1.9a7ce3006d06ep-7, 0x1.ba9230918fa2ep-9, 0x1.55545c695db5fp-2, -0x1.c6d6089f20275p-4,
    0x1.f556e0ea80efp-5, -0x1.3d91372d083f4p-5, 0x1.7f66cff331f4p-6, -0x1.606a562491737p-7, 0x1.52e3e17c71069p-9,
    0x1.55534a879232ap-2, -0x1.c69b836998b84p-4, 0x1.f2bb26dac0e4cp-5, -0x1.359eed43716d7p-5, 0x1.64218cd824fbcp-6,
    -0x1.2e703e2e091e8p-7, 0x1.0677d9af6aad4p-9, 0x1.5551836bb5494p-2, -0x1.c64658c15353bp-4, 0x1.ef68517451a6ep-5,
    -0x1.2cc20a980dceep-5, 0x1.49843e0fad93ap-6, -0x1.03c59ccb68e54p-7, 0x1.9ad325dc7adcbp-10,
    0x1.554ecacb0d035p-2, -0x1.c5d2664026ffcp-4, 0x1.eb624796ba809p-5, -0x1.233803d19a535p-5, 0x1.300decb1c3c28p-6,
    -0x1.befe18031ec3dp-8, 0x1.449f5ee175c69p-10, 0x1.554ae1f5ae815p-2, -0x1.c53c6b14ff6b2p-4,
    0x1.e6b2d5127bb5bp-5, -0x1.19387336788a3p-5, 0x1.180955a6ab255p-6, -0x1.81696703ba369p-8,
    0x1.02cb36389bd79p-10, 0x1.55458a59f356ep-2, -0x1.c4820dd631ae9p-4, 0x1.e167af818bd15p-5,
    -0x1.0ef35f6f72e52p-5, 0x1.019c33b65e4ebp-6, -0x1.4d25bdd52d3a5p-8, 0x1.a008ae91f5936p-11,
    0x1.553e878eafee1p-2, -0x1.c3a1d0b2a3db2p-4, 0x1.db90d8ed9f89bp-5, -0x1.0490e20f1ae91p-5, 0x1.d9a5d1fc42fe3p-7,
    -0x1.20bf8227c2abfp-8, 0x1.50f8174cdb6e9p-11, 0x1.5535a0dedf1b1p-2, -0x1.c29afb8bd01a1p-4,
    0x1.d53f6371c1e27p-5, -0x1.f463209b433e2p-6, 0x1.b35222a17e44p-7, -0x1.f5efbf505e133p-9, 0x1.12e0e94e8586dp-11,
    0x1.552aa25e57bfdp-2, -0x1.c16d811e4acadp-4, 0x1.ce8489b47aa51p-5, -0x1.dfde7ff758ea8p-6, 0x1.901f43aac38c8p-7,
    -0x1.b581d07df5ad5p-9, 0x1.c3726535f1fc6p-12, 0x1.551d5d9b204d3p-2, -0x1.c019e328f8db1p-4,
    0x1.c7710f44fc3cep-5, -0x1.cbbbe25ea8ba4p-6, 0x1.6fe270088623dp-7, -0x1.7e6fc79733761p-9, 0x1.75077abf18d84p-12  };
  return t;
}
//@expand
#define __FTL_CBRTF_CORE(name, FMA)                                                                     \
  static float name(float x) {                                                                          \
    static const double cbrt2[3] = {1.0, 0x1.428a2f98d728bp0, 0x1.965fea53d6e3dp0};                     \
    unsigned xb = *(unsigned*)&x, xa = xb & 0x7fffffff;                                                 \
    if (__builtin_expect(x == 0.0f || xa >= 0x7f800000, 0)) return x + x;                               \
    double xd = (double)x;                                                                              \
    unsigned long db = *(unsigned long*)&xd;                                                            \
    unsigned xe = (unsigned)((db >> 52) & 0x7ff), oute = (xe / 3 + 682) | (xb >> 31) << 11;             \
    unsigned se = xe % 3;                                                                               \
    unsigned long xm = db & 0xfffffffffffffUL;                                                          \
    const double* c = __ftl_cbrtf_coeffs() + 7 * (unsigned)(xm >> 48);                                  \
    xm |= 0x3ff0000000000000UL;                                                                         \
    double dx = *(double*)&xm - 1.0, dx2 = dx * dx;                                                     \
    double c0 = FMA(dx, c[0], 1.0), c1 = FMA(dx, c[2], c[1]);                                           \
    double c2 = FMA(dx, c[4], c[3]), c3 = FMA(dx, c[6], c[5]);                                          \
    double r = FMA(dx2 * dx2, FMA(dx2, c3, c2), FMA(dx2, c1, c0)) * cbrt2[se];                          \
    unsigned long rm = *(unsigned long*)&r & 0xfffffffffffffUL;                                         \
    if (__builtin_expect(((rm + 8) & 0xfffffffffffUL) <= 16, 0))                                        \
      rm = (rm & 0xfffffffffffUL) <= 8 ? rm & 0xffffffffffffffe0UL : (rm & 0xffffffffffffffe0UL) + 0x20; \
    unsigned long rb = rm | (unsigned long)oute << 52;                                                  \
    return (float)*(double*)&rb;                                                                        \
  }
__FTL_CBRTF_CORE(__ftl_cbrtf_hw, __builtin_ftl_fma)
__FTL_CBRTF_CORE(__ftl_cbrtf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(float, cbrtf, (float x), (x), __ftl_cbrtf_hw(x), __ftl_cbrtf_sw(x))

static struct __ftl_d2 __ftl_asin_root(double a, int hw) {
  double sh = a * a, sl = hw ? __builtin_ftl_fma(a, a, -sh) : __FTL_SW_FMA(a, a, -sh);
  double t = 1.0 - sh, e = (1.0 - t) - sh, ul = e - sl;
  double s = t + ul, slo = ul - (s - t);
  struct __ftl_d2 r;
  r.hi = __builtin_sqrt(s);
  r.lo = ((hw ? __builtin_ftl_fma(-r.hi, r.hi, s) : __FTL_SW_FMA(-r.hi, r.hi, s)) + slo) / (2.0 * r.hi);
  return r;
}
static double __ftl_asin_x(double x, int hw) {
  unsigned long u = *(unsigned long*)&x, a = u & 0x7fffffffffffffffUL;
  if (a < 0x3e50000000000000UL) return __ftl_tiny(x);
  if (a >= 0x3ff0000000000000UL) {
    if (a == 0x3ff0000000000000UL) return x < 0 ? -0x1.921fb54442d18p0 : 0x1.921fb54442d18p0;
    return x != x ? x + x : __ftl_qnan_invalid();
  }
  double ax = fabs(x);
  struct __ftl_d2 c = __ftl_asin_root(ax, hw);
  struct __ftl_d2 r = hw ? __ftl_atan2_hw_dd(ax, 0.0, c.hi, c.lo) : __ftl_atan2_sw_dd(ax, 0.0, c.hi, c.lo);
  double v = r.hi + r.lo;
  return x < 0 ? -v : v;
}
static double __ftl_acos_x(double x, int hw) {
  unsigned long u = *(unsigned long*)&x, a = u & 0x7fffffffffffffffUL;
  if (a < 0x3c70000000000000UL) return 0x1.921fb54442d18p0;
  if (a >= 0x3ff0000000000000UL) {
    if (a == 0x3ff0000000000000UL) return x < 0 ? 0x1.921fb54442d18p1 : 0.0;
    return x != x ? x + x : __ftl_qnan_invalid();
  }
  double ax = fabs(x);
  struct __ftl_d2 c = __ftl_asin_root(ax, hw);
  struct __ftl_d2 r = hw ? __ftl_atan2_hw_dd(c.hi, c.lo, ax, 0.0) : __ftl_atan2_sw_dd(c.hi, c.lo, ax, 0.0);
  if (x > 0) return r.hi + r.lo;
  double h = 0x1.921fb54442d18p1 - r.hi;
  return h + ((0x1.1a62633145c07p-53 - r.lo) - ((h - 0x1.921fb54442d18p1) + r.hi));
}
__FTL_FMA_DISPATCH(double, asin, (double x), (x), __ftl_asin_x(x, 1), __ftl_asin_x(x, 0))
__FTL_FMA_DISPATCH(double, acos, (double x), (x), __ftl_acos_x(x, 1), __ftl_acos_x(x, 0))

//@expand
#define __FTL_CBRT_CORE(name, FMA)                                                                      \
  static double name(double x) {                                                                        \
    static const double e2m23[3] = {1.0, 0x1.428a2f98d728bp-1, 0x1.965fea53d6e3dp-2};                   \
    unsigned long xb = *(unsigned long*)&x, xa = xb & 0x7fffffffffffffffUL;                             \
    unsigned bias = 682; \
    if (__builtin_expect(xa < 0x0010000000000000UL || xa >= 0x7ff0000000000000UL, 0)) {                 \
      if (x == 0.0 || xa >= 0x7ff0000000000000UL) return x + x;                                         \
      x *= 0x1.0p60;                                                                                    \
      bias -= 20;                                                                                       \
      xb = *(unsigned long*)&x;                                                                         \
    }                                                                                                   \
    unsigned xe = (unsigned)((xb >> 52) & 0x7ff), oute = xe / 3 + bias, se = xe % 3;                    \
    unsigned long rb = (xb & 0xfffffffffffffUL) | 0x3ff0000000000000UL;                                 \
    unsigned long ab = (xb & 0x800fffffffffffffUL) | (unsigned long)(se + 1023) << 52;                  \
    double xr = *(double*)&rb, a = *(double*)&ab;                                                       \
    double xs = xr * xr;                                                                                \
    double c0 = FMA(xr, -0x1.b52bfebf110b3p2, 0x1.bc52aedead5c6p1);                                     \
    double c1 = FMA(xr, -0x1.de2db9e81cf87p2, 0x1.1d8d71d53d126p3);                                     \
    double c2 = FMA(xr, -0x1.5973c66ee6da7p0, 0x1.0154ca06153bdp2);                                     \
    double c3 = FMA(xr, -0x1.5e53d9ce41cb8p-6, 0x1.07bf6ac832552p-2);                                   \
    double p = FMA(xs * xs, FMA(xs, c3, c2), FMA(xs, c1, c0));                                          \
    double x0 = e2m23[se] * p;                                                                          \
    double ash = a * a, asl = FMA(a, a, -ash);                                                          \
    double x0sh = x0 * x0, x0sl = FMA(x0, x0, -x0sh);                                                   \
    double x03h = x0 * x0sh, x03l = FMA(x0, x0sl, FMA(x0, x0sh, -x03h));                                \
    double h0 = FMA(x03h, ash, -1.0) + FMA(x03l, ash, x03h * asl);                                      \
    double e0 = FMA(h0, FMA(h0, -0x1.61f9add3c0ca4p-3, 0x1.c71c71c71c71cp-3),                           \
                    -0x1.5555555555555p-2 - 0x1.0p-51);                                                 \
    double x0h0 = x0 * h0, x1l = x0h0 * e0;                                                             \
    double r1h = a * x0, r1l = FMA(a, x1l, FMA(a, x0, -r1h));                                           \
    double lower = r1h + r1l, upper = r1h + FMA(x0h0, 2.0 * 0x1.0p-51 * a, r1l), r;                     \
    if (__builtin_expect(upper == lower, 1))                                                            \
      r = lower;                                                                                        \
    else {                                                                                              \
      double x1 = x0 + (e0 + 0x1.0p-51) * x0h0;                                                         \
      double x1sh = x1 * x1, x1sl = FMA(x1, x1, -x1sh);                                                 \
      double x13h = x1 * x1sh, x13l = FMA(x1, x1sl, FMA(x1, x1sh, -x13h));                              \
      double h1 = FMA(x13h, ash, -1.0) + FMA(x13l, ash, x13h * asl);                                    \
      double e1 = h1 * (x1 * -0x1.5555555555555p-2);                                                    \
      double x2h = x1 + e1, x2l = e1 - (x2h - x1);                                                      \
      double r2h = a * x2h, r2l = FMA(a, x2l, FMA(a, x2h, -r2h));                                       \
      r = r2h + r2l;                                                                                    \
    }                                                                                                   \
    unsigned long rr = *(unsigned long*)&r - 0x3ff0000000000000UL + ((unsigned long)oute << 52);        \
    return *(double*)&rr;                                                                               \
  }
__FTL_CBRT_CORE(__ftl_cbrt_hw, __builtin_ftl_fma)
__FTL_CBRT_CORE(__ftl_cbrt_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(double, cbrt, (double x), (x), __ftl_cbrt_hw(x), __ftl_cbrt_sw(x))

//@expand
#define __FTL_HYPOT_CORE(name, FMA)                                                                         \
  static double name(double x, double y) {                                                              \
    unsigned long xa = *(unsigned long*)&x & 0x7fffffffffffffffUL, ya = *(unsigned long*)&y & 0x7fffffffffffffffUL; \
    unsigned long a = xa >= ya ? xa : ya, b = xa >= ya ? ya : xa;                                       \
    double xs = x, ys = y, back = 1.0;                                                                  \
    int scaled = 0;                                                                                     \
    if (__builtin_expect(a >= (500UL + 1023) << 52, 0)) {                                               \
      if (a >= 0x7ff0000000000000UL) {                                                                  \
        int qs = (xa > 0x7ff0000000000000UL && !(xa & 0x8000000000000UL))                               \
                 || (ya > 0x7ff0000000000000UL && !(ya & 0x8000000000000UL)); \
        if (!qs && (xa == 0x7ff0000000000000UL || ya == 0x7ff0000000000000UL)) return __builtin_inf();     \
        return x + y;                                                                                   \
      }                                                                                                 \
      if (a - b >= 54UL << 52) return *(double*)&a + *(double*)&b;                                      \
      xs *= 0x1.0p-600, ys *= 0x1.0p-600, back = 0x1.0p600, scaled = 1;                                 \
    } else if (__builtin_expect(b < (1023UL - 400) << 52, 0)) {                                         \
      if (b == 0) return *(double*)&a;                                                                 \
      if (a - b >= 54UL << 52) return __ftl_tiny(*(double*)&a + *(double*)&b);                          \
      xs *= 0x1.0p600, ys *= 0x1.0p600, back = 0x1.0p-600, scaled = 1;                                  \
    } else if (__builtin_expect(a - b >= 54UL << 52, 0))                                                \
      return *(double*)&a + *(double*)&b;                                                               \
    double xh = xs * xs, xl = FMA(xs, xs, -xh), yh = ys * ys, yl = FMA(ys, ys, -yh);                    \
    double ah = xh > yh ? xh : yh, bh = xh > yh ? yh : xh;                                              \
    double sh = ah + bh, sl = (bh - (sh - ah)) + (xl + yl);                                             \
    double rh = __builtin_sqrt(sh), rinv = 0.5 / rh;                                                    \
    double qh = rh * rh, ql = FMA(rh, rh, -qh);                                                         \
    double rl = ((sl - ql) - (qh - sh)) * rinv, r = rh + rl;                                             \
    if (__builtin_expect(!scaled, 1)) return r;                                                         \
    if (r >= 0x1.0p+424) return __ftl_oflow(0);                                                         \
    if (back > 1.0 || r * back >= 0x1p-1022) return r * back;                                         \
    double t = rh * back, d = (rh - t * 0x1p600) + rl; \
    return __ftl_tiny(d > 0x1p-475 ? t + 0x1p-1074 : d < -0x1p-475 ? t - 0x1p-1074 : t);               \
  }
__FTL_HYPOT_CORE(__ftl_hypot_hw, __builtin_ftl_fma)
__FTL_HYPOT_CORE(__ftl_hypot_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(double, hypot, (double x, double y), (x, y), __ftl_hypot_hw(x, y), __ftl_hypot_sw(x, y))

//@expand
#define __FTL_ASINF_CORE(name, FMA)                                                                         \
  static double name##_eval(double s) {                                                                 \
    double s4 = s * s;                                                                                  \
    double c0 = FMA(s, 0x1.333333336fd5bp-4, 0x1.555555555538p-3);                                     \
    double c1 = FMA(s, 0x1.f1c72c66896dep-6, 0x1.6db6db41ce4bcp-5);                                     \
    double c2 = FMA(s, 0x1.1c6c111de4074p-6, 0x1.6e89f0a0ac64bp-6);                                     \
    double c3 = FMA(s, 0x1.8ed60a3e6dd19p-7, 0x1.c6fa84b5699acp-7);                                     \
    double c4 = FMA(s, 0x1.405213cd1ef46p-6, 0x1.ab3a090750049p-8);                                     \
    double c5 = FMA(s, 0x1.05985a32a9045p-5, -0x1.0a5a381f73f65p-6);                                    \
    double s8 = s4 * s4, d0 = FMA(s4, c1, c0), d1 = FMA(s4, c3, c2), d2 = FMA(s4, c5, c4);               \
    return FMA(s8, FMA(s8, d2, d1), d0);                                                                \
  }                                                                                                     \
  static float name(float x, int cosine) {                                                              \
    unsigned xb = *(unsigned*)&x, xa = xb & 0x7fffffff, neg = xb >> 31;                                 \
    if (!cosine && xa < 0x3f04471d) {                                                                   \
      if (__builtin_expect(xa < 0x39e89768, 0)) return __ftl_tinyf(x); \
      double xd = (double)x, s = xd * xd;                                                               \
      return (float)FMA(xd * s, name##_eval(s), xd);                                                    \
    }                                                                                                   \
    if (cosine && xa <= 0x3f000000) {                                                                   \
      double xd = (double)x;                                                                            \
      if (xa < 0x3a800000) return (float)FMA(-0x1.5555555555555p-3 * xd, xd * xd, 0x1.921fb54442d18p0 - xd); \
      double s = xd * xd;                                                                               \
      return (float)FMA(-(xd * s), name##_eval(s), 0x1.921fb54442d18p0 - xd);                           \
    }                                                                                                   \
    if (__builtin_expect(xa >= 0x3f800000, 0)) {                                                        \
      if (xa == 0x3f800000) return cosine ? (neg ? (float)__ftl_opaque(0x1.921fb54442d18p+1) : 0.0f)  \
                                          : (float)(x * 0x1.921fb54442d18p0);                           \
      return x != x ? x + x : (float)__ftl_qnan_invalid();                                              \
    }                                                                                                   \
    unsigned ab = xa;                                                                                   \
    double u = FMA(-0.5, (double)*(float*)&ab, 0.5), r = __builtin_sqrt(u);                             \
    if (!cosine) {                                                                                      \
      double sg = neg ? 2.0 : -2.0, c1 = sg * r;                                                        \
      return (float)FMA(c1 * u, name##_eval(u), FMA(sg, -0x1.921fb54442d18p-1, c1));                    \
    }                                                                                                   \
    double cv = 2.0 * r, v = FMA(cv * u, name##_eval(u), cv);                                           \
    return (float)(neg ? 0x1.921fb54442d18p+1 - v : v);                                                 \
  }
__FTL_ASINF_CORE(__ftl_asinf_hw, __builtin_ftl_fma)
__FTL_ASINF_CORE(__ftl_asinf_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(float, asinf, (float x), (x), __ftl_asinf_hw(x, 0), __ftl_asinf_sw(x, 0))
__FTL_FMA_DISPATCH(float, acosf, (float x), (x), __ftl_asinf_hw(x, 1), __ftl_asinf_sw(x, 1))

static const double __ftl_hy_exp2_tab[64] = {
  0x1p+0, 0x0p+0, 0x1.059b0d3158574p+0, 0x1.d73e2a475b464p-55, 0x1.0b5586cf9890fp+0, 0x1.8a62e4adc610ap-54,
  0x1.11301d0125b51p+0, -0x1.6c51039449b3cp-54, 0x1.172b83c7d517bp+0, -0x1.19041b9d78a78p-55, 0x1.1d4873168b9aap+0,
  0x1.e016e00a2643dp-54, 0x1.2387a6e756238p+0, 0x1.9b07eb6c70572p-54, 0x1.29e9df51fdee1p+0, 0x1.612e8afad124fp-55,
  0x1.306fe0a31b715p+0, 0x1.6f46ad23182e5p-55, 0x1.371a7373aa9cbp+0, -0x1.63aeabf42eadfp-54, 0x1.3dea64c123422p+0,
  0x1.ada0911f09eb9p-55, 0x1.44e086061892dp+0, 0x1.89b7a04ef8101p-59, 0x1.4bfdad5362a27p+0, 0x1.d4397afec42e1p-56,
  0x1.5342b569d4f82p+0, -0x1.07abe1db13cb4p-55, 0x1.5ab07dd485429p+0, 0x1.6324c054647aep-54, 0x1.6247eb03a5585p+0,
  -0x1.383c17e40b496p-54, 0x1.6a09e667f3bcdp+0, -0x1.bdd3413b26455p-54, 0x1.71f75e8ec5f74p+0, -0x1.16e4786887a9ap-55,
  0x1.7a11473eb0187p+0, -0x1.41577ee04992bp-55, 0x1.82589994cce13p+0, -0x1.d4c1dd41532d9p-54, 0x1.8ace5422aa0dbp+0,
  0x1.6e9f156864b29p-54, 0x1.93737b0cdc5e5p+0, -0x1.75fc781b57ed4p-57, 0x1.9c49182a3f09p+0, 0x1.c7c46b071f2bcp-56,
  0x1.a5503b23e255dp+0, -0x1.d2f6edb8d41dep-54, 0x1.ae89f995ad3adp+0, 0x1.7a1cd345dcc83p-54, 0x1.b7f76f2fb5e47p+0,
  -0x1.5584f7e54ac4cp-56, 0x1.c199bdd85529cp+0, 0x1.11065895048e4p-55, 0x1.cb720dcef9069p+0, 0x1.503cbd1e949ep-56,
  0x1.d5818dcfba487p+0, 0x1.2ed02d75b37p-55, 0x1.dfc97337b9b5fp+0, -0x1.1a5cd4f184b5cp-54, 0x1.ea4afa2a490dap+0,
  -0x1.e9c23179c2894p-54, 0x1.f50765b6e454p+0, 0x1.9d3e12dd8a18ap-54};
static const double __ftl_hy_ex[8] = {
  0x1p-1, 0x1.5555555555555p-3, 0x1.5555555555555p-5, 0x1.1111111111111p-7, 0x1.6c16c16c16c17p-10,
  0x1.a01a01a01a01ap-13, 0x1.a01a01a01a01ap-16, 0x1.71de3a556c734p-19};
union __ftl_hy_bits { double d; unsigned long u; };
static double __ftl_hy_p2(int e) {
  union __ftl_hy_bits b = {.u = (unsigned long)(e + 1023) << 52};
  return b.d;
}
static double __ftl_hy_ldexp(double v, int e) {
  if (e > 1023) return v * __ftl_hy_p2(e - 1023) * 0x1p1023;
  if (e < -1022) return v * 0x1p-600 * __ftl_hy_p2(e + 600);
  return v * __ftl_hy_p2(e);
}
struct __ftl_hy_red { int n; double rh, rs; };
static struct __ftl_hy_red __ftl_hy_reduce(double a, double b) {
  double nd = __builtin_round(a * 0x1.71547652b82fep+5);
  double t = a - nd * 0x1.62e42fefap-6, u = b - nd * 0x1.cf79abc9e3b3ap-45;
  double rh = t + u, v = rh - t, rl = (t - (rh - v)) + (u - v);
  double p = __ftl_hy_ex[7];
  for (int i = 6; i >= 0; i--) p = __builtin_fma(p, rh, __ftl_hy_ex[i]);
  double q = rh * rh * p;
  struct __ftl_hy_red r = {(int)nd, rh, rl + (q + rl * (rh + q))};
  return r;
}
static double __ftl_hy_exp(double a, double b, int* k, double* lo) {
  struct __ftl_hy_red r = __ftl_hy_reduce(a, b);
  int j = r.n & 31;
  double th = __ftl_hy_exp2_tab[2 * j], tl = __ftl_hy_exp2_tab[2 * j + 1];
  double eh = 1 + r.rh, el = ((1 - eh) + r.rh) + r.rs;
  double mh = th * eh, ml = __builtin_fma(th, eh, -mh) + (th * el + tl * eh), h = mh + ml;
  *lo = ml - (h - mh);
  *k = (r.n - j) / 32;
  return h;
}
static double __ftl_hy_log(double a, double b, double* lo) {
  double y = log(a), ml;
  int k;
  double mh = __ftl_hy_exp(y, 0, &k, &ml);
  double d = (__ftl_hy_ldexp(a, -k) - mh) - ml + __ftl_hy_ldexp(b, -k);
  *lo = d / mh;
  return y;
}
static double __ftl_hy_log1p(double t, double* lo) {
  double y = log1p(t), uh, ul;
  struct __ftl_hy_red r = __ftl_hy_reduce(y, 0);
  if (r.n == 0) {
    uh = r.rh, ul = r.rs;
  } else {
    int k;
    double ml, mh = __ftl_hy_exp(y, 0, &k, &ml);
    mh = __ftl_hy_ldexp(mh, k), ml = __ftl_hy_ldexp(ml, k);
    uh = mh - 1, ul = ((mh - uh) - 1) + ml;
  }
  *lo = ((t - uh) - ul) / (1 + t);
  return y;
}
static double __ftl_hy_round_scaled(double h, double l, int e) {
  double r = __ftl_hy_ldexp(h + l, e);
  if (__builtin_fabs(r) >= 0x1p-1022) return r;
  __ftl_force_eval(__ftl_opaque(0x1p-1022) * 0x1p-1022);
  double a = __ftl_opaque(0x1.8p-53);
  if (1 + a == 1 || -1 - a == -1) return r;
  double d = (h - __ftl_hy_ldexp(r, -e)) + l;
  if (__builtin_fabs(d) > 0.5 * __ftl_hy_ldexp(0x1p-1074, -e)) r += __builtin_copysign(0x1p-1074, d);
  return r;
}
static const double __ftl_hy_sinh_c[7] = {
  0x1.5555555555555p-3, 0x1.1111111111111p-7, 0x1.a01a01a01a01ap-13, 0x1.71de3a556c734p-19, 0x1.ae64567f544e4p-26,
  0x1.6124613a86d09p-33, 0x1.ae7f3e733b81fp-41};
static const double __ftl_hy_tanh_c[13] = {
  -0x1.5555555555555p-2, 0x1.1111111111111p-3, -0x1.ba1ba1ba1ba1cp-5, 0x1.664f4882c10fap-6, -0x1.226e355e6c23dp-7,
  0x1.d6d3d0e157dep-9, -0x1.7da36452b75e3p-10, 0x1.3558248036744p-11, -0x1.f57d7734d1664p-13, 0x1.967e18afcafadp-14,
  -0x1.497d8eea25259p-15, 0x1.0b132d39a605p-16, -0x1.b0f72d3ee24e9p-18};
static const double __ftl_hy_asinh_c[11] = {
  -0x1.5555555555555p-3, 0x1.3333333333333p-4, -0x1.6db6db6db6db7p-5, 0x1.f1c71c71c71c7p-6, -0x1.6e8ba2e8ba2e9p-6,
  0x1.1c4ec4ec4ec4fp-6, -0x1.c99999999999ap-7, 0x1.7a87878787878p-7, -0x1.3fde50d79435ep-7, 0x1.12ef3cf3cf3cfp-7,
  -0x1.df3bd37a6f4dfp-8};
static const double __ftl_hy_acosh_c[13] = {
  -0x1.5555555555555p-4, 0x1.3333333333333p-6, -0x1.6db6db6db6db7p-8, 0x1.f1c71c71c71c7p-10, -0x1.6e8ba2e8ba2e9p-11,
  0x1.1c4ec4ec4ec4fp-12, -0x1.c99999999999ap-14, 0x1.7a87878787878p-15, -0x1.3fde50d79435ep-16, 0x1.12ef3cf3cf3cfp-17,
  -0x1.df3bd37a6f4dfp-19, 0x1.a6863d70a3d71p-20, -0x1.782dda12f684cp-21};
static const double __ftl_hy_atanh_c[11] = {
  0x1.5555555555555p-2, 0x1.999999999999ap-3, 0x1.2492492492492p-3, 0x1.c71c71c71c71cp-4, 0x1.745d1745d1746p-4,
  0x1.3b13b13b13b14p-4, 0x1.1111111111111p-4, 0x1.e1e1e1e1e1e1ep-5, 0x1.af286bca1af28p-5, 0x1.8618618618618p-5,
  0x1.642c8590b2164p-5};
static double __ftl_hy_odd(double x, const double* c, int n) {
  double y = x * x, p = c[n - 1];
  for (int i = n - 2; i >= 0; i--) p = __builtin_fma(p, y, c[i]);
  return x + x * (y * p);
}
static double __ftl_hy_tiny(double x, double d) {
  double ax = __builtin_fabs(x);
  if (ax >= 0x1p-960) return x + x * __ftl_opaque(d);
  if (ax >= 0x1p-1022) {
    volatile double v = __ftl_opaque(1.0) + 0x1p-60;
    (void)v;
  }
  return __ftl_tiny(x);
}
static void __ftl_hy_pair(double ax, double* A, double* Al, double* B, double* Bl) {
  int k;
  double l, h = __ftl_hy_exp(ax, 0, &k, &l), ih = 1 / h, il = (__builtin_fma(-ih, h, 1) - ih * l) * ih;
  *A = __ftl_hy_ldexp(h, k), *Al = __ftl_hy_ldexp(l, k), *B = __ftl_hy_ldexp(ih, -k), *Bl = __ftl_hy_ldexp(il, -k);
}
static double __ftl_hy_half_exp(double ax, double s) {
  int k;
  double l, h = __ftl_hy_exp(ax, 0, &k, &l), r = __ftl_hy_ldexp(s * h + s * l, k - 1);
  if (__builtin_isinf(r)) errno = 34;
  return r;
}
double sinh(double x) {
  double ax = __builtin_fabs(x), s = __builtin_copysign(1.0, x);
  if (x != x) return x + x;
  if (ax > 711) {
    if (ax == __builtin_inf()) return x;
    return errno = 34, __ftl_oflow(x < 0);
  }
  if (ax < 0x1p-28) return __ftl_hy_tiny(x, 0x1p-60);
  if (ax < 0.25) return __ftl_hy_odd(x, __ftl_hy_sinh_c, 7);
  if (ax >= 22) return __ftl_hy_half_exp(ax, s);
  double A, Al, B, Bl;
  __ftl_hy_pair(ax, &A, &Al, &B, &Bl);
  double dh = A - B, v = dh - A, dl = ((A - (dh - v)) - (B + v)) + (Al - Bl);
  return s * 0.5 * dh + s * 0.5 * dl;
}
double cosh(double x) {
  double ax = __builtin_fabs(x);
  if (x != x) return x + x;
  if (ax > 711) {
    if (ax == __builtin_inf()) return ax;
    return errno = 34, __ftl_oflow(0);
  }
  if (ax < 0x1p-26) return ax < 0x1p-60 ? 1 : 1 + __ftl_opaque(0x1p-60);
  if (ax >= 22) return __ftl_hy_half_exp(ax, 1);
  double A, Al, B, Bl;
  __ftl_hy_pair(ax, &A, &Al, &B, &Bl);
  double dh = A + B, v = dh - A, dl = ((A - (dh - v)) + (B - v)) + (Al + Bl);
  return 0.5 * dh + 0.5 * dl;
}
double tanh(double x) {
  double ax = __builtin_fabs(x), s = __builtin_copysign(1.0, x);
  if (x != x) return x + x;
  if (ax == __builtin_inf()) return s;
  if (ax >= 22) return s - s * __ftl_opaque(0x1p-60);
  if (ax < 0x1p-28) return __ftl_hy_tiny(x, -0x1p-60);
  if (ax < 0.25) return __ftl_hy_odd(x, __ftl_hy_tanh_c, 13);
  int k;
  double l, h = __ftl_hy_exp(2 * ax, 0, &k, &l), A = __ftl_hy_ldexp(h, k), Al = __ftl_hy_ldexp(l, k);
  double nh = A - 1, nl = ((A - nh) - 1) + Al, dh = A + 1, dl = ((A - dh) + 1) + Al;
  double q = nh / dh, ql = (__builtin_fma(-q, dh, nh) + nl - q * dl) / dh;
  return s * q + s * ql;
}
static double __ftl_hy_log2x(double ax, double c, double s) {
  const double __ftl_hy_ln2_h = 0x1.62e42fefa39efp-1, __ftl_hy_ln2_l = 0x1.abc9e3b39803ep-56;
  double l, y = __ftl_hy_log(ax, 0, &l), h = y + __ftl_hy_ln2_h, v = h - y;
  l += ((y - (h - v)) + (__ftl_hy_ln2_h - v)) + (__ftl_hy_ln2_l + (ax < 0x1p500 ? c / ax / ax : 0));
  return s * h + s * l;
}
double asinh(double x) {
  double ax = __builtin_fabs(x), s = __builtin_copysign(1.0, x);
  if (x != x || ax == __builtin_inf()) return x + x;
  if (ax < 0x1p-28) return __ftl_hy_tiny(x, -0x1p-60);
  if (ax < 0.125) return __ftl_hy_odd(x, __ftl_hy_asinh_c, 11);
  if (ax >= 0x1p26) return __ftl_hy_log2x(ax, 0.25, s);
  double p = ax * ax, pe = __builtin_fma(ax, ax, -p), qh = p + 1, v = qh - p, ql = ((p - (qh - v)) + (1 - v)) + pe;
  double r = __builtin_sqrt(qh), rl = (__builtin_fma(-r, r, qh) + ql) / (2 * r), ah = ax + r, al = ((r - ah) + ax) + rl;
  double l, y = __ftl_hy_log(ah, al, &l);
  return s * y + s * l;
}
double acosh(double x) {
  if (x != x) return x + x;
  if (x < 1) return errno = 33, __ftl_qnan_invalid();
  if (x == __builtin_inf()) return x;
  double t = x - 1;
  if (t < 0.0625) {
    if (t == 0) return 0;
    double u = 2 * t, sh = __builtin_sqrt(u), sl = __builtin_fma(-sh, sh, u) / (2 * sh), p = __ftl_hy_acosh_c[12];
    for (int i = 11; i >= 0; i--) p = __builtin_fma(p, t, __ftl_hy_acosh_c[i]);
    double w = t * p;
    return sh + (sh * w + (sl + sl * w));
  }
  if (x >= 0x1p26) return __ftl_hy_log2x(x, -0.25, 1);
  double p = x * x, pe = __builtin_fma(x, x, -p), qh = p - 1, ql = ((p - qh) - 1) + pe;
  double r = __builtin_sqrt(qh), rl = (__builtin_fma(-r, r, qh) + ql) / (2 * r), ah = x + r, al = ((x - ah) + r) + rl;
  double l, y = __ftl_hy_log(ah, al, &l);
  return y + l;
}
double atanh(double x) {
  double ax = __builtin_fabs(x), s = __builtin_copysign(1.0, x);
  if (x != x) return x + x;
  if (ax > 1) return errno = 33, (x - x) / (x - x);
  if (ax == 1) return errno = 34, s / __ftl_opaque(0.0);
  if (ax < 0x1p-28) return __ftl_hy_tiny(x, 0x1p-60);
  if (ax < 0.125) return __ftl_hy_odd(x, __ftl_hy_atanh_c, 11);
  double nh = 1 + ax, nl = (1 - nh) + ax, dh = 1 - ax, dl = ((1 - dh) - ax);
  double q = nh / dh, ql = (__builtin_fma(-q, dh, nh) + nl - q * dl) / dh;
  double l, y = __ftl_hy_log(q, ql, &l);
  return s * 0.5 * y + s * 0.5 * l;
}
double log10(double x) {
  if (x != x) return x + x;
  if (x < 0) return errno = 33, __ftl_qnan_invalid();
  if (x == 0) return errno = 34, -1 / __ftl_opaque(0.0);
  if (x == __builtin_inf()) return x;
  if (x == 1) return 0;
  double l, y = (x > 0x1.ep-1 && x < 0x1.1p0) ? __ftl_hy_log1p(x - 1, &l) : __ftl_hy_log(x, 0, &l);
  const double ih = 0x1.bcb7b1526e50ep-2, il = 0x1.95355baaafad4p-57;
  double ph = y * ih, pl = __builtin_fma(y, ih, -ph) + (y * il + l * ih);
  if (x >= 10 && x <= 1e22) {
    double n = __builtin_round(ph), p = 1;
    if (__builtin_fabs(ph - n) < 1e-9) {
      for (int i = 0; i < (int)n; i++) p *= 10;
      if (p == x) return n;
    }
  }
  return ph + pl;
}
double remainder(double x, double y) {
  if (x != x || y != y) return x * y;
  if (isinf(x) || y == 0) return (x * y) / (x * y);
  if (isinf(y)) return x;
  double p = fabs(y), a = fabs(x);
  int odd = 0;
  if (p <= 0x1.fffffffffffffp+1022) a = fmod(a, p + p);
  if (a >= p) a -= p, odd = 1;
  if (a > p - a || (a == p - a && odd)) a -= p;
  if (a == 0) a = 0.0;
  return signbit(x) ? -a : a;
}

__attribute__((always_inline)) static const double* __ftl_exp2_mid1(void) {
  static const double t[128] = {
    0, 0x1p0, -0x1.19083535b085dp-56, 0x1.02c9a3e778061p0, 0x1.d73e2a475b465p-55, 0x1.059b0d3158574p0,
    0x1.186be4bb284ffp-57, 0x1.0874518759bc8p0, 0x1.8a62e4adc610bp-54, 0x1.0b5586cf9890fp0, 0x1.03a1727c57b53p-59,
    0x1.0e3ec32d3d1a2p0, -0x1.6c51039449b3ap-54, 0x1.11301d0125b51p0, -0x1.32fbf9af1369ep-54, 0x1.1429aaea92dep0,
    -0x1.19041b9d78a76p-55, 0x1.172b83c7d517bp0, 0x1.e5b4c7b4968e4p-55, 0x1.1a35beb6fcb75p0, 0x1.e016e00a2643cp-54,
    0x1.1d4873168b9aap0, 0x1.dc775814a8495p-55, 0x1.2063b88628cd6p0, 0x1.9b07eb6c70573p-54, 0x1.2387a6e756238p0,
    0x1.2bd339940e9d9p-55, 0x1.26b4565e27cddp0, 0x1.612e8afad1255p-55, 0x1.29e9df51fdee1p0, 0x1.0024754db41d5p-54,
    0x1.2d285a6e4030bp0, 0x1.6f46ad23182e4p-55, 0x1.306fe0a31b715p0, 0x1.32721843659a6p-54, 0x1.33c08b26416ffp0,
    -0x1.63aeabf42eae2p-54, 0x1.371a7373aa9cbp0, -0x1.5e436d661f5e3p-56, 0x1.3a7db34e59ff7p0,
    0x1.ada0911f09ebcp-55, 0x1.3dea64c123422p0, -0x1.ef3691c309278p-58, 0x1.4160a21f72e2ap0, 0x1.89b7a04ef80dp-59,
    0x1.44e086061892dp0, 0x1.3c1a3b69062fp-56, 0x1.486a2b5c13cdp0, 0x1.d4397afec42e2p-56, 0x1.4bfdad5362a27p0,
    -0x1.4b309d25957e3p-54, 0x1.4f9b2769d2ca7p0, -0x1.07abe1db13cadp-55, 0x1.5342b569d4f82p0,
    0x1.9bb2c011d93adp-54, 0x1.56f4736b527dap0, 0x1.6324c054647adp-54, 0x1.5ab07dd485429p0, 0x1.ba6f93080e65ep-54,
    0x1.5e76f15ad2148p0, -0x1.383c17e40b497p-54, 0x1.6247eb03a5585p0, -0x1.bb60987591c34p-54, 0x1.6623882552225p0,
    -0x1.bdd3413b26456p-54, 0x1.6a09e667f3bcdp0, -0x1.bbe3a683c88abp-57, 0x1.6dfb23c651a2fp0,
    -0x1.16e4786887a99p-55, 0x1.71f75e8ec5f74p0, -0x1.0245957316dd3p-54, 0x1.75feb564267c9p0,
    -0x1.41577ee04992fp-55, 0x1.7a11473eb0187p0, 0x1.05d02ba15797ep-56, 0x1.7e2f336cf4e62p0,
    -0x1.d4c1dd41532d8p-54, 0x1.82589994cce13p0, -0x1.fc6f89bd4f6bap-54, 0x1.868d99b4492edp0,
    0x1.6e9f156864b27p-54, 0x1.8ace5422aa0dbp0, 0x1.5cc13a2e3976cp-55, 0x1.8f1ae99157736p0, -0x1.75fc781b57ebcp-57,
    0x1.93737b0cdc5e5p0, -0x1.d185b7c1b85d1p-54, 0x1.97d829fde4e5p0, 0x1.c7c46b071f2bep-56, 0x1.9c49182a3f09p0,
    -0x1.359495d1cd533p-54, 0x1.a0c667b5de565p0, -0x1.d2f6edb8d41e1p-54, 0x1.a5503b23e255dp0,
    0x1.0fac90ef7fd31p-54, 0x1.a9e6b5579fdbfp0, 0x1.7a1cd345dcc81p-54, 0x1.ae89f995ad3adp0, -0x1.2805e3084d708p-57,
    0x1.b33a2b84f15fbp0, -0x1.5584f7e54ac3bp-56, 0x1.b7f76f2fb5e47p0, 0x1.23dd07a2d9e84p-55, 0x1.bcc1e904bc1d2p0,
    0x1.11065895048ddp-55, 0x1.c199bdd85529cp0, 0x1.2884dff483cadp-54, 0x1.c67f12e57d14bp0, 0x1.503cbd1e949dbp-56,
    0x1.cb720dcef9069p0, -0x1.cbc3743797a9cp-54, 0x1.d072d4a07897cp0, 0x1.2ed02d75b3707p-55, 0x1.d5818dcfba487p0,
    0x1.c2300696db532p-54, 0x1.da9e603db3285p0, -0x1.1a5cd4f184b5cp-54, 0x1.dfc97337b9b5fp0, 0x1.39e8980a9cc8fp-55,
    0x1.e502ee78b3ff6p0, -0x1.e9c23179c2893p-54, 0x1.ea4afa2a490dap0, 0x1.dc7f486a4b6bp-54, 0x1.efa1bee615a27p0,
    0x1.9d3e12dd8a18bp-54, 0x1.f50765b6e454p0, 0x1.74853f3a5931ep-55, 0x1.fa7c1819e90d8p0  };
  return t;
}
__attribute__((always_inline)) static const double* __ftl_exp2_mid2(void) {
  static const double t[128] = {
    0, 0x1p0, 0x1.ae8e38c59c72ap-54, 0x1.000b175effdc7p0, -0x1.7b5d0d58ea8f4p-58, 0x1.00162f3904052p0,
    0x1.4115cb6b16a8ep-54, 0x1.0021478e11ce6p0, -0x1.d7c96f201bb2fp-55, 0x1.002c605e2e8cfp0, 0x1.84711d4c35e9fp-54,
    0x1.003779a95f959p0, -0x1.0484245243777p-55, 0x1.0042936faa3d8p0, -0x1.4b237da2025f9p-54, 0x1.004dadb113dap0,
    -0x1.5e00e62d6b30dp-56, 0x1.0058c86da1c0ap0, 0x1.a1d6cedbb9481p-54, 0x1.0063e3a559473p0,
    -0x1.4acf197a00142p-54, 0x1.006eff583fc3dp0, -0x1.eaf2ea42391a5p-57, 0x1.007a1b865a8cap0,
    0x1.da93f90835f75p-56, 0x1.0085382faef83p0, -0x1.6a79084ab093cp-55, 0x1.00905554425d4p0, 0x1.86364f8fbe8f8p-54,
    0x1.009b72f41a12bp0, -0x1.82e8e14e3110ep-55, 0x1.00a6910f3b6fdp0, -0x1.4f6b2a7609f71p-55, 0x1.00b1afa5abcbfp0,
    -0x1.e1a258ea8f71bp-56, 0x1.00bcceb7707ecp0, 0x1.4362ca5bc26f1p-56, 0x1.00c7ee448ee02p0, 0x1.095a56c919d02p-54,
    0x1.00d30e4d0c483p0, -0x1.406ac4e81a645p-57, 0x1.00de2ed0ee0f5p0, 0x1.b5a6902767e09p-54, 0x1.00e94fd0398ep0,
    -0x1.91b2060859321p-54, 0x1.00f4714af41d3p0, 0x1.427068ab22306p-55, 0x1.00ff93412315cp0, 0x1.c1d0660524e08p-54,
    0x1.010ab5b2cbd11p0, -0x1.e7bdfb3204be8p-54, 0x1.0115d89ff3a8bp0, 0x1.843aa8b9cbbc6p-55, 0x1.0120fc089ff63p0,
    -0x1.34104ee7edae9p-56, 0x1.012c1fecd613bp0, -0x1.2b6aeb6176892p-56, 0x1.0137444c9b5b5p0,
    0x1.a8cd33b8a1bb3p-56, 0x1.01426927f5278p0, 0x1.2edc08e5da99ap-56, 0x1.014d8e7ee8d2fp0, 0x1.57ba2dc7e0c73p-55,
    0x1.0158b4517bb88p0, 0x1.b61299ab8cdb7p-54, 0x1.0163da9fb3335p0, -0x1.90565902c5f44p-54, 0x1.016f0169949edp0,
    0x1.70fc41c5c2d53p-55, 0x1.017a28af25567p0, 0x1.4b9a6e145d76cp-54, 0x1.018550706ab62p0, -0x1.008eff5142bf9p-56,
    0x1.019078ad6a19fp0, -0x1.77669f033c7dep-54, 0x1.019ba16628de2p0, -0x1.09bb78eeead0ap-54, 0x1.01a6ca9aac5f3p0,
    0x1.371231477ece5p-54, 0x1.01b1f44af9f9ep0, 0x1.5e7626621eb5bp-56, 0x1.01bd1e77170b4p0, -0x1.bc72b100828a5p-54,
    0x1.01c8491f08f08p0, -0x1.ce39cbbab8bbep-57, 0x1.01d37442d507p0, 0x1.16996709da2e2p-55, 0x1.01de9fe280ac8p0,
    -0x1.c11f5239bf535p-55, 0x1.01e9cbfe113efp0, 0x1.e1d4eb5edc6b3p-55, 0x1.01f4f8958c1c6p0, -0x1.afb99946ee3fp-54,
    0x1.020025a8f6a35p0, -0x1.8f06d8a148a32p-54, 0x1.020b533856324p0, -0x1.2bf310fc54eb6p-55, 0x1.02168143b0281p0,
    -0x1.c95a035eb4175p-54, 0x1.0221afcb09e3ep0, -0x1.491793e46834dp-54, 0x1.022cdece68c4fp0,
    -0x1.3e8d0d9c49091p-56, 0x1.02380e4dd22adp0, -0x1.314aa16278aa3p-54, 0x1.02433e494b755p0,
    0x1.48daf888e9651p-55, 0x1.024e6ec0da046p0, 0x1.56dc8046821f4p-55, 0x1.02599fb483385p0, 0x1.45b42356b9d47p-54,
    0x1.0264d1244c719p0, -0x1.082ef51b61d7ep-56, 0x1.027003103b10ep0, 0x1.2106ed0920a34p-56, 0x1.027b357854772p0,
    -0x1.fd4cf26ea5d0fp-54, 0x1.0286685c9e059p0, -0x1.09f8775e78084p-54, 0x1.02919bbd1d1d8p0,
    0x1.64cbba902ca27p-58, 0x1.029ccf99d720ap0, 0x1.4383ef231d207p-54, 0x1.02a803f2d170dp0, 0x1.4a47a505b3a47p-54,
    0x1.02b338c811703p0, 0x1.e47120223467fp-54, 0x1.02be6e199c811p0  };
  return t;
}
//@expand
#define __FTL_EXPM1_CORE(name, FMA)                                                                         \
  static struct __ftl_d2 name##_mul(struct __ftl_d2 a, struct __ftl_d2 b) {                             \
    struct __ftl_d2 r;                                                                                  \
    r.hi = a.hi * b.hi;                                                                                 \
    r.lo = FMA(a.lo, b.hi, FMA(a.hi, b.lo, FMA(a.hi, b.hi, -r.hi)));                                    \
    return r;                                                                                           \
  }                                                                                                     \
  static struct __ftl_d2 name##_madd(struct __ftl_d2 a, struct __ftl_d2 b, struct __ftl_d2 c) {         \
    struct __ftl_d2 p = name##_mul(a, b), r;                                                            \
    double h = c.hi + p.hi, l = p.hi - (h - c.hi) + (c.lo + p.lo);                                      \
    r.hi = h + l, r.lo = l - (r.hi - h);                                                                \
    return r;                                                                                           \
  }                                                                                                     \
  static double name##_special(double x) {                                                              \
    unsigned long u = *(unsigned long*)&x, a = u & 0x7fffffffffffffffUL;                                \
    if (a <= 0x3ca0000000000000UL) return a ? __ftl_tiny(x) : x;  \
    if (u >= 0xc042b708872320e2UL) {                                                                    \
      if (a > 0x7ff0000000000000UL) return x + x;                                                       \
      if (a == 0x7ff0000000000000UL) return -1.0;                                                       \
      return __ftl_opaque(-1.0) + 0x1p-60;  \
    }                                                                                                   \
    if (u < 0x7ff0000000000000UL) return __ftl_oflow(0);                                                \
    return x + x;                                                                                       \
  }                                                                                                     \
  static double name(double x) {                                                                        \
    unsigned long u = *(unsigned long*)&x;                                                              \
    int neg = (int)(u >> 63);                                                                           \
    if (__builtin_expect(u >= 0xc042b708872320e2UL || (u <= 0xbca0000000000000UL && u >= 0x40862e42fefa39f0UL) \
                             || u <= 0x3ca0000000000000UL, 0))                                          \
      return name##_special(x);                                                                         \
    double tmp = FMA(x, 0x1.71547652b82fep+0, 0x1.800000004p21);                                       \
    int k = (int)(*(unsigned long*)&tmp >> 19);                                                         \
    double kd = (double)k;                                                                              \
    unsigned i1 = (k >> 6) & 0x3f, i2 = k & 0x3f;                                                       \
    int hi = k >> 12;                                                                                   \
    struct __ftl_d2 m1 = {__ftl_exp2_mid1()[2 * i1], __ftl_exp2_mid1()[2 * i1 + 1]};                    \
    struct __ftl_d2 m2 = {__ftl_exp2_mid2()[2 * i2], __ftl_exp2_mid2()[2 * i2 + 1]};                    \
    struct __ftl_d2 em = name##_mul(m1, m2), hp;                                                        \
    int oe = hi < 1023 ? 1023 - hi : 1;                                                                 \
    unsigned long ob = 0x8000000000000000UL | (unsigned long)oe << 52;                                  \
    double one = *(double*)&ob; \
    if (neg) hp.hi = one + em.hi, hp.lo = em.hi - (hp.hi - one);                                        \
    else hp.hi = em.hi + one, hp.lo = one - (hp.hi - em.hi);                                            \
    hp.lo += em.lo;                                                                                     \
    double lh = FMA(kd, -0x1.62e42ffp-13, x);                                                           \
    double dx = FMA(kd, 0x1.718432a1b0e26p-47, lh);                                                     \
    double ml = dx * em.hi;                                                                             \
    double p = FMA(dx * dx, FMA(dx, 0x1.5555555555555p-5, 0x1.5555555555555p-3), FMA(dx, 0.5, 1.0));   \
    double lo = FMA(p, ml, hp.lo);                                                                      \
    unsigned long eb = 0x3c08000000000000UL + (neg ? (unsigned long)(-hi) << 52 : 0);                   \
    double err = *(double*)&eb, up = hp.hi + (lo + err), dn = hp.hi + (lo - err), r;                    \
    if (__builtin_expect(up == dn, 1))                                                                  \
      r = up;                                                                                           \
    else {                                                                                              \
      double t1 = FMA(kd, -0x1.62e42ffp-13, x), t2 = kd * 0x1.718432ap-47, t3 = kd * 0x1.b0e2633fe0685p-79; \
      struct __ftl_d2 d, q;                                                                             \
      d.hi = t1 + t2, d.lo = t2 - (d.hi - t1) + t3;                                                     \
      q.hi = 0x1.a01a01a01a01ap-13, q.lo = 0x1.a01a01a01a01ap-73;                                       \
      static const double c[12] = {-0x1.f49f49f49f49fp-65, 0x1.6c16c16c16c17p-10, 0x1.1111111111111p-63, \
                                   0x1.1111111111111p-7, 0x1.5555555555555p-59, 0x1.5555555555555p-5,   \
                                   0x1.5555555555555p-57, 0x1.5555555555555p-3, 0, 0x1p-1, 0, 0x1p0};   \
      for (int j = 0; j < 12; j += 2) {                                                                 \
        struct __ftl_d2 cj = {c[j], c[j + 1]};                                                          \
        q = name##_madd(d, q, cj);                                                                      \
      }                                                                                                 \
      struct __ftl_d2 rr = name##_madd(name##_mul(em, d), q, hp);                                       \
      r = rr.hi + rr.lo;                                                                                \
    }                                                                                                   \
    unsigned long rb = *(unsigned long*)&r + ((unsigned long)(long)hi << 52);                           \
    return *(double*)&rb;                                                                               \
  }
__FTL_EXPM1_CORE(__ftl_expm1_hw, __builtin_ftl_fma)
__FTL_EXPM1_CORE(__ftl_expm1_sw, __FTL_SW_FMA)
__FTL_FMA_DISPATCH(double, expm1, (double x), (x), __ftl_expm1_hw(x), __ftl_expm1_sw(x))

double log1p(double x) {
  if (x != x) return x + x;
  if (x <= -1.0) return x == -1.0 ? -1.0 / __ftl_opaque(0.0) : __ftl_qnan_invalid();
  double a = fabs(x);
  if (a < 0x1p-54) return __ftl_tiny(x);
  if (x == __builtin_inf()) return x;
  double u = 1.0 + x, lo = a > 1.0 ? (x - u) + 1.0 : (1.0 - u) + x;
  double y = log(u) + lo / u;
  if (y > 700.0) return y;
  return y - (expm1(y) - x) / (1.0 + x);
}
