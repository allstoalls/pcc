# Native Python execution compared with CPython

darwin arm64, CPython 3.15.3. 5 measured rounds of 16 batches after warmup.
259 of 259 cases matched at every size. 0 groups failed. 0 groups were unmeasured.

PCC emits self-backed programs. pcc0 runs the compiler on CPython. pcc1 runs the native compiler. The ratios below divide native loop time by CPython loop time. Smaller is faster. These medians locate bottlenecks. Use separate controlled trials for changes.

- pcc0 had a lower median at all three sizes in 49 of 259 measured cases.
- pcc1 had a lower median at all three sizes in 49 of 259 measured cases.

## Input revisions

This is the December 28, 2026 baseline before the next round of fixes.
The short revisions identify local build snapshots. Fingerprints below
identify the inputs independently of the later integration commits.
The workloads and runner are from `bdeed4ff7`. The self-hosted macOS arm64
compiler was built from `2bb9a08cf`. Its Stage1 and Stage2 images were byte
identical. The shared runtime and pcc0 source are from `d1cc7a81c`, including
the class-tag exhaustion fix. All program images link only to libSystem.
The table covers only the measured cases.
Each group used the same settings, compiler image and runtime archive.
Cold compilation timings are individual observations.

## Slower pcc1 programs

Both time columns and the difference are ns per iteration at 1024. Only the first table is ranked by that size. Small differences may be noise.

### Slower at 1024 (198)

