# Modules copied from CPython unchanged

These files are CPython 3.15.3's own. What CPython writes in C below them is
a Python port here: `_codecs`, `binascii`, `_hashlib`, `_blake2` and the
`_md5`, `_sha1`, `_sha2` and `_sha3` modules. `hashlib` itself is pcc's,
because CPython's writes functions with `exec`. A program holds the
single-byte codecs as tables (`_codec_tables`, `_codec_fallback`), so their
`encodings.<name>` modules are not here.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/base64.py` | 19446 | `93319e370390777e2b0a14dcb02b53d61e1bc83719c088e760eb5ab74eafa978` |
| `Lib/codecs.py` | 36991 | `716da79139552c976258be940d524544636dc0a47d83e8b8c16fe5d230f96d9e` |
| `Lib/colorsys.py` | 4062 | `65e3dfbf7bad61d4d7d7731a69dd7e75a347fd350d91327a51010a94e6fd2f1d` |
| `Lib/getopt.py` | 8091 | `f42eecb0e854a89b0c08d4c8c10930b49fbde0baea2bfcce9b23e797b7d10a38` |
| `Lib/graphlib.py` | 12482 | `905c5e625e19dd472d4e960518f51e640b7ee44788cab81cad5bc4a9baaa011b` |
| `Lib/hmac.py` | 10399 | `534223e79f40ea3907652809850c7f8a4254d2e9816a10ff623a5abe75b0f397` |
| `Lib/nturl2path.py` | 2818 | `2d367c4edde6bdbb85c32a20afaec5a49b3979e8c423896fb41144f04e362f1b` |
| `Lib/optparse.py` | 60217 | `632248c623b68e40332762c27712154ec25cd34d3965a53e2d2f3286e89a10b3` |
| `Lib/quopri.py` | 7159 | `744ae69027b180e7155b8be70ea2bb264c2358f7ea4e3af986a215d4c743390f` |
| `Lib/reprlib.py` | 8064 | `b04872e10d76252e44eae50cc785eb0fe478491afc4d7f0825a93f82b2eaba5f` |
| `Lib/sched.py` | 6351 | `56588f00a68ef953014f41baf36e0dbb7ed7793f8aa883ebcb1a8bd3787c06a6` |
| `Lib/secrets.py` | 1984 | `277000574358a6ecda4bb40e73332ae81a3bc1c8e1fa36f50e5c6a7d4d3f0f17` |
| `Lib/encodings/__init__.py` | 5916 | `849a5e31effe6c647b6d526b92f2f063a67fac36e7750267f721f15e3693de08` |
| `Lib/encodings/aliases.py` | 18396 | `b831396bf208ed70dd74498c582f2313d6a43f7e8e6cf01c163673a90ebdd310` |
| `Lib/encodings/ascii.py` | 1248 | `578aa1173f7cc60dad2895071287fe6182bd14787b3fbf47a6c7983dfe3675e3` |
| `Lib/encodings/base64_codec.py` | 1533 | `cf9ac7a464f541492486241d1b4bf33e37b45c6499275cc4d69c5a8e564e5976` |
| `Lib/encodings/bz2_codec.py` | 2249 | `1181a2a89102a2b1d2b2f1f4473236d5d1ececdd0be8fdaa498a3dbe21a185ab` |
| `Lib/encodings/charmap.py` | 2084 | `1b8b5fdb36ce3becc62a6115ed904a17083949ec8aaef5a80f7078cec232f43b` |
| `Lib/encodings/hex_codec.py` | 1508 | `fc5f0a31b59efe990b86efb98936769f33dd91d912ce55b49a5a4cfc516cd047` |
| `Lib/encodings/idna.py` | 13315 | `1999184eda1e9ce4617dfe60d48eaf9afc856747c66c760256789d166a6d691e` |
| `Lib/encodings/latin_1.py` | 1264 | `b75503e532a27c636477396c855209ff5f3036536d2a4bede0a576c89382b60c` |
| `Lib/encodings/punycode.py` | 7643 | `3c89c0d87227daf0cb3eb988a30e3ebbe8c282ea46e8282c2b52d01dbe2155d0` |
| `Lib/encodings/quopri_codec.py` | 1525 | `502a213c34c05a94ed063ee03f47680bd6efbb35036e06fb4dc809bf398cfa64` |
| `Lib/encodings/raw_unicode_escape.py` | 1332 | `fa6328486b8f5a5cbd10e377e80adb8cf94acbbe19c38b4e1bf708d831a80a3a` |
| `Lib/encodings/rot_13.py` | 2448 | `14767f475acdc0bf48e6272280dd15b80efaecafb93c06be21136f83dd1ee7e4` |
| `Lib/encodings/undefined.py` | 1301 | `0e1e3e7c1dbc4690b71494099541e73de23c9010a54b6822f3867aec35a74a62` |
| `Lib/encodings/unicode_escape.py` | 1304 | `507e7ca8f18df639fd823d7cc23ce4028a3550ceefdfa40b3c76f81d1a94531d` |
| `Lib/encodings/utf_16.py` | 5280 | `08437559c8d255a5ba1449c1c75beaa62b0834fe4259d161ecf8699381e4c8e1` |
| `Lib/encodings/utf_16_be.py` | 1037 | `3357196f3fa52433326a6626880e34964e00c5570aee50e9a0a0a7c6d86f6e4f` |
| `Lib/encodings/utf_16_le.py` | 1037 | `3aedaf3eb49769282daef1eaedfd4fa1c31fe5eebeff67fe2307c89dc2e2fd80` |
| `Lib/encodings/utf_32.py` | 5175 | `6c235e377e1e277cde5f684cee6f6f8da4c73d153a21891df0cb834f17cd2b6f` |
| `Lib/encodings/utf_32_be.py` | 930 | `cbba20e1f6d0879c7c4293446c371a9f79e7c90bf3c78a77a9b8fc72b18915dd` |
| `Lib/encodings/utf_32_le.py` | 930 | `9134b91047d85b442898d59effe23e7e0cf4167ca341ae31119a731dbf880a7b` |
| `Lib/encodings/utf_7.py` | 946 | `9ff32314f4f1fa074f206bbf7fdb851504e5313128636d73b4bf75b886e4a87d` |
| `Lib/encodings/utf_8.py` | 1005 | `ba0cac060269583523ca9506473a755203037c57d466a11aa89a30a5f6756f3d` |
| `Lib/encodings/utf_8_sig.py` | 4133 | `1ef3da8d8aa08149e7f274dc64dbfce2155da812e5258ca8e8f832428d3b5c2d` |
| `Lib/encodings/uu_codec.py` | 2846 | `587d63e669a8f399ee7d5b12ec80a69472ca7e3ce96d851a5d8f76e6779b1963` |
| `Lib/encodings/zlib_codec.py` | 2204 | `6ef01e8d3a5fe1cc52f7b5ae008df12f1dbce7304111bf8d4758f1bfc0115759` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` checks the digests and compares a
program that uses all of them, compiled, with CPython.
