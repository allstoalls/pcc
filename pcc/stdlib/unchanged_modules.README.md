# Modules copied from CPython unchanged

These files are CPython 3.15.3's own. What CPython writes in C below them is
a Python port here: `_codecs`, `_multibytecodec` and the `_codecs_*` modules
of the East Asian codecs, `binascii`, `unicodedata`, `_weakref`, `_hashlib`,
`_blake2` and the `_md5`, `_sha1`, `_sha2` and `_sha3` modules, `zlib`,
`_bz2`, `_lzma` and `_zstd`. `hashlib` itself is pcc's, because CPython's
writes functions with `exec`. A program holds the single-byte codecs as
tables (`_codec_tables`, `_codec_fallback`), so their `encodings.<name>`
modules are not here.

| File | Bytes | SHA-256 |
| --- | --- | --- |
| `Lib/_markupbase.py` | 14695 | `01046da4883344a898fb1261a0805a7ab1bae371e95ade31311ac03b43b33c98` |
| `Lib/_py_warnings.py` | 32810 | `cee96b0b1d025884d88904b84f3c1982910693dcf84ef41920f7359435c86694` |
| `Lib/_strptime.py` | 36884 | `19929250bbd4494d586343214961c035a935fcc6f46352ce88390f460d9b8ee3` |
| `Lib/_weakrefset.py` | 3962 | `2dd7cb459d654fe78b00c5c47ee8e786c037ee77763304603f5e976dd62cbf81` |
| `Lib/base64.py` | 19446 | `93319e370390777e2b0a14dcb02b53d61e1bc83719c088e760eb5ab74eafa978` |
| `Lib/bz2.py` | 11845 | `ecbba72ba4e8b36a8552d3fc972c8c504bb7fae3b8e4b5bce40ba6ebd718fa93` |
| `Lib/calendar.py` | 32396 | `af59a85ff831a28bc9d37b0fabcd260b198e55b09db32fb170536f0e2f8daf1c` |
| `Lib/cmd.py` | 15411 | `2412ce55bbaa0be0bb33e11e3a13735160194e674a7d88a262da708ee00e4d7f` |
| `Lib/codecs.py` | 36991 | `716da79139552c976258be940d524544636dc0a47d83e8b8c16fe5d230f96d9e` |
| `Lib/colorsys.py` | 4062 | `65e3dfbf7bad61d4d7d7731a69dd7e75a347fd350d91327a51010a94e6fd2f1d` |
| `Lib/configparser.py` | 57307 | `833ab776ea575dc42f3a2278844eb440cf07c8999a66bf140f5a473f0954d95c` |
| `Lib/filecmp.py` | 10652 | `f895d4defb64409dd31f860e8af58f3d2877bfc17aed4f93217d1417c791c28a` |
| `Lib/fileinput.py` | 15717 | `c28f39e002286c3e822e7a0767d2db0a04613d5ec4f65599bccf29654a4dff3b` |
| `Lib/fnmatch.py` | 6791 | `ce582bc266922e4c682e2a85d72095124430a6bf58716c6f2537103480eae742` |
| `Lib/getopt.py` | 8091 | `f42eecb0e854a89b0c08d4c8c10930b49fbde0baea2bfcce9b23e797b7d10a38` |
| `Lib/getpass.py` | 16196 | `552d0cc52dd52855df4248af36e3744123cca3a0f25991856d25024a7fce6ee7` |
| `Lib/gettext.py` | 21784 | `5883d7898b8b0600bdc817ac054b54612e19659485f6cb3ddfc42a912ad45ffd` |
| `Lib/graphlib.py` | 12482 | `905c5e625e19dd472d4e960518f51e640b7ee44788cab81cad5bc4a9baaa011b` |
| `Lib/gzip.py` | 27745 | `6a9f2ca536b1db70a773427952aee435a35fe8a8f4703facabe256918750e1c8` |
| `Lib/hmac.py` | 10399 | `534223e79f40ea3907652809850c7f8a4254d2e9816a10ff623a5abe75b0f397` |
| `Lib/io.py` | 4736 | `1b75584d4efcc612dc0db2ae98619408276585a106f0544879edb5e25b55430a` |
| `Lib/locale.py` | 87460 | `95fcbdfe551ee96930369721788a07b3f707e8bf381a69345dd3c31fb925475e` |
| `Lib/lzma.py` | 13463 | `4ac31098514566f93903177acfa39a4b3e7d895a13cbc19c4e81d6cd449fc0cd` |
| `Lib/mimetypes.py` | 27655 | `0e4233cbc6001d55527adf7c7ab87e7d53a3905f839661fb5a108e7cc5b41c64` |
| `Lib/netrc.py` | 7154 | `665f4535ebee3e8ddb90b1a149bfe78005c1eeab8c4c42c75324d9033f2e6e51` |
| `Lib/nturl2path.py` | 2818 | `2d367c4edde6bdbb85c32a20afaec5a49b3979e8c423896fb41144f04e362f1b` |
| `Lib/numbers.py` | 11769 | `e5e73beba4a7674bd5e9a881a202d403a0c3e2b59af4181699155ea4827a7561` |
| `Lib/optparse.py` | 60217 | `632248c623b68e40332762c27712154ec25cd34d3965a53e2d2f3286e89a10b3` |
| `Lib/pty.py` | 5212 | `655814df6302412a3991305d05a301e0a2514d1363b7465a30898513a53bddfc` |
| `Lib/quopri.py` | 7159 | `744ae69027b180e7155b8be70ea2bb264c2358f7ea4e3af986a215d4c743390f` |
| `Lib/reprlib.py` | 8064 | `b04872e10d76252e44eae50cc785eb0fe478491afc4d7f0825a93f82b2eaba5f` |
| `Lib/sched.py` | 6351 | `56588f00a68ef953014f41baf36e0dbb7ed7793f8aa883ebcb1a8bd3787c06a6` |
| `Lib/secrets.py` | 1984 | `277000574358a6ecda4bb40e73332ae81a3bc1c8e1fa36f50e5c6a7d4d3f0f17` |
| `Lib/shlex.py` | 13756 | `aeda1c54188363d907654a19d338e5961416ebec2e2f506afab19be61ada8120` |
| `Lib/shutil.py` | 61000 | `3a4cc738847635a2f8b11e0723103e8f843dbea7fd19c722e56c2b9a613575bc` |
| `Lib/stat.py` | 6753 | `f83dea46958993c0e4b2a83b7d635d79a60c999b15805649195337eff774ba18` |
| `Lib/stringprep.py` | 27004 | `8af662ca53f21d5f29f4ddaf8866d62472f1368b3ca6d422aff7b8c10b460a9e` |
| `Lib/tabnanny.py` | 11761 | `e3c2709ad9673217a16dd63f38494037faed614711b718cec2079c1885bd674c` |
| `Lib/tarfile.py` | 123255 | `f5bcac71ef3ffff786a92fabe16dfd93b9ef9497a39d2843ebecb99179fdaa26` |
| `Lib/textwrap.py` | 19382 | `7f05d89c983f5aa8cefcff707a9cc561ed60c51fc8a68e2e3ab61cc6dfa84544` |
| `Lib/timeit.py` | 14642 | `70b6223460556d89eb9455f8c79d8c8d3de993189f31e3e586621d4f7e2465a3` |
| `Lib/tokenize.py` | 23365 | `3253bdce27b31649cc31c04e9bae6a74f5a59abd89077153f405aa77c792dfcb` |
| `Lib/tty.py` | 2035 | `1ab5e5e047130b310355e907a3306178299b9f2044fb526ac63bd116e9a16d2b` |
| `Lib/types.py` | 11744 | `9343ae6ff9c982d6b0a017f1a2750a11f478dfe2298ab3d73e51f98b88f4ca58` |
| `Lib/warnings.py` | 1966 | `142225786de63c593f1c9abdacf5b4fc0b05dd847f6bed0ebb4b4aa2d4d93b02` |
| `Lib/wave.py` | 25114 | `880bdd3146b6a4a54a34b0f03412e8aba0f3ffd18d746773bbd4f34ae9f0fa0e` |
| `Lib/weakref.py` | 17893 | `2526b21ff722b7ad6defd5df81bf32889e3f08c52cdc11cc24d6cdae9e5417b3` |
| `Lib/webbrowser.py` | 30148 | `723aa8f2cfe4838d3710a448e821c7863caaf98f699e078a51a2c47f07a4f3cd` |
| `Lib/zipapp.py` | 8722 | `5509b095419623128ba2378ceb8bd823d395516be928198a070a240be9873715` |
| `Lib/compression/__init__.py` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `Lib/compression/bz2.py` | 60 | `0179b1d941eb89941776a5a4a92108c2680cc3b9da614998ca5e621617ce8bf8` |
| `Lib/compression/gzip.py` | 64 | `20c9914eeadab67976d460979f111c0679f6c515ad2430df605a592bac71f7e8` |
| `Lib/compression/lzma.py` | 64 | `b9c1d0a5a84f0af8c022db06732a2a9331186cb1fc589123ab39d53525491352` |
| `Lib/compression/zlib.py` | 64 | `421ce16560784b698eeda5052235308e80807889847393845eeec9ffc4f4f7d7` |
| `Lib/encodings/__init__.py` | 5916 | `849a5e31effe6c647b6d526b92f2f063a67fac36e7750267f721f15e3693de08` |
| `Lib/encodings/aliases.py` | 18396 | `b831396bf208ed70dd74498c582f2313d6a43f7e8e6cf01c163673a90ebdd310` |
| `Lib/encodings/ascii.py` | 1248 | `578aa1173f7cc60dad2895071287fe6182bd14787b3fbf47a6c7983dfe3675e3` |
| `Lib/encodings/base64_codec.py` | 1533 | `cf9ac7a464f541492486241d1b4bf33e37b45c6499275cc4d69c5a8e564e5976` |
| `Lib/encodings/big5.py` | 1019 | `98fac6f86a20dd05da197e2058176ebfd47edee7074c3248f5f48fe0fb672d7c` |
| `Lib/encodings/big5hkscs.py` | 1039 | `21d051a00fb5c6a86ba187e0c50e811d659ce00991fd5f5b408f71ebb2ef0f16` |
| `Lib/encodings/bz2_codec.py` | 2249 | `1181a2a89102a2b1d2b2f1f4473236d5d1ececdd0be8fdaa498a3dbe21a185ab` |
| `Lib/encodings/charmap.py` | 2084 | `1b8b5fdb36ce3becc62a6115ed904a17083949ec8aaef5a80f7078cec232f43b` |
| `Lib/encodings/cp932.py` | 1023 | `99748e28113d2d49f5d666b49b78accd2c6e10a7852f7dd6dece9b5b71aa83c4` |
| `Lib/encodings/cp949.py` | 1023 | `950a7d29467ce0590b4a1137830d43d88d8f20e4035dcaaa8b2a5c3c3f1de962` |
| `Lib/encodings/cp950.py` | 1023 | `27811178b450731fc955b1247656a605d04e5ee98e0d585e4596b94b703a27f6` |
| `Lib/encodings/euc_jis_2004.py` | 1051 | `9fa426cd9f17629f6320700ed18baa94839304cf1bcabbee7edb501747dc055d` |
| `Lib/encodings/euc_jisx0213.py` | 1051 | `e28315910da20218dae8b7d5becd81de1e283dfd8b0415a4980d67065de73a0b` |
| `Lib/encodings/euc_jp.py` | 1027 | `b453a439787b0efa031e43416a7d852a6be705c985e1200693eb96d87ea79cdc` |
| `Lib/encodings/euc_kr.py` | 1027 | `633a1a5504bfad04b1ec9c96d44d4ebb3bb99066a218318e7d67d866e20887a6` |
| `Lib/encodings/gb18030.py` | 1031 | `6c10b4dc49bc63724e539137ede6936304fcca1c97c28d16d89f381e10849521` |
| `Lib/encodings/gb2312.py` | 1027 | `3d2d567d8d079b78f3f3b566ed52ad2f38af61bf832b7dc28858b0039a032d6b` |
| `Lib/encodings/gbk.py` | 1015 | `eff9b8cbc9ad2ef2e10e96afa83d3db1f775ea044aed275b7a35574ae0d8645b` |
| `Lib/encodings/hex_codec.py` | 1508 | `fc5f0a31b59efe990b86efb98936769f33dd91d912ce55b49a5a4cfc516cd047` |
| `Lib/encodings/hz.py` | 1011 | `025a9531e3046e52d3e039c0be04f9a5a74651d7683a13c7c7ebd4c7dfb5996a` |
| `Lib/encodings/idna.py` | 13315 | `1999184eda1e9ce4617dfe60d48eaf9afc856747c66c760256789d166a6d691e` |
| `Lib/encodings/iso2022_jp.py` | 1053 | `461a0e7f72eccb8b29f351c4e7926cfbda58e0edd6d0770bd82e0b36c5febe77` |
| `Lib/encodings/iso2022_jp_1.py` | 1061 | `63bacad13a979a5519fcaa4f1e1e07b2c7415005167fac3a689408c7d886fabd` |
| `Lib/encodings/iso2022_jp_2.py` | 1061 | `5d4248181548b0fc89a9f5ee9cf52ebecb235708ba87d47896ad14130884ef9f` |
| `Lib/encodings/iso2022_jp_2004.py` | 1073 | `b4d1468bcd608b46f38cb0c6ef115510dcf9aa0f71e590792f407efc6e165164` |
| `Lib/encodings/iso2022_jp_3.py` | 1061 | `3aceaa5661909de14e2861d864443b8472460ce39b99cce5c6965346d47aa5ac` |
| `Lib/encodings/iso2022_jp_ext.py` | 1069 | `f4c9ed8f3031995faa224bcb10153d2b6144944477d1f27d1a6cc4a879fac34c` |
| `Lib/encodings/iso2022_kr.py` | 1053 | `1c86362e17944f0bcf68db02f4995bdeea605867795fff7ab4079073f96705e4` |
| `Lib/encodings/johab.py` | 1023 | `9586615917afd3d848c1c4328656603b2834af6115f2aec932fccc935e1a60fb` |
| `Lib/encodings/latin_1.py` | 1264 | `b75503e532a27c636477396c855209ff5f3036536d2a4bede0a576c89382b60c` |
| `Lib/encodings/punycode.py` | 7643 | `3c89c0d87227daf0cb3eb988a30e3ebbe8c282ea46e8282c2b52d01dbe2155d0` |
| `Lib/encodings/quopri_codec.py` | 1525 | `502a213c34c05a94ed063ee03f47680bd6efbb35036e06fb4dc809bf398cfa64` |
| `Lib/encodings/raw_unicode_escape.py` | 1332 | `fa6328486b8f5a5cbd10e377e80adb8cf94acbbe19c38b4e1bf708d831a80a3a` |
| `Lib/encodings/rot_13.py` | 2448 | `14767f475acdc0bf48e6272280dd15b80efaecafb93c06be21136f83dd1ee7e4` |
| `Lib/encodings/shift_jis.py` | 1039 | `ad4ac50ebf58294304e412cc0f1b12980988dd6edc414e4110029c0a1abbe966` |
| `Lib/encodings/shift_jis_2004.py` | 1059 | `d21c5930f21063ea78fea3b0f76dfb8fd92858d2a4a200064a52126a43dd1a99` |
| `Lib/encodings/shift_jisx0213.py` | 1059 | `2c8d0b93bb36edf31c1236b1b4d1c0008553868bd2fc9137570115b96b834f2e` |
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
| `Lib/compression/_common/__init__.py` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
| `Lib/compression/_common/_streams.py` | 8902 | `c09f01c7bec582849c0c7b3b35d67bd68ee61938d5d70be25c33821da19c0f76` |
| `Lib/compression/zstd/__init__.py` | 8597 | `ebba0072efbdc07a7c4a9ea31d3314824d463e494609b248f44c939ab9dd2180` |
| `Lib/compression/zstd/_zstdfile.py` | 12325 | `84da3160987a2ee10f3b99813a68e70f16ec42a52612fef32581eb628aabc720` |
| `Lib/html/__init__.py` | 4775 | `923d82d821e75e8d235392c10c145ab8587927b3faf9c952bbd48081eebd8522` |
| `Lib/html/entities.py` | 75512 | `d9c65fb2828dbc1f3e399058a341d51e9375ec5bca95a8e92599c41bd5b78bde` |
| `Lib/html/parser.py` | 23058 | `5c5ed245889135564e75dfed9a47aeb6b4d3e5a2e9614d918a986767e3747539` |
| `Lib/urllib/parse.py` | 51074 | `178fce6bb504b9e544ac22015778554234c63865d94374913f988bb731e0d825` |
| `Lib/zipfile/__init__.py` | 92928 | `210a63aaad3105c3c8d22cbe4abd6690407f3f9e220ab01eba232436a7394316` |
| `Lib/zipfile/__main__.py` | 58 | `e418cdbb27adf0063e3cec28179ac6b7bdb6ac743bb49d157f450551fcf38be2` |
| `Lib/zipfile/_path/__init__.py` | 12002 | `fee319dde0f23390fa0fb549dffd88f186cd227ec1cab91e213325c88ac8e630` |
| `Lib/zipfile/_path/_functools.py` | 789 | `2d9aeab7a6eed08e1bc7101b0ec36cd3b7dbe5a779fc835d1b583349d8532eff` |
| `Lib/zipfile/_path/glob.py` | 3314 | `d84da9b313d40544a87657a0ea2f9cf719416fd3c3450724c5d2dde5b475d2b5` |

The Python Software Foundation license and the upstream license notices are
in [`tokenize.LICENSE.txt`](tokenize.LICENSE.txt).

`tests/python/test_native_library_ports.py` checks the digests and compares
programs that use all of them, compiled, with CPython.