Rank | Case | Ratio at 1024 | Ratio at 256 | Ratio at 64 | pcc1 ns | CPython ns | Extra ns
---: | --- | ---: | ---: | ---: | ---: | ---: | ---:
1 | `python.stdlib.unicode-lookup` | 218.1165 | 221.8558 | 219.7025 | 52932.70 | 242.68 | +52690.02
2 | `core.builtin.sentinel` | 154.6173 | 158.6977 | 153.2104 | 8112.36 | 52.47 | +8059.89
3 | `core.builtin.super` | 62.3688 | 62.5043 | 59.3841 | 2426.93 | 38.91 | +2388.01
4 | `core.builtin.eval` | 46.3513 | 46.8518 | 40.1042 | 4292.15 | 92.60 | +4199.55
5 | `core.async.generator` | 46.0631 | 44.9701 | 47.6703 | 5089.34 | 110.49 | +4978.86
6 | `python.lexical.template-strings` | 45.2917 | 45.1305 | 44.6405 | 4739.08 | 104.63 | +4634.44
7 | `core.builtin.exec` | 40.5770 | 39.1455 | 32.0377 | 4593.11 | 113.19 | +4479.91
8 | `core.exception.except-star` | 39.4175 | 39.0659 | 39.5780 | 61339.39 | 1556.15 | +59783.24
9 | `core.async.generator-send-close` | 33.0910 | 34.0200 | 34.3690 | 28024.04 | 846.88 | +27177.16
10 | `python.classes.list-set-bases` | 26.0866 | 26.2711 | 26.3836 | 20221.33 | 775.16 | +19446.17
11 | `python.typing.namedtuple-fields` | 22.7098 | 22.7474 | 23.4124 | 12911.23 | 568.53 | +12342.69
12 | `python.stdlib.utility-templates` | 20.6285 | 19.9471 | 20.6369 | 63255.44 | 3066.40 | +60189.03
13 | `core.builtin.frozendict` | 19.3645 | 19.7393 | 18.7088 | 1932.98 | 99.82 | +1833.16
14 | `core.data-model.context-suppress` | 18.8133 | 18.7290 | 18.9771 | 3545.81 | 188.47 | +3357.34
15 | `core.builtin.input` | 17.9312 | 17.5196 | 17.6745 | 4382.79 | 244.42 | +4138.36
16 | `core.builtin.compile` | 17.9304 | 17.6922 | 18.5360 | 58311.77 | 3252.12 | +55059.65
17 | `python.classes.int-float-subclasses` | 17.6402 | 17.8719 | 17.7741 | 7110.55 | 403.09 | +6707.46
18 | `core.builtin.aiter` | 17.1133 | 17.7208 | 15.2750 | 798.36 | 46.65 | +751.70
19 | `python.stdlib.xml` | 16.4434 | 16.4476 | 16.4895 | 1230589.15 | 74838.01 | +1155751.14
20 | `core.builtin.print` | 15.9422 | 14.7012 | 15.5088 | 2392.98 | 150.10 | +2242.88
21 | `python.classes.bytes-subclasses` | 15.4702 | 15.4242 | 15.3111 | 4715.71 | 304.82 | +4410.88
22 | `core.async.with` | 15.0849 | 14.9688 | 14.6129 | 4506.00 | 298.71 | +4207.29
23 | `core.async.for` | 14.7571 | 14.7876 | 13.8126 | 1265.67 | 85.77 | +1179.90
24 | `core.async.suspend` | 14.1275 | 14.1359 | 14.5800 | 2317.98 | 164.08 | +2153.90
25 | `python.types.generic-alias-and-union` | 13.8539 | 13.6684 | 13.5673 | 62029.51 | 4477.41 | +57552.11
26 | `core.async.await` | 13.2269 | 13.6950 | 13.3675 | 804.85 | 60.85 | +744.00
27 | `core.builtin.anext` | 12.4783 | 12.7999 | 12.2924 | 2282.41 | 182.91 | +2099.50
28 | `core.builtin.delattr` | 11.9333 | 11.8566 | 10.8559 | 643.71 | 53.94 | +589.77
29 | `python.stdlib.bound-generator-context` | 11.6544 | 11.7635 | 11.9272 | 22582.63 | 1937.69 | +20644.94
30 | `core.data-model.generator-send` | 11.5389 | 11.2826 | 9.7654 | 392.19 | 33.99 | +358.21
31 | `python.stdlib.math` | 11.4282 | 11.4404 | 11.3446 | 8616.95 | 754.01 | +7862.95
32 | `python.abc.decorator-values` | 11.3183 | 11.0635 | 11.2399 | 884.44 | 78.14 | +806.30
33 | `core.data-model.missing-attribute` | 10.9355 | 10.1348 | 8.9011 | 682.85 | 62.44 | +620.41
34 | `python.classes.namespace-special-methods` | 10.4724 | 11.3586 | 10.6046 | 2338.33 | 223.28 | +2115.05
35 | `core.data-model.delegated-send` | 10.3602 | 10.1183 | 8.8725 | 409.49 | 39.53 | +369.96
36 | `core.builtin.breakpoint` | 10.3120 | 10.1944 | 10.2739 | 812.73 | 78.81 | +733.92
37 | `python.typing.generic-runtime` | 10.2677 | 10.0135 | 10.2084 | 9297.98 | 905.56 | +8392.43
38 | `core.builtin.max` | 9.2247 | 9.2809 | 9.5682 | 339.01 | 36.75 | +302.26
39 | `core.builtin.help` | 8.2302 | 8.0626 | 7.7566 | 94815.81 | 11520.43 | +83295.38
40 | `core.call.binding-error` | 8.2187 | 8.4466 | 8.8576 | 1984.07 | 241.41 | +1742.66
41 | `core.builtin.min` | 8.1912 | 8.3758 | 9.7481 | 337.80 | 41.24 | +296.56
42 | `core.async.close` | 8.1165 | 8.0183 | 8.0652 | 3749.77 | 461.99 | +3287.77
43 | `core.call.unpack` | 8.0713 | 8.2989 | 8.3072 | 700.91 | 86.84 | +614.07
44 | `core.async.throw` | 7.5824 | 7.3807 | 7.6639 | 4549.42 | 600.00 | +3949.42
45 | `core.dict.pairs` | 6.9695 | 6.2334 | 5.5230 | 152.50 | 21.88 | +130.62
46 | `core.builtin.slice` | 6.8974 | 6.9069 | 7.2201 | 566.32 | 82.11 | +484.22
47 | `python.stdlib.imported-generator-context` | 6.8849 | 6.8088 | 6.7913 | 12200.00 | 1771.99 | +10428.01
48 | `core.closure.lambda-default` | 6.7779 | 7.5600 | 7.4781 | 573.06 | 84.55 | +488.51
49 | `python.calls.new-owner` | 6.6385 | 6.7718 | 6.8183 | 3075.55 | 463.29 | +2612.26
50 | `python.typing.lazy-aliases` | 6.6380 | 6.7029 | 6.3345 | 444.52 | 66.97 | +377.55
51 | `python.str.format-members` | 6.2664 | 6.0803 | 6.4266 | 1384.31 | 220.91 | +1163.40
52 | `core.data-model.descriptor` | 5.9537 | 6.3182 | 6.4281 | 603.17 | 101.31 | +501.86
53 | `core.builtin.any` | 5.7759 | 5.8870 | 5.5273 | 295.60 | 51.18 | +244.42
54 | `python.classes.subscripted-bases` | 5.6800 | 5.6933 | 5.8161 | 18715.45 | 3295.00 | +15420.46
55 | `python.classes.abstract-base-classes` | 5.6148 | 5.4952 | 5.3641 | 2620.77 | 466.76 | +2154.01
56 | `core.builtin.bytes` | 5.5798 | 5.6560 | 5.8644 | 505.56 | 90.60 | +414.95
57 | `python.calls.keyword-only-methods` | 5.4801 | 5.9058 | 5.0550 | 1152.51 | 210.31 | +942.20
58 | `core.builtin.all` | 5.4631 | 5.5209 | 5.7158 | 293.97 | 53.81 | +240.16
59 | `core.primitive.closure` | 5.3069 | 5.0978 | 5.0790 | 664.17 | 125.15 | +539.01
60 | `core.builtin.complex` | 5.2474 | 5.4375 | 5.3529 | 536.87 | 102.31 | +434.56
61 | `core.primitive.encode` | 5.2457 | 5.1335 | 4.9114 | 266.74 | 50.85 | +215.89
62 | `python.generators.optional-receiver` | 5.1864 | 5.2279 | 5.1268 | 1691.89 | 326.22 | +1365.67
63 | `core.data-model.property-access` | 5.1697 | 5.7791 | 6.3070 | 339.88 | 65.74 | +274.14
64 | `python.typing.protocol-annotations` | 5.1614 | 5.3123 | 5.2115 | 1419.03 | 274.93 | +1144.10
65 | `core.primitive.json` | 5.1482 | 5.1166 | 5.2522 | 9276.48 | 1801.89 | +7474.60
66 | `core.closure.escaped-cell` | 4.8445 | 5.0971 | 4.9130 | 551.89 | 113.92 | +437.97
67 | `core.builtin.globals` | 4.6595 | 4.8716 | 4.9006 | 131.77 | 28.28 | +103.49
68 | `python.typing.abc-alias-bases` | 4.6241 | 4.6459 | 4.5782 | 5297.56 | 1145.64 | +4151.92
69 | `core.builtin.enumerate` | 4.6188 | 4.7075 | 5.0133 | 467.38 | 101.19 | +366.19
70 | `python.typing.static-declarations` | 4.6131 | 5.0776 | 5.0308 | 321.29 | 69.65 | +251.65
71 | `python.str.special-members` | 4.4348 | 4.4324 | 4.6073 | 785.30 | 177.08 | +608.22
72 | `core.unpack.star` | 4.3737 | 4.3661 | 4.2813 | 423.37 | 96.80 | +326.57
73 | `core.exception.reraise` | 4.1128 | 4.1196 | 4.1248 | 614.46 | 149.40 | +465.06
74 | `core.comprehension.set` | 4.1033 | 3.7994 | 3.7386 | 65.87 | 16.05 | +49.81
75 | `python.builtins.member-argument-errors` | 4.0182 | 4.0818 | 4.0762 | 1366.82 | 340.15 | +1026.67
76 | `core.comprehension.dict` | 3.9870 | 3.4375 | 3.3654 | 85.56 | 21.46 | +64.10
77 | `python.typing.annotation-scopes` | 3.9073 | 4.0852 | 4.0734 | 279.81 | 71.61 | +208.20
78 | `core.builtin.dict` | 3.9072 | 4.1657 | 4.0715 | 270.61 | 69.26 | +201.35
79 | `core.builtin.chr` | 3.9066 | 3.9285 | 3.5313 | 158.29 | 40.52 | +117.77
80 | `core.call.decorated` | 3.7710 | 3.8331 | 3.9677 | 164.75 | 43.69 | +121.06
81 | `core.builtin.object` | 3.6930 | 3.7804 | 3.7189 | 143.03 | 38.73 | +104.30
82 | `core.builtin.property` | 3.6476 | 3.6268 | 3.5661 | 290.80 | 79.72 | +211.08
83 | `python.classes.init-subclass-and-class-getitem` | 3.6314 | 3.8106 | 3.6086 | 11333.17 | 3120.85 | +8212.32
84 | `core.builtin.bin` | 3.5453 | 3.3026 | 3.2077 | 153.02 | 43.16 | +109.86
85 | `python.classes.module-runtime-bases` | 3.5312 | 3.3329 | 3.3730 | 9537.01 | 2700.80 | +6836.21
86 | `core.builtin.issubclass` | 3.5141 | 3.3623 | 3.4193 | 102.95 | 29.30 | +73.65
87 | `core.builtin.filter` | 3.4972 | 3.5483 | 3.4740 | 421.05 | 120.40 | +300.66
88 | `core.data-model.dynamic-attributes` | 3.4178 | 3.5074 | 3.4225 | 456.43 | 133.54 | +322.88
89 | `python.sequence.index-keys` | 3.3958 | 3.4078 | 3.3666 | 246.55 | 72.60 | +173.95
90 | `core.pattern.class` | 3.3258 | 3.3891 | 3.2878 | 496.43 | 149.27 | +347.17
91 | `core.exception.explicit-cause` | 3.2820 | 3.4380 | 3.4680 | 853.25 | 259.97 | +593.27
92 | `core.primitive.raise` | 3.2496 | 3.2587 | 3.3379 | 298.01 | 91.71 | +206.30
93 | `core.data-model.set-intersection` | 3.2480 | 3.0925 | 3.2743 | 376.76 | 116.00 | +260.77
94 | `core.call.varargs` | 3.1469 | 3.1143 | 3.6324 | 131.17 | 41.68 | +89.49
95 | `core.builtin.__import__` | 3.0710 | 2.9168 | 2.8369 | 182.54 | 59.44 | +123.10
96 | `core.builtin.map` | 3.0363 | 3.0533 | 3.2455 | 313.03 | 103.10 | +209.93
97 | `python.classes.imported-runtime-attributes` | 3.0345 | 3.0232 | 2.8783 | 8375.53 | 2760.14 | +5615.39
98 | `core.exception.assertion` | 3.0197 | 3.0564 | 3.2057 | 216.98 | 71.86 | +145.13
99 | `core.data-model.dictionary-union` | 3.0077 | 3.1195 | 3.1000 | 489.51 | 162.75 | +326.76
100 | `python.super.unpack` | 2.9707 | 3.0154 | 3.1187 | 1312.47 | 441.80 | +870.67
101 | `core.builtin.hasattr` | 2.9176 | 2.9205 | 2.7000 | 73.86 | 25.31 | +48.54
102 | `core.list.slice` | 2.9069 | 2.8891 | 2.8405 | 295.10 | 101.52 | +193.59
103 | `python.fstrings.inequality` | 2.9005 | 3.0561 | 3.1309 | 70.41 | 24.27 | +46.13
104 | `core.builtin.reversed` | 2.8645 | 2.9020 | 3.3064 | 193.28 | 67.47 | +125.81
105 | `core.data-model.equal-key-lookup` | 2.8560 | 2.8985 | 2.6808 | 247.08 | 86.51 | +160.57
106 | `core.data-model.index-key` | 2.8544 | 2.9702 | 2.9161 | 150.82 | 52.84 | +97.98
107 | `core.call.varkw` | 2.8412 | 2.8587 | 2.8658 | 253.79 | 89.32 | +164.46
108 | `core.builtin.iter` | 2.8275 | 2.8448 | 2.9420 | 141.58 | 50.07 | +91.51
109 | `core.primitive.generator` | 2.8066 | 2.7212 | 2.7113 | 69.90 | 24.90 | +44.99
110 | `core.builtin.zip` | 2.7862 | 2.9724 | 2.9696 | 433.92 | 155.74 | +278.19
111 | `core.expression.power` | 2.7608 | 2.7987 | 2.5175 | 100.20 | 36.29 | +63.91
112 | `core.assignment.nested` | 2.7397 | 2.9160 | 3.0543 | 62.16 | 22.69 | +39.47
113 | `core.exception.finally` | 2.7036 | 2.6982 | 2.9502 | 217.26 | 80.36 | +136.90
114 | `core.builtin.hex` | 2.6854 | 3.0357 | 2.8697 | 95.94 | 35.73 | +60.21
115 | `python.typing.cast-operands` | 2.6813 | 2.6937 | 4.0038 | 1739.12 | 648.62 | +1090.50
116 | `core.builtin.divmod` | 2.6419 | 2.5477 | 2.7838 | 124.18 | 47.00 | +77.18
117 | `core.comprehension.nested-filter` | 2.5738 | 2.7148 | 2.6484 | 467.62 | 181.68 | +285.94
118 | `python.str.split` | 2.5531 | 2.6727 | 2.5891 | 606.15 | 237.42 | +368.73
119 | `core.iter.zip` | 2.5304 | 2.8152 | 2.8725 | 58.91 | 23.28 | +35.63
120 | `core.builtin.oct` | 2.5291 | 2.6056 | 2.6639 | 95.85 | 37.90 | +57.95
121 | `python.stdlib.copyreg` | 2.5205 | 2.5641 | 2.5513 | 4247.90 | 1685.36 | +2562.54
122 | `core.builtin.set` | 2.5169 | 2.6033 | 2.5301 | 231.86 | 92.12 | +139.74
123 | `core.builtin.next` | 2.4021 | 2.4130 | 2.5511 | 50.88 | 21.18 | +29.70
124 | `core.builtin.frozenset` | 2.2960 | 2.3617 | 2.5111 | 224.90 | 97.96 | +126.95
125 | `python.str.upper` | 2.2825 | 2.3787 | 2.5111 | 171.47 | 75.12 | +96.34
126 | `python.builtins.locals-snapshot` | 2.2792 | 2.2464 | 2.3158 | 2651.54 | 1163.39 | +1488.15
127 | `core.scope.global` | 2.2767 | 2.4695 | 2.5655 | 61.41 | 26.98 | +34.44
128 | `core.expression.chained-comparison` | 2.2626 | 2.2278 | 2.1526 | 90.51 | 40.00 | +50.50
129 | `core.builtin.vars` | 2.2506 | 2.3580 | 2.4869 | 112.43 | 49.95 | +62.47
130 | `core.builtin.bytearray` | 2.1893 | 2.3232 | 2.2457 | 193.20 | 88.24 | +104.95
131 | `core.builtin.tuple` | 2.1858 | 2.2533 | 2.4887 | 123.94 | 56.70 | +67.24
132 | `core.primitive.clock` | 2.1731 | 2.1550 | 2.1056 | 98.76 | 45.45 | +53.31
133 | `core.primitive.dict` | 2.1644 | 2.2436 | 2.2378 | 132.81 | 61.36 | +71.45
134 | `python.imports.lazy` | 2.0977 | 2.2675 | 2.1441 | 50.26 | 23.96 | +26.30
135 | `core.builtin.bool` | 2.0880 | 1.9165 | 1.9602 | 48.68 | 23.31 | +25.37
136 | `python.dataclasses.eq-repr-hash-options` | 2.0106 | 2.0799 | 3.4389 | 2654.64 | 1320.29 | +1334.34
137 | `core.data-model.context-exit` | 2.0098 | 2.0112 | 2.0854 | 193.16 | 96.11 | +97.05
138 | `core.pattern.extended-sequence` | 1.9605 | 1.9718 | 1.9990 | 161.49 | 82.37 | +79.11
139 | `python.dict.display-unpacking` | 1.9572 | 1.9780 | 2.0190 | 280.94 | 143.54 | +137.40
140 | `core.iter.map` | 1.9445 | 2.0685 | 2.2883 | 69.49 | 35.74 | +33.76
141 | `core.int.divmod` | 1.9443 | 2.0543 | 2.1259 | 120.56 | 62.01 | +58.56
142 | `core.builtin.range` | 1.9273 | 1.9252 | 1.9820 | 122.16 | 63.38 | +58.78
143 | `core.data-model.self-slice` | 1.9114 | 2.0605 | 2.0422 | 291.70 | 152.61 | +139.09
144 | `core.builtin.list` | 1.8996 | 1.9095 | 2.0525 | 128.41 | 67.60 | +60.81
145 | `python.classes.qualified-base-factories` | 1.8838 | 2.0519 | 2.0149 | 415.24 | 220.43 | +194.81
146 | `core.iter.filter` | 1.8619 | 1.9443 | 2.1981 | 65.84 | 35.36 | +30.48
147 | `core.builtin.pow` | 1.8569 | 1.8820 | 1.8648 | 99.53 | 53.60 | +45.93
148 | `core.builtin.dir` | 1.8319 | 1.8288 | 1.7569 | 4749.12 | 2592.48 | +2156.64
149 | `core.data-model.item-access` | 1.8295 | 1.8409 | 1.7779 | 152.04 | 83.11 | +68.94
150 | `core.int.wide` | 1.7946 | 1.8418 | 1.7940 | 116.64 | 65.00 | +51.65
151 | `core.data-model.super-method` | 1.7886 | 1.9587 | 1.6644 | 108.32 | 60.56 | +47.76
152 | `core.set.contains` | 1.7581 | 1.7293 | 1.5728 | 57.52 | 32.71 | +24.80
153 | `core.builtin.type` | 1.7533 | 1.7719 | 1.6829 | 65.33 | 37.26 | +28.07
154 | `core.call.keyword-only` | 1.7450 | 1.9983 | 1.8534 | 70.68 | 40.50 | +30.18
155 | `core.data-model.iterator` | 1.7360 | 1.7543 | 1.8105 | 86.16 | 49.63 | +36.53
156 | `core.expression.repr-format` | 1.7277 | 1.8041 | 1.6532 | 142.11 | 82.25 | +59.85
157 | `core.data-model.inplace-add` | 1.7006 | 1.8908 | 1.9264 | 88.88 | 52.26 | +36.62
158 | `python.stdlib.xml-sax-text` | 1.6882 | 1.6849 | 1.6725 | 3720.16 | 2203.58 | +1516.59
159 | `core.iter.reversed` | 1.6585 | 1.7665 | 1.9254 | 23.59 | 14.22 | +9.37
160 | `core.exception.else` | 1.6276 | 1.7447 | 1.8632 | 96.15 | 59.07 | +37.08
161 | `core.scope.delete-local` | 1.6132 | 1.6113 | 1.6823 | 174.02 | 107.87 | +66.14
162 | `core.data-model.membership` | 1.6048 | 1.5974 | 1.6022 | 109.43 | 68.19 | +41.24
163 | `python.classes.cpython-import-super-init` | 1.5920 | 1.5631 | 1.5359 | 221.55 | 139.17 | +82.38
164 | `core.data-model.truth-test` | 1.5566 | 1.5402 | 1.6236 | 92.77 | 59.60 | +33.17
165 | `core.operator.matrix-product` | 1.5504 | 1.5914 | 1.5604 | 102.04 | 65.81 | +36.22
166 | `core.pattern.mapping` | 1.5439 | 1.5077 | 1.5854 | 275.92 | 178.71 | +97.21
167 | `core.builtin.sorted` | 1.5381 | 1.4583 | 1.5452 | 161.33 | 104.89 | +56.44
168 | `python.abc.abcmeta-values` | 1.5027 | 1.4763 | 1.5003 | 225.83 | 150.28 | +75.55
169 | `core.builtin.repr` | 1.4587 | 1.5301 | 1.4637 | 170.14 | 116.64 | +53.50
170 | `python.names.builtin-value-aliases` | 1.4451 | 1.5639 | 1.8976 | 57.91 | 40.08 | +17.84
171 | `core.data-model.reflected-add` | 1.4427 | 1.4711 | 1.5374 | 65.59 | 45.46 | +20.13
172 | `core.expression.list-unpacking` | 1.4254 | 1.4148 | 1.5265 | 109.32 | 76.70 | +32.63
173 | `core.expression.not-in` | 1.4243 | 1.4288 | 1.3587 | 53.02 | 37.22 | +15.79
174 | `core.expression.not` | 1.4197 | 1.4209 | 1.4059 | 47.95 | 33.78 | +14.18
175 | `core.expression.identity` | 1.3987 | 1.4118 | 1.4104 | 51.95 | 37.14 | +14.81
176 | `core.data-model.extended-slice` | 1.3955 | 1.4931 | 1.5520 | 119.44 | 85.59 | +33.85
177 | `core.builtin.format` | 1.3928 | 1.4675 | 1.4043 | 165.68 | 118.96 | +46.73
178 | `python.imports.local-shadow` | 1.3798 | 1.3829 | 1.3969 | 870.77 | 631.09 | +239.68
179 | `core.comprehension.list` | 1.3587 | 1.1868 | 1.7731 | 17.33 | 12.76 | +4.58
180 | `core.primitive.instance` | 1.3560 | 1.3953 | 1.5084 | 95.66 | 70.54 | +25.11
181 | `core.builtin.staticmethod` | 1.3556 | 1.3282 | 1.2804 | 301.26 | 222.24 | +79.02
182 | `core.primitive.str_concat` | 1.3374 | 1.4062 | 1.5465 | 78.55 | 58.73 | +19.82
183 | `core.data-model.slots` | 1.3232 | 1.3919 | 1.2522 | 26.22 | 19.82 | +6.41
184 | `core.primitive.fstring` | 1.2892 | 1.3038 | 1.3295 | 115.32 | 89.45 | +25.87
185 | `python.calls.exact-positional` | 1.2873 | 1.3041 | 1.2056 | 32.35 | 25.13 | +7.22
186 | `core.data-model.dictionary-defaults` | 1.2754 | 1.3369 | 1.3048 | 111.47 | 87.40 | +24.07
187 | `core.primitive.loaded_method` | 1.2361 | 1.2709 | 1.0896 | 41.39 | 33.49 | +7.91
188 | `core.primitive.call_value` | 1.2327 | 1.3117 | 1.3578 | 33.69 | 27.33 | +6.36
189 | `core.control.match` | 1.2312 | 1.2589 | 1.3289 | 67.98 | 55.22 | +12.77
190 | `core.primitive.dict_set` | 1.2144 | 1.2222 | 1.2544 | 21.84 | 17.99 | +3.86
191 | `core.builtin.open` | 1.2123 | 1.1848 | 1.2055 | 18044.48 | 14885.05 | +3159.44
192 | `python.sequence.read-only-locals` | 1.1923 | 1.2473 | 1.2654 | 93.31 | 78.26 | +15.05
193 | `core.data-model.rich-compare` | 1.1715 | 1.2248 | 1.1966 | 78.78 | 67.25 | +11.53
194 | `core.comprehension.generator` | 1.0835 | 1.1854 | 1.3561 | 17.61 | 16.26 | +1.36
195 | `core.builtin.locals` | 1.0262 | 0.9701 | 1.0494 | 196.99 | 191.96 | +5.03
196 | `core.scope.nonlocal` | 1.0215 | 1.0582 | 1.0945 | 42.82 | 41.92 | +0.90
197 | `core.expression.true-division` | 1.0206 | 0.9838 | 1.0801 | 23.56 | 23.08 | +0.48
198 | `core.builtin.int` | 1.0087 | 0.9936 | 1.0493 | 43.02 | 42.65 | +0.37

### Slower only at smaller sizes, ranked by peak ratio (12)

Rank | Case | Ratio at 1024 | Ratio at 256 | Ratio at 64 | pcc1 ns | CPython ns | Extra ns
---: | --- | ---: | ---: | ---: | ---: | ---: | ---:
1 | `core.assignment.parallel` | 0.9791 | 1.4769 | 1.3862 | 12.52 | 12.78 | -0.27
2 | `core.primitive.list_iter` | 0.9542 | 1.1531 | 1.4551 | 11.29 | 11.83 | -0.54
3 | `core.primitive.dict_get` | 0.9083 | 1.0913 | 1.2500 | 19.35 | 21.30 | -1.95
4 | `core.builtin.round` | 0.9370 | 1.0003 | 1.0755 | 39.34 | 41.99 | -2.65
5 | `core.builtin.len` | 0.8974 | 1.0633 | 0.9801 | 20.38 | 22.71 | -2.33
6 | `core.primitive.method` | 0.8202 | 0.9247 | 1.0482 | 26.59 | 32.42 | -5.83
7 | `python.copy.deepcopy-memo` | 1.0000 | 1.0159 | 1.0426 | 2599.86 | 2599.87 | -0.01
8 | `core.builtin.sum` | 0.9459 | 0.9359 | 1.0383 | 51.22 | 54.15 | -2.93
9 | `core.builtin.float` | 0.9732 | 1.0040 | 1.0252 | 66.52 | 68.35 | -1.83
10 | `core.primitive.snapshot_method` | 0.6558 | 0.7347 | 1.0216 | 21.84 | 33.30 | -11.46
11 | `core.builtin.memoryview` | 0.9577 | 0.9528 | 1.0090 | 82.77 | 86.43 | -3.66
12 | `core.assignment.chained` | 0.7923 | 0.8565 | 1.0079 | 17.53 | 22.12 | -4.60

## Execution

Group | Case | CPython ns at 1024 | pcc0 at 64 / 256 / 1024 | pcc1 at 64 / 256 / 1024
--- | --- | ---: | ---: | ---:
annotations | `python.typing.static-declarations` | 69.65 | 5.084 / 5.069 / 4.631 | 5.031 / 5.078 / 4.613
annotations | `python.typing.protocol-annotations` | 274.93 | 5.329 / 5.295 / 5.169 | 5.212 / 5.312 / 5.161
annotations | `python.types.generic-alias-and-union` | 4477.41 | 13.466 / 13.666 / 13.653 | 13.567 / 13.668 / 13.854
annotations | `python.typing.abc-alias-bases` | 1145.64 | 4.613 / 4.621 / 4.648 | 4.578 / 4.646 / 4.624
annotations | `python.typing.cast-operands` | 648.62 | 3.932 / 2.725 / 2.694 | 4.004 / 2.694 / 2.681
annotations | `python.typing.generic-runtime` | 905.56 | 10.356 / 10.197 / 10.271 | 10.208 / 10.013 / 10.268
annotations | `python.typing.namedtuple-fields` | 568.53 | 23.008 / 22.814 / 22.740 | 23.412 / 22.747 / 22.710
async_protocols | `core.async.await` | 60.85 | 13.326 / 13.779 / 13.289 | 13.367 / 13.695 / 13.227
async_protocols | `core.async.suspend` | 164.08 | 14.425 / 14.426 / 14.154 | 14.580 / 14.136 / 14.128
async_protocols | `core.async.for` | 85.77 | 14.014 / 14.834 / 14.794 | 13.813 / 14.788 / 14.757
async_protocols | `core.async.generator` | 110.49 | 52.166 / 45.917 / 46.515 | 47.670 / 44.970 / 46.063
async_protocols | `core.async.with` | 298.71 | 14.719 / 15.190 / 14.992 | 14.613 / 14.969 / 15.085
async_protocols | `core.async.generator-send-close` | 846.88 | 33.987 / 33.658 / 33.422 | 34.369 / 34.020 / 33.091
async_protocols | `core.async.throw` | 600.00 | 7.594 / 7.461 / 7.609 | 7.664 / 7.381 / 7.582
async_protocols | `core.async.close` | 461.99 | 8.090 / 8.140 / 8.149 | 8.065 / 8.018 / 8.117
builtin_async | `core.builtin.aiter` | 46.65 | 15.563 / 17.707 / 17.334 | 15.275 / 17.721 / 17.113
builtin_async | `core.builtin.anext` | 182.91 | 12.409 / 12.826 / 12.507 | 12.292 / 12.800 / 12.478
builtin_containers | `core.builtin.all` | 53.81 | 5.236 / 5.402 / 5.337 | 5.716 / 5.521 / 5.463
builtin_containers | `core.builtin.any` | 51.18 | 5.530 / 5.723 / 5.649 | 5.527 / 5.887 / 5.776
builtin_containers | `core.builtin.bytearray` | 88.24 | 2.146 / 2.187 / 2.162 | 2.246 / 2.323 / 2.189
builtin_containers | `core.builtin.bytes` | 90.60 | 5.703 / 5.535 / 5.627 | 5.864 / 5.656 / 5.580
builtin_containers | `core.builtin.dict` | 69.26 | 4.012 / 3.976 / 3.787 | 4.071 / 4.166 / 3.907
builtin_containers | `core.builtin.enumerate` | 101.19 | 4.931 / 4.748 / 4.696 | 5.013 / 4.708 / 4.619
builtin_containers | `core.builtin.filter` | 120.40 | 3.574 / 3.519 / 3.471 | 3.474 / 3.548 / 3.497
builtin_containers | `core.builtin.frozendict` | 99.82 | 19.172 / 19.628 / 19.581 | 18.709 / 19.739 / 19.365
builtin_containers | `core.builtin.frozenset` | 97.96 | 2.342 / 2.454 / 2.342 | 2.511 / 2.362 / 2.296
builtin_containers | `core.builtin.iter` | 50.07 | 2.996 / 2.959 / 2.855 | 2.942 / 2.845 / 2.828
builtin_containers | `core.builtin.len` | 22.71 | 1.002 / 0.982 / 0.901 | 0.980 / 1.063 / 0.897
builtin_containers | `core.builtin.list` | 67.60 | 2.058 / 1.969 / 1.961 | 2.053 / 1.909 / 1.900
builtin_containers | `core.builtin.map` | 103.10 | 3.246 / 3.091 / 3.065 | 3.246 / 3.053 / 3.036
builtin_containers | `core.builtin.memoryview` | 86.43 | 0.962 / 0.983 / 0.957 | 1.009 / 0.953 / 0.958
builtin_containers | `core.builtin.next` | 21.18 | 2.650 / 2.414 / 2.372 | 2.551 / 2.413 / 2.402
builtin_containers | `core.builtin.range` | 63.38 | 1.939 / 1.911 / 1.950 | 1.982 / 1.925 / 1.927
builtin_containers | `core.builtin.reversed` | 67.47 | 3.201 / 2.968 / 3.175 | 3.306 / 2.902 / 2.865
builtin_containers | `core.builtin.set` | 92.12 | 2.474 / 2.671 / 2.602 | 2.530 / 2.603 / 2.517
builtin_containers | `core.builtin.slice` | 82.11 | 7.950 / 7.267 / 6.998 | 7.220 / 6.907 / 6.897
builtin_containers | `core.builtin.sorted` | 104.89 | 1.659 / 1.489 / 1.496 | 1.545 / 1.458 / 1.538
builtin_containers | `core.builtin.tuple` | 56.70 | 2.455 / 2.248 / 2.191 | 2.489 / 2.253 / 2.186
builtin_containers | `core.builtin.zip` | 155.74 | 2.908 / 2.914 / 2.791 | 2.970 / 2.972 / 2.786
builtin_names | `core.builtin.__import__` | 59.44 | 2.890 / 2.964 / 3.085 | 2.837 / 2.917 / 3.071
builtin_names | `core.builtin.breakpoint` | 78.81 | 10.247 / 10.378 / 10.499 | 10.274 / 10.194 / 10.312
builtin_names | `core.builtin.compile` | 3252.12 | 18.718 / 17.521 / 17.694 | 18.536 / 17.692 / 17.930
builtin_names | `core.builtin.eval` | 92.60 | 40.532 / 45.766 / 46.622 | 40.104 / 46.852 / 46.351
builtin_names | `core.builtin.exec` | 113.19 | 32.199 / 38.962 / 40.672 | 32.038 / 39.146 / 40.577
builtin_names | `core.builtin.globals` | 28.28 | 5.005 / 4.860 / 4.638 | 4.901 / 4.872 / 4.660
builtin_names | `core.builtin.locals` | 191.96 | 1.072 / 0.973 / 1.015 | 1.049 / 0.970 / 1.026
builtin_numbers | `core.builtin.abs` | 31.16 | 0.716 / 0.655 / 0.635 | 0.715 / 0.634 / 0.622
builtin_numbers | `core.builtin.ascii` | 115.96 | 0.975 / 0.954 / 0.929 | 0.975 / 0.951 / 0.927
builtin_numbers | `core.builtin.bin` | 43.16 | 3.086 / 3.225 / 3.424 | 3.208 / 3.303 / 3.545
builtin_numbers | `core.builtin.bool` | 23.31 | 1.785 / 1.864 / 2.025 | 1.960 / 1.916 / 2.088
builtin_numbers | `core.builtin.chr` | 40.52 | 3.859 / 4.119 / 3.916 | 3.531 / 3.928 / 3.907
builtin_numbers | `core.builtin.complex` | 102.31 | 5.616 / 5.434 / 5.259 | 5.353 / 5.438 / 5.247
builtin_numbers | `core.builtin.divmod` | 47.00 | 2.889 / 2.606 / 2.691 | 2.784 / 2.548 / 2.642
builtin_numbers | `core.builtin.float` | 68.35 | 1.046 / 0.987 / 0.950 | 1.025 / 1.004 / 0.973
builtin_numbers | `core.builtin.format` | 118.96 | 1.404 / 1.454 / 1.352 | 1.404 / 1.467 / 1.393
builtin_numbers | `core.builtin.hash` | 20.86 | 0.639 / 0.605 / 0.590 | 0.645 / 0.608 / 0.616
builtin_numbers | `core.builtin.hex` | 35.73 | 2.826 / 3.060 / 2.781 | 2.870 / 3.036 / 2.685
builtin_numbers | `core.builtin.int` | 42.65 | 1.065 / 1.033 / 1.064 | 1.049 / 0.994 / 1.009
builtin_numbers | `core.builtin.max` | 36.75 | 9.696 / 9.463 / 9.259 | 9.568 / 9.281 / 9.225
builtin_numbers | `core.builtin.min` | 41.24 | 9.300 / 8.813 / 8.282 | 9.748 / 8.376 / 8.191
builtin_numbers | `core.builtin.oct` | 37.90 | 2.631 / 2.674 / 2.545 | 2.664 / 2.606 / 2.529
builtin_numbers | `core.builtin.ord` | 26.30 | 0.717 / 0.720 / 0.716 | 0.685 / 0.708 / 0.704
builtin_numbers | `core.builtin.pow` | 53.60 | 1.864 / 1.894 / 1.874 | 1.865 / 1.882 / 1.857
builtin_numbers | `core.builtin.repr` | 116.64 | 1.456 / 1.536 / 1.469 | 1.464 / 1.530 / 1.459
builtin_numbers | `core.builtin.round` | 41.99 | 1.014 / 0.954 / 0.894 | 1.076 / 1.000 / 0.937
builtin_numbers | `core.builtin.str` | 47.81 | 0.806 / 0.877 / 0.804 | 0.799 / 0.869 / 0.813
builtin_numbers | `core.builtin.sum` | 54.15 | 1.073 / 0.934 / 0.937 | 1.038 / 0.936 / 0.946
builtin_objects | `core.builtin.callable` | 36.40 | 0.685 / 0.729 / 0.698 | 0.692 / 0.705 / 0.726
builtin_objects | `core.builtin.classmethod` | 192.74 | 0.763 / 0.758 / 0.750 | 0.776 / 0.754 / 0.756
builtin_objects | `core.builtin.delattr` | 53.94 | 10.850 / 11.710 / 11.925 | 10.856 / 11.857 / 11.933
builtin_objects | `core.builtin.dir` | 2592.48 | 1.774 / 1.810 / 1.826 | 1.757 / 1.829 / 1.832
builtin_objects | `core.builtin.getattr` | 25.31 | 0.673 / 0.636 / 0.661 | 0.682 / 0.675 / 0.671
builtin_objects | `core.builtin.hasattr` | 25.31 | 2.658 / 2.939 / 3.026 | 2.700 / 2.921 / 2.918
builtin_objects | `core.builtin.id` | 74.19 | 0.857 / 0.923 / 0.912 | 0.840 / 0.870 / 0.957
builtin_objects | `core.builtin.isinstance` | 33.72 | 0.871 / 0.855 / 0.872 | 0.857 / 0.852 / 0.873
builtin_objects | `core.builtin.issubclass` | 29.30 | 3.262 / 3.265 / 3.551 | 3.419 / 3.362 / 3.514
builtin_objects | `core.builtin.object` | 38.73 | 3.741 / 3.890 / 3.719 | 3.719 / 3.780 / 3.693
builtin_objects | `core.builtin.property` | 79.72 | 3.550 / 3.625 / 3.654 | 3.566 / 3.627 / 3.648
builtin_objects | `core.builtin.sentinel` | 52.47 | 151.968 / 155.079 / 152.147 | 153.210 / 158.698 / 154.617
builtin_objects | `core.builtin.setattr` | 32.47 | 0.886 / 0.860 / 0.844 | 0.888 / 0.864 / 0.849
builtin_objects | `core.builtin.staticmethod` | 222.24 | 1.308 / 1.365 / 1.350 | 1.280 / 1.328 / 1.356
builtin_objects | `core.builtin.super` | 38.91 | 58.769 / 61.308 / 62.298 | 59.384 / 62.504 / 62.369
builtin_objects | `core.builtin.type` | 37.26 | 1.677 / 1.746 / 1.779 | 1.683 / 1.772 / 1.753
builtin_objects | `core.builtin.vars` | 49.95 | 2.479 / 2.401 / 2.209 | 2.487 / 2.358 / 2.251
builtin_site | `core.builtin.help` | 11520.43 | 8.180 / 8.039 / 8.001 | 7.757 / 8.063 / 8.230
builtin_streams | `core.builtin.input` | 244.42 | 17.728 / 17.693 / 18.041 | 17.674 / 17.520 / 17.931
builtin_streams | `core.builtin.open` | 14885.05 | 1.205 / 1.134 / 1.156 | 1.205 / 1.185 / 1.212
builtin_streams | `core.builtin.print` | 150.10 | 15.606 / 14.626 / 16.197 | 15.509 / 14.701 / 15.942
classes | `python.classes.list-set-bases` | 775.16 | 26.016 / 26.184 / 26.215 | 26.384 / 26.271 / 26.087
classes | `python.classes.cpython-import-super-init` | 139.17 | 1.497 / 1.581 / 1.605 | 1.536 / 1.563 / 1.592
classes | `python.classes.module-runtime-bases` | 2700.80 | 3.406 / 3.376 / 3.528 | 3.373 / 3.333 / 3.531
classes | `python.classes.qualified-base-factories` | 220.43 | 1.976 / 2.001 / 1.910 | 2.015 / 2.052 / 1.884
classes | `python.classes.imported-runtime-attributes` | 2760.14 | 2.857 / 3.028 / 3.037 | 2.878 / 3.023 / 3.034
classes | `python.dataclasses.eq-repr-hash-options` | 1320.29 | 3.429 / 2.085 / 1.990 | 3.439 / 2.080 / 2.011
classes | `python.classes.abstract-base-classes` | 466.76 | 5.319 / 5.419 / 5.574 | 5.364 / 5.495 / 5.615
classes | `python.abc.abcmeta-values` | 150.28 | 1.480 / 1.465 / 1.465 | 1.500 / 1.476 / 1.503
classes | `python.abc.decorator-values` | 78.14 | 11.077 / 11.227 / 11.249 | 11.240 / 11.064 / 11.318
classes | `python.classes.subscripted-bases` | 3295.00 | 5.667 / 5.643 / 5.610 | 5.816 / 5.693 / 5.680
classes | `python.classes.init-subclass-and-class-getitem` | 3120.85 | 3.623 / 3.818 / 3.611 | 3.609 / 3.811 / 3.631
classes | `python.classes.namespace-special-methods` | 223.28 | 10.823 / 11.212 / 10.457 | 10.605 / 11.359 / 10.472
classes | `python.classes.int-float-subclasses` | 403.09 | 18.191 / 17.705 / 17.645 | 17.774 / 17.872 / 17.640
classes | `python.classes.bytes-subclasses` | 304.82 | 15.245 / 15.306 / 15.280 | 15.311 / 15.424 / 15.470
classes | `python.super.unpack` | 441.80 | 3.052 / 3.033 / 2.965 | 3.119 / 3.015 / 2.971
classes | `python.calls.keyword-only-methods` | 210.31 | 4.957 / 5.876 / 5.485 | 5.055 / 5.906 / 5.480
classes | `python.calls.new-owner` | 463.29 | 7.023 / 6.910 / 6.695 | 6.818 / 6.772 / 6.639
data_model | `core.data-model.descriptor` | 101.31 | 6.882 / 6.250 / 5.961 | 6.428 / 6.318 / 5.954
data_model | `core.data-model.property-access` | 65.74 | 5.853 / 5.750 / 5.343 | 6.307 / 5.779 / 5.170
data_model | `core.data-model.dynamic-attributes` | 133.54 | 3.614 / 3.727 / 3.472 | 3.423 / 3.507 / 3.418
data_model | `core.data-model.missing-attribute` | 62.44 | 9.186 / 10.204 / 10.708 | 8.901 / 10.135 / 10.935
data_model | `core.data-model.slots` | 19.82 | 1.249 / 1.336 / 1.321 | 1.252 / 1.392 / 1.323
data_model | `core.data-model.super-method` | 60.56 | 1.680 / 1.852 / 1.778 | 1.664 / 1.959 / 1.789
data_model | `core.data-model.context-exit` | 96.11 | 1.990 / 2.028 / 1.988 | 2.085 / 2.011 / 2.010
data_model | `core.data-model.context-suppress` | 188.47 | 18.600 / 18.779 / 18.597 | 18.977 / 18.729 / 18.813
data_model | `core.data-model.iterator` | 49.63 | 1.665 / 1.711 / 1.728 | 1.811 / 1.754 / 1.736
data_model | `core.data-model.generator-send` | 33.99 | 9.652 / 10.761 / 11.419 | 9.765 / 11.283 / 11.539
data_model | `core.data-model.delegated-send` | 39.53 | 8.848 / 9.724 / 10.176 | 8.873 / 10.118 / 10.360
data_model | `core.data-model.equal-key-lookup` | 86.51 | 2.735 / 2.891 / 2.853 | 2.681 / 2.898 / 2.856
data_model | `core.data-model.rich-compare` | 67.25 | 1.184 / 1.187 / 1.205 | 1.197 / 1.225 / 1.171
data_model | `core.data-model.index-key` | 52.84 | 2.926 / 3.077 / 2.791 | 2.916 / 2.970 / 2.854
data_model | `core.data-model.truth-test` | 59.60 | 1.634 / 1.549 / 1.555 | 1.624 / 1.540 / 1.557
data_model | `core.data-model.callable-instance` | 60.38 | 0.506 / 0.469 / 0.424 | 0.541 / 0.473 / 0.430
data_model | `core.data-model.reflected-add` | 45.46 | 1.515 / 1.537 / 1.495 | 1.537 / 1.471 / 1.443
data_model | `core.data-model.inplace-add` | 52.26 | 1.913 / 1.916 / 1.704 | 1.926 / 1.891 / 1.701
data_model | `core.data-model.item-access` | 83.11 | 1.769 / 1.863 / 1.815 | 1.778 / 1.841 / 1.829
data_model | `core.data-model.membership` | 68.19 | 1.569 / 1.547 / 1.600 | 1.602 / 1.597 / 1.605
data_model | `core.data-model.self-slice` | 152.61 | 2.101 / 2.135 / 1.907 | 2.042 / 2.061 / 1.911
data_model | `core.data-model.extended-slice` | 85.59 | 1.536 / 1.491 / 1.363 | 1.552 / 1.493 / 1.395
data_model | `core.data-model.dictionary-defaults` | 87.40 | 1.210 / 1.223 / 1.246 | 1.305 / 1.337 / 1.275
data_model | `core.data-model.dictionary-union` | 162.75 | 3.102 / 3.039 / 2.948 | 3.100 / 3.119 / 3.008
data_model | `core.data-model.set-intersection` | 116.00 | 3.269 / 3.141 / 3.248 | 3.274 / 3.093 / 3.248
declarations | `python.lexical.unicode-identifiers` | 20.37 | 0.632 / 0.588 / 0.566 | 0.617 / 0.589 / 0.571
declarations | `python.typing.annotation-scopes` | 71.61 | 3.919 / 4.017 / 3.866 | 4.073 / 4.085 / 3.907
declarations | `python.typing.lazy-aliases` | 66.97 | 6.324 / 6.956 / 6.644 | 6.335 / 6.703 / 6.638
declarations | `python.lexical.template-strings` | 104.63 | 44.034 / 45.043 / 45.170 | 44.640 / 45.130 / 45.292
declarations | `python.imports.lazy` | 23.96 | 2.137 / 2.160 / 2.174 | 2.144 / 2.268 / 2.098
expressions | `core.expression.conditional` | 27.49 | 0.562 / 0.477 / 0.512 | 0.600 / 0.470 / 0.500
expressions | `core.expression.boolean-operands` | 27.93 | 0.947 / 0.878 / 0.829 | 0.951 / 0.955 / 0.904
expressions | `core.expression.short-circuit` | 43.87 | 0.686 / 0.622 / 0.589 | 0.689 / 0.653 / 0.597
expressions | `core.expression.not` | 33.78 | 1.375 / 1.464 / 1.419 | 1.406 / 1.421 / 1.420
expressions | `core.expression.chained-comparison` | 40.00 | 2.178 / 2.216 / 2.336 | 2.153 / 2.228 / 2.263
expressions | `core.expression.walrus` | 29.52 | 0.908 / 0.872 / 0.685 | 0.886 / 0.850 / 0.671
expressions | `core.expression.identity` | 37.14 | 1.406 / 1.404 / 1.448 | 1.410 / 1.412 / 1.399
expressions | `core.expression.not-in` | 37.22 | 1.448 / 1.438 / 1.438 | 1.359 / 1.429 / 1.424
expressions | `core.expression.unary` | 33.07 | 0.953 / 0.785 / 0.714 | 0.959 / 0.805 / 0.691
expressions | `core.expression.bitwise` | 27.71 | 0.438 / 0.416 / 0.426 | 0.423 / 0.464 / 0.419
expressions | `core.expression.signed-shifts` | 44.56 | 0.686 / 0.550 / 0.521 | 0.685 / 0.550 / 0.515
expressions | `core.expression.power` | 36.29 | 2.549 / 2.832 / 2.806 | 2.517 / 2.799 / 2.761
expressions | `core.expression.true-division` | 23.08 | 1.054 / 1.014 / 1.024 | 1.080 / 0.984 / 1.021
expressions | `core.expression.floor-division` | 26.99 | 0.537 / 0.496 / 0.468 | 0.540 / 0.514 / 0.469
expressions | `core.expression.modulo` | 18.72 | 0.580 / 0.587 / 0.555 | 0.578 / 0.511 / 0.538
expressions | `core.assignment.chained` | 22.12 | 1.002 / 0.863 / 0.759 | 1.008 / 0.857 / 0.792
expressions | `core.assignment.parallel` | 12.78 | 1.390 / 1.401 / 0.969 | 1.386 / 1.477 / 0.979
expressions | `core.assignment.nested` | 22.69 | 3.118 / 2.963 / 2.773 | 3.054 / 2.916 / 2.740
expressions | `core.expression.list-unpacking` | 76.70 | 1.563 / 1.466 / 1.437 | 1.527 / 1.415 / 1.425
expressions | `core.comprehension.nested-filter` | 181.68 | 2.697 / 2.763 / 2.628 | 2.648 / 2.715 / 2.574
expressions | `core.expression.repr-format` | 82.25 | 1.662 / 1.743 / 1.719 | 1.653 / 1.804 / 1.728
iteration | `core.iter.zip` | 23.28 | 2.869 / 2.817 / 2.522 | 2.873 / 2.815 / 2.530
iteration | `core.iter.enumerate` | 20.04 | 0.806 / 0.763 / 0.659 | 0.817 / 0.762 / 0.663
iteration | `core.iter.reversed` | 14.22 | 1.909 / 1.744 / 1.618 | 1.925 / 1.767 / 1.658
iteration | `core.iter.map` | 35.74 | 2.254 / 2.055 / 1.952 | 2.288 / 2.069 / 1.944
iteration | `core.iter.filter` | 35.36 | 2.205 / 1.975 / 1.883 | 2.198 / 1.944 / 1.862
iteration | `core.dict.pairs` | 21.88 | 5.547 / 6.349 / 6.985 | 5.523 / 6.233 / 6.970
iteration | `core.unpack.star` | 96.80 | 4.297 / 4.354 / 4.336 | 4.281 / 4.366 / 4.374
iteration | `core.comprehension.list` | 12.76 | 1.782 / 1.193 / 1.369 | 1.773 / 1.187 / 1.359
iteration | `core.comprehension.dict` | 21.46 | 3.322 / 3.433 / 4.059 | 3.365 / 3.437 / 3.987
iteration | `core.comprehension.set` | 16.05 | 3.741 / 3.739 / 4.103 | 3.739 / 3.799 / 4.103
iteration | `core.comprehension.generator` | 16.26 | 1.252 / 1.182 / 1.082 | 1.356 / 1.185 / 1.084
iteration | `core.set.contains` | 32.71 | 1.589 / 1.738 / 1.747 | 1.573 / 1.729 / 1.758
iteration | `core.call.unpack` | 86.84 | 8.365 / 8.190 / 8.057 | 8.307 / 8.299 / 8.071
iteration | `core.int.wide` | 65.00 | 1.802 / 1.862 / 1.830 | 1.794 / 1.842 / 1.795
iteration | `core.int.divmod` | 62.01 | 2.132 / 2.096 / 1.969 | 2.126 / 2.054 / 1.944
iteration | `core.float.arithmetic` | 20.67 | 0.359 / 0.320 / 0.318 | 0.359 / 0.315 / 0.318
iteration | `core.list.slice` | 101.52 | 2.783 / 2.854 / 2.867 | 2.840 / 2.889 / 2.907
iteration | `core.exception.finally` | 80.36 | 2.934 / 2.742 / 2.705 | 2.950 / 2.698 / 2.704
iteration | `core.control.boolean` | 16.72 | 0.660 / 0.666 / 0.564 | 0.554 / 0.547 / 0.539
iteration | `core.control.match` | 55.22 | 1.392 / 1.309 / 1.264 | 1.329 / 1.259 / 1.231
library | `python.stdlib.math` | 754.01 | 11.227 / 11.373 / 11.371 | 11.345 / 11.440 / 11.428
library | `python.stdlib.utility-templates` | 3066.40 | 20.474 / 19.879 / 20.548 | 20.637 / 19.947 / 20.629
library | `python.stdlib.bound-generator-context` | 1937.69 | 11.870 / 11.702 / 11.724 | 11.927 / 11.763 / 11.654
library | `python.stdlib.imported-generator-context` | 1771.99 | 7.014 / 6.926 / 6.921 | 6.791 / 6.809 / 6.885
library | `python.builtins.locals-snapshot` | 1163.39 | 2.311 / 2.288 / 2.308 | 2.316 / 2.246 / 2.279
library | `python.generators.optional-receiver` | 326.22 | 4.998 / 5.180 / 5.258 | 5.127 / 5.228 / 5.186
library | `python.copy.deepcopy-memo` | 2599.87 | 1.013 / 1.010 / 1.004 | 1.043 / 1.016 / 1.000
library | `python.imports.local-shadow` | 631.09 | 1.374 / 1.356 / 1.363 | 1.397 / 1.383 / 1.380
library | `python.stdlib.unicode-lookup` | 242.68 | 220.142 / 223.076 / 217.045 | 219.703 / 221.856 / 218.116
library | `python.stdlib.copyreg` | 1685.36 | 2.553 / 2.591 / 2.524 | 2.551 / 2.564 / 2.520
library_xml | `python.stdlib.xml-sax-text` | 2203.58 | 1.684 / 1.656 / 1.660 | 1.673 / 1.685 / 1.688
library_xml | `python.stdlib.xml` | 74838.01 | 16.545 / 16.904 / 16.242 | 16.490 / 16.448 / 16.443
operations | `python.functions.boxed-result-hints` | 24.65 | 0.805 / 0.646 / 0.625 | 0.680 / 0.655 / 0.582
operations | `python.names.builtin-value-aliases` | 40.08 | 1.881 / 1.561 / 1.387 | 1.898 / 1.564 / 1.445
operations | `python.str.format-members` | 220.91 | 6.324 / 6.053 / 6.170 | 6.427 / 6.080 / 6.266
operations | `python.str.special-members` | 177.08 | 4.829 / 4.402 / 4.386 | 4.607 / 4.432 / 4.435
operations | `python.sequence.index-keys` | 72.60 | 3.435 / 3.420 / 3.352 | 3.367 / 3.408 / 3.396
operations | `python.numbers.type-members` | 50.42 | 0.214 / 0.182 / 0.163 | 0.225 / 0.169 / 0.161
operations | `python.builtins.member-argument-errors` | 340.15 | 4.023 / 4.011 / 4.031 | 4.076 / 4.082 / 4.018
operations | `python.str.split` | 237.42 | 2.609 / 2.644 / 2.545 | 2.589 / 2.673 / 2.553
operations | `python.str.upper` | 75.12 | 2.458 / 2.452 / 2.295 | 2.511 / 2.379 / 2.283
operations | `python.dict.display-unpacking` | 143.54 | 2.021 / 2.042 / 1.994 | 2.019 / 1.978 / 1.957
operations | `python.sequence.read-only-locals` | 78.26 | 1.268 / 1.306 / 1.215 | 1.265 / 1.247 / 1.192
operations | `python.calls.exact-positional` | 25.13 | 1.406 / 1.290 / 1.302 | 1.206 / 1.304 / 1.287
operations | `python.fstrings.inequality` | 24.27 | 3.138 / 3.000 / 2.903 | 3.131 / 3.056 / 2.900
operations | `python.list.unbound-contains` | 76.03 | 0.447 / 0.438 / 0.413 | 0.455 / 0.475 / 0.424
patterns | `core.pattern.singleton` | 24.80 | 0.849 / 0.887 / 0.750 | 0.859 / 0.883 / 0.769
patterns | `core.pattern.extended-sequence` | 82.37 | 1.895 / 1.998 / 1.943 | 1.999 / 1.972 / 1.960
patterns | `core.pattern.mapping` | 178.71 | 1.577 / 1.527 / 1.561 | 1.585 / 1.508 / 1.544
patterns | `core.pattern.class` | 149.27 | 3.285 / 3.381 / 3.322 | 3.288 / 3.389 / 3.326
primitives | `core.primitive.loop` | 17.33 | 0.598 / 0.515 / 0.483 | 0.598 / 0.514 / 0.473
primitives | `core.primitive.range` | 10.88 | 0.772 / 0.620 / 0.633 | 0.765 / 0.619 / 0.646
primitives | `core.primitive.call` | 27.87 | 0.712 / 0.650 / 0.573 | 0.714 / 0.648 / 0.569
primitives | `core.primitive.call_value` | 27.33 | 1.440 / 1.395 / 1.237 | 1.358 / 1.312 / 1.233
primitives | `core.primitive.loaded_method` | 33.49 | 1.094 / 1.286 / 1.243 | 1.090 / 1.271 / 1.236
primitives | `core.primitive.snapshot_method` | 33.30 | 1.008 / 0.731 / 0.671 | 1.022 / 0.735 / 0.656
primitives | `core.primitive.kwcall` | 38.94 | 0.627 / 0.549 / 0.494 | 0.605 / 0.561 / 0.481
primitives | `core.primitive.method` | 32.42 | 1.040 / 0.960 / 0.820 | 1.048 / 0.925 / 0.820
primitives | `core.primitive.attr` | 22.66 | 0.976 / 0.956 / 0.891 | 0.969 / 0.953 / 0.893
primitives | `core.primitive.instance` | 70.54 | 1.500 / 1.404 / 1.412 | 1.508 / 1.395 / 1.356
primitives | `core.primitive.tuple` | 25.79 | 0.608 / 0.546 / 0.503 | 0.612 / 0.496 / 0.524
primitives | `core.primitive.list` | 45.57 | 0.401 / 0.363 / 0.319 | 0.334 / 0.358 / 0.325
primitives | `core.primitive.dict` | 61.36 | 2.322 / 2.238 / 2.139 | 2.238 / 2.244 / 2.164
primitives | `core.primitive.dict_get` | 21.30 | 1.222 / 1.063 / 0.914 | 1.250 / 1.091 / 0.908
primitives | `core.primitive.dict_set` | 17.99 | 1.245 / 1.222 / 1.177 | 1.254 / 1.222 / 1.214
primitives | `core.primitive.list_append` | 21.52 | 1.016 / 0.897 / 0.846 | 0.905 / 0.912 / 0.844
primitives | `core.primitive.list_iter` | 11.83 | 1.455 / 1.181 / 0.928 | 1.455 / 1.153 / 0.954
primitives | `core.primitive.str_concat` | 58.73 | 1.559 / 1.359 / 1.349 | 1.546 / 1.406 / 1.337
primitives | `core.primitive.int_str` | 54.68 | 0.873 / 0.771 / 0.748 | 0.770 / 0.742 / 0.756
primitives | `core.primitive.fstring` | 89.45 | 1.417 / 1.312 / 1.291 | 1.329 / 1.304 / 1.289
primitives | `core.primitive.encode` | 50.85 | 5.206 / 5.106 / 5.192 | 4.911 / 5.133 / 5.246
primitives | `core.primitive.json` | 1801.89 | 5.181 / 5.137 / 5.155 | 5.252 / 5.117 / 5.148
primitives | `core.primitive.closure` | 125.15 | 5.026 / 4.991 / 5.290 | 5.079 / 5.098 / 5.307
primitives | `core.primitive.try` | 26.14 | 0.624 / 0.468 / 0.450 | 0.621 / 0.458 / 0.460
primitives | `core.primitive.raise` | 91.71 | 3.103 / 3.279 / 3.274 | 3.338 / 3.259 / 3.250
primitives | `core.primitive.generator` | 24.90 | 2.836 / 2.755 / 2.760 | 2.711 / 2.721 / 2.807
primitives | `core.primitive.clock` | 45.45 | 2.158 / 2.189 / 2.207 | 2.106 / 2.155 / 2.173
protocols | `core.operator.matrix-product` | 65.81 | 1.467 / 1.519 / 1.521 | 1.560 / 1.591 / 1.550
protocols | `core.exception.except-star` | 1556.15 | 39.413 / 38.980 / 39.562 | 39.578 / 39.066 / 39.417
statements | `core.control.if-elif` | 39.08 | 0.465 / 0.442 / 0.421 | 0.462 / 0.461 / 0.431
statements | `core.control.for-else` | 80.55 | 0.378 / 0.344 / 0.322 | 0.377 / 0.354 / 0.314
statements | `core.control.while-else` | 43.35 | 0.761 / 0.744 / 0.642 | 0.845 / 0.679 / 0.641
statements | `core.control.continue` | 24.34 | 0.580 / 0.489 / 0.471 | 0.606 / 0.559 / 0.474
statements | `core.control.match-or` | 35.50 | 0.522 / 0.419 / 0.426 | 0.510 / 0.457 / 0.435
statements | `core.control.implicit-return` | 32.98 | 0.787 / 0.674 / 0.651 | 0.845 / 0.676 / 0.637
statements | `core.scope.global` | 26.98 | 2.604 / 2.613 / 2.320 | 2.566 / 2.470 / 2.277
statements | `core.scope.nonlocal` | 41.92 | 1.143 / 1.037 / 1.035 | 1.094 / 1.058 / 1.021
statements | `core.scope.delete-local` | 107.87 | 1.795 / 1.676 / 1.642 | 1.682 / 1.611 / 1.613
statements | `core.call.positional-only` | 23.81 | 0.769 / 0.674 / 0.621 | 0.625 / 0.642 / 0.632
statements | `core.call.defaults` | 42.28 | 0.604 / 0.525 / 0.447 | 0.515 / 0.531 / 0.434
statements | `core.call.keyword-only` | 40.50 | 1.953 / 1.990 / 1.669 | 1.853 / 1.998 / 1.745
statements | `core.call.varargs` | 41.68 | 3.246 / 3.118 / 3.088 | 3.632 / 3.114 / 3.147
statements | `core.call.varkw` | 89.32 | 3.031 / 2.918 / 2.775 | 2.866 / 2.859 / 2.841
statements | `core.call.binding-error` | 241.41 | 8.788 / 8.376 / 8.204 | 8.858 / 8.447 / 8.219
statements | `core.call.recursion` | 106.30 | 0.530 / 0.485 / 0.495 | 0.528 / 0.497 / 0.513
statements | `core.closure.escaped-cell` | 113.92 | 4.714 / 5.086 / 4.815 | 4.913 / 5.097 / 4.844
statements | `core.closure.lambda-default` | 84.55 | 7.352 / 7.414 / 6.682 | 7.478 / 7.560 / 6.778
statements | `core.call.decorated` | 43.69 | 3.890 / 3.848 / 3.757 | 3.968 / 3.833 / 3.771
statements | `core.exception.else` | 59.07 | 1.801 / 1.649 / 1.604 | 1.863 / 1.745 / 1.628
statements | `core.exception.reraise` | 149.40 | 3.970 / 4.063 / 4.038 | 4.125 / 4.120 / 4.113
statements | `core.exception.explicit-cause` | 259.97 | 3.340 / 3.439 / 3.301 | 3.468 / 3.438 / 3.282
statements | `core.exception.return-finally` | 35.91 | 0.914 / 0.881 / 0.857 | 0.916 / 0.880 / 0.824
statements | `core.exception.assertion` | 71.86 | 3.449 / 3.046 / 2.986 | 3.206 / 3.056 / 3.020

## Compilation

Cold compile wall time in seconds, separate from execution.

Group | pcc0 | pcc1
--- | ---: | ---:
annotations | 11.376 | 11.450
async_protocols | 5.323 | 5.657
builtin_async | 5.061 | 5.202
builtin_containers | 5.219 | 5.803
builtin_names | 67.921 | 113.176
builtin_numbers | 5.152 | 5.079
builtin_objects | 7.793 | 7.387
builtin_site | 53.074 | 93.949
builtin_streams | 13.379 | 15.815
classes | 5.955 | 5.650
data_model | 5.184 | 5.167
declarations | 13.371 | 20.099
expressions | 4.981 | 5.008
iteration | 4.998 | 4.869
library | 16.342 | 25.620
library_xml | 53.104 | 92.106
operations | 4.956 | 4.920
patterns | 4.885 | 4.728
primitives | 7.008 | 9.628
protocols | 5.066 | 5.495
statements | 5.173 | 5.257

## SHA-256 inputs

- suite `854f72feee653a5516850a53017cabd853952af5a247ab93cd2730806b9506ee`
- source `c83fafc81c9a7a2a3622f5afb9d9468bd463dc36ebad7f61f3b30ec88c02f4a0`
- runtime `6a4717362b5412ac9083f09b07b3fee4756fde23e3f954aec97df1a971669d77`
- cpython `e8125c660411f8a750943afc81c3ba72e88e92335647bf996236fbf1caf7e617`
- pcc1 `493f23a08a213a2930e539156cd64eafb129a5df2498863eb58ce5ae5ecfd9ce`
