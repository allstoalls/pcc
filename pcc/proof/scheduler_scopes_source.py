"""Actual successful scheduler and raw-queue ownership paths.

True is one acquired local lease, False is one consumed lease. The three
IO ownership-transfer functions include a synthetic token move at their
successful return or entry, not an extra runtime lock/unlock. All six
ordinary IO consumers separately balance that token with the actual end
call. Repeated immutable scheduler_locked conditions are correlated;
failure and short-circuit branches never acquire a lease. Loops preserve
the entering depth, even where a nonblocking syscall may retry EINTR.
A second projection removes the *ordinary* direct no-park events so a
scheduler/queue unlock cannot consume a caller-supplied no-park level,
and a physical mutex may not be recursively acquired. The actual
scheduler-lock bit independently bars suspension. The timed carrier wait
keeps the no-park depth, so _enter_exited returns 0 and it remains counted
as running; this bounds the nominal timeout request, not scheduling delay.
"""
from __future__ import annotations

from pcc.proof.runtime import Nat, Bool

# py_asyncio_io_runtime.py:py_virtual_thread_tcp_accept_observe: balanced, 3 paths, 9bb60ccdb8559a230597d1a09de451106779b0a1ff1653e15513d40fee59819d
# py_asyncio_io_runtime.py:py_virtual_thread_tcp_connect_observe: balanced, 3 paths, 09a64b193a92e0ce8e316ee59e1eea8811c075a380d2b716e92211128e7b7889
# py_asyncio_io_runtime.py:py_virtual_thread_tcp_recv_observe: balanced, 3 paths, 89c16d700296903117dd77b5d4a29fbbb309fa8dd3b99173b76723b8fdc2a6d0
# py_asyncio_io_runtime.py:py_virtual_thread_tcp_send_observe: balanced, 3 paths, 9cdf6f1c7df058b56ae6a93affac39d887a2923cb83fa8725b0640937dfd6829
# py_asyncio_io_runtime.py:py_virtual_thread_tcp_close: balanced, 2 paths, 23d7489ef4710412e433277f2c4ffd87646efacbe4f975b0fe00d37092914ce6
# py_asyncio_io_runtime.py:py_virtual_thread_tcp_close_quiet: balanced, 2 paths, 4aa1a7d5e8f3c46df0daa7fd784d6ef73a7e9071030dc065df93100312c5da41
# py_virtual_thread_runtime.py:_scheduler_signal_unlocked: balanced, 2 paths, 4d664bf0450c39b91a21c7dc7a511640b2dcc18247c9490b5855e4be323e29d1
# py_virtual_thread_runtime.py:_ready_alloc: balanced, 1 paths, d523ba612970626a7731795f9c606d71dcded656f0e2c0e5f78b9dd3250620a6
# py_virtual_thread_runtime.py:_channel_group_alloc: balanced, 1 paths, d7ae8c51ff0ea7b4a604e94579fec6631ceb4cb8159f6e3c4c06970be5307d25
# py_virtual_thread_runtime.py:_channel_group_recycle: balanced, 1 paths, cf270e03042fec45ac3e26e905ab462e7130674c37c76f44257310118e2921dd
# py_virtual_thread_runtime.py:_ready_release: balanced, 2 paths, afac3b4eb748486d97808d3d0bfd02f3b55441fda3eb76cc61f1c513d6393cb8
# py_virtual_thread_runtime.py:_join_alloc: balanced, 1 paths, e563145637838f9be5041b4dadc1b4eece25a07d0f6fc1d0e153376b101ecee1
# py_virtual_thread_runtime.py:_join_recycle: balanced, 1 paths, 3c3b61a958f955b63b077715c096a46d1009e92ed77c5baf5383f1d609c4b6f6
# py_virtual_thread_runtime.py:_carrier_push: balanced, 1 paths, 3fc0647cc154c0b01e572942051470f34fe5aa08a3732077d6f6cf6f6e98eb79
# py_virtual_thread_runtime.py:_carrier_pop: balanced, 1 paths, 62d5c15fb29f538698b075d37f1334c6f8aadab1a5a71c5939b1d622bf75642a
# py_virtual_thread_runtime.py:_step_finished: balanced, 2 paths, b965ec344ce8172ce40dfe9af05482a6b16a72aebc0b8b90b58f0ae74aadde4b
# py_virtual_thread_runtime.py:_carrier_queues_open: balanced, 3 paths, 298fc210671a7d462e2698d294ab7e8c641adf9cd5202867ab68757225e8af8c
# py_virtual_thread_runtime.py:_carrier_queues_close: balanced, 3 paths, e2623a678dc1fef2d9ce9170057dd8c7636b2187b25946cb3c3bc0d340cb2de6
# py_virtual_thread_runtime.py:py_virtual_thread_channel_sender_clone: balanced, 2 paths, 6687bd285cc87cb132c57d32d7b2a343911b8b587a690336588f5c153f34200a
# py_virtual_thread_runtime.py:py_virtual_thread_channel_send_begin: balanced, 2 paths, 9d626f85c33e2c58b358c9c79fa693344494654aa8fdf1b1409d55a0fd5e53d7
# py_virtual_thread_runtime.py:py_virtual_thread_channel_send_result: balanced, 2 paths, ddbb86172b19a6e02f906739057903c21519275f51718270b687a3c78c9ddbee
# py_virtual_thread_runtime.py:py_virtual_thread_channel_recv_begin: balanced, 2 paths, b218521b0ac764e9666d9c4e02dace4b1a11ba783d6dc588bdb14cf68bafccae
# py_virtual_thread_runtime.py:_channel_result_tuple: balanced, 2 paths, da9e3f27fb61d983321c4953f789b51b98d12448713dc46f7a63fd86bd5123d7
# py_virtual_thread_runtime.py:py_virtual_thread_channel_close_sender: balanced, 2 paths, af532dd0335837b6965b14d7b9656474f8b0de686929edf4469b90a6e7d67caf
# py_virtual_thread_runtime.py:py_virtual_thread_channel_close_receiver: balanced, 3 paths, 3434130ec56715c722d092c3f1c9544e1df48fa645bc7648225919c46a8df0ba
# py_virtual_thread_runtime.py:py_virtual_thread_channel_select2_begin: balanced, 2 paths, ff65246ddf274d39c81d37cbf7a478d1431bceff4c77d7aebe9f3fdcffd96d97
# py_virtual_thread_runtime.py:_ready_node_take: balanced, 2 paths, 4594c45a397f523aed6f6f08d88b471b6c0691809384206c8db399df9bda0224
# py_virtual_thread_runtime.py:_dequeue_global: balanced, 2 paths, 1d7083a253f7932463b352eefe073b3f882b369062e808f488f508ef4604bcb7
# py_virtual_thread_runtime.py:_dequeue_io_ready: balanced, 3 paths, 30193cd9dfb40763aaec5e79a2f6df117a640d885a7c18b51b7ad44bd17f561b
# py_virtual_thread_runtime.py:_start_fresh_on_carrier: balanced, 4 paths, 76f0ba503b6f117945f4f92940babf86589144e007fd30f26a8655379278275e
# py_virtual_thread_runtime.py:py_virtual_thread_start: balanced, 2 paths, bad5adbc2cfbf3d6fd2f14ef82a00e78a18ec5ee35997a0c6ca397be6f16ce46
# py_virtual_thread_runtime.py:py_virtual_thread_park: balanced, 2 paths, dd404c33cb3e7f15947caf677758089c9747ff39ef6a0af8ce9d945326ada9bb
# py_virtual_thread_runtime.py:py_virtual_thread_unpark: balanced, 2 paths, cf190355fd16d5611de91041c5f97a970edc7cc53c13a3399dc664623707e5ff
# py_virtual_thread_runtime.py:py_virtual_thread_sleep: balanced, 2 paths, 93d4d1945b3c1518e7df2dc8c784a757aaa57ab0385302d196cd6ebacd58f5b8
# py_virtual_thread_runtime.py:py_virtual_thread_cancel_timer: balanced, 2 paths, e47221c400ccbb04d5cb2d12d9f22207050961cd746b597acc9c0fbc6d95a77c
# py_virtual_thread_runtime.py:py_virtual_thread_poll_timers: balanced, 3 paths, 69e91a133f8072cbcd31554672ae12036a08af19bd8c59beec6397e2b8eef367
# py_virtual_thread_runtime.py:py_virtual_thread_timer_count: balanced, 2 paths, ef469b55c2997aa5263405f6dcc05d59b5cabc7bda332f3edf16ef21e547e29d
# py_virtual_thread_runtime.py:py_virtual_thread_io_resource_register: balanced, 2 paths, 65683ab54abdf1635e1a9ce51e484dff2f101c24195d895dc99d0d0b9bd15854
# py_virtual_thread_runtime.py:py_virtual_thread_io_resource_generation: balanced, 2 paths, 2e7e99487bebac727d422e14a4977fa8035f09a72dac08eb9020197e119d1e08
# py_virtual_thread_runtime.py:py_virtual_thread_io_resource_operation_begin: transfer, 2 paths, 2163318eb20bfe87294fe877f93e7e2b7aaaba95b0a8af1300e50d5c2a742bf4
# py_virtual_thread_runtime.py:py_virtual_thread_io_resource_operation_end: transfer, 1 paths, cb7b5c7105f7d4d5cdfca7c4d2e796d3e33a3245cf785a0bec4a938af0a1bcaa
# py_virtual_thread_runtime.py:py_virtual_thread_io_resource_close_begin: transfer, 2 paths, 7f656ff34b5a78e98187975194e953a7c492f05d6cf046dbfbeeec1912aaf21a
# py_virtual_thread_runtime.py:_block_on_fd_common: balanced, 2 paths, 1436c94ef948cc1e4085f5097ffb4669ad7ce950f6d2c642b3bfd0758664eb28
# py_virtual_thread_runtime.py:py_virtual_thread_poll_io: balanced, 4 paths, 35ff0a8a137a581e2e12038a7a7e2f70589a5f77896db28c857a41622f4e2751
# py_virtual_thread_runtime.py:py_virtual_thread_io_wait_count: balanced, 2 paths, 45beb012279bcfca0c7023fffef09ace0c33593a227f226122ece4fad861b252
# py_virtual_thread_runtime.py:py_virtual_thread_io_wait_active: balanced, 2 paths, 277e233021f89236f4e885e987f052eb317a6b141212cbe9465b2868910ce1b7
# py_virtual_thread_runtime.py:py_virtual_thread_io_backend: balanced, 2 paths, 4b092b9028fbbff2d20ad8bdf109c18787930aa12c48be7318340e3dfc8b97ed
# py_virtual_thread_runtime.py:py_virtual_thread_carrier_queue_depth: balanced, 2 paths, d4246b08b96ed3fc7cff0226520349ac35d5dca48e9326b857a3a85bdbdd3028
# py_virtual_thread_runtime.py:py_virtual_thread_run_carrier_pool: balanced, 3 paths, 359d3d69dc4ee64f7fe87482fada0c3499de869c4ae37d40d967cfd3453ba5e9
# py_virtual_thread_runtime.py:_persistent_carrier_worker: balanced, 2 paths, d2b45eee2630184d1271b4e5f088326a7a2ecac303ffc410e35e963d6aa9da85
# py_virtual_thread_runtime.py:_carrier_pool_open: balanced, 4 paths, 7ada41e081836c604f68754e303a0a658e9ff109d4244f3d5ec5326dc50d8380
# py_virtual_thread_runtime.py:py_virtual_thread_carrier_pool_stop: balanced, 3 paths, 32675a035ab3a3e9027380c520fc0092e7a02970036377337ae6bababa8fbbfb
# py_virtual_thread_runtime.py:_cancel_deliver: balanced, 2 paths, c1ac575a1a16851308b271f34083ef1ac153b3c60b8cc68b9f86131d57e419ec
# py_virtual_thread_runtime.py:_cancel_requeue: balanced, 2 paths, 6c3b54641ea76106b7a21c8854c6661982d5f19c03e27d101a2961118ea93175
# py_virtual_thread_runtime.py:py_virtual_thread_cancel: balanced, 2 paths, b572697a39ed82c86b6e0d98fbd1c76d8c68a1fa532ba25be3739ad12c7ef00b
# py_virtual_thread_runtime.py:py_virtual_thread_cancel_complete: balanced, 2 paths, c05644bf50ea020bfa520751cb64cf3aa3b6907eb65946e74cfecff917a7eadf
# py_virtual_thread_runtime.py:py_virtual_thread_join: balanced, 2 paths, 524523669a08c931bc057e0653a2218cf978044bac6bd87a0189fd83f83d2d48
# py_virtual_thread_runtime.py:py_virtual_thread_join_result: balanced, 2 paths, 2ef5a79ef5b97919ec8574055aec6dc4dbaa41ddd108df96b2d9daa67f321895
# py_virtual_thread_runtime.py:_complete_running_unlocked: balanced, 2 paths, 3f5640f49a2909defac7c607ec6cef44fd92a0dc65471810c08063f738bd5acb
# py_virtual_thread_runtime.py:py_virtual_thread_complete: balanced, 2 paths, 11f857dd1ba2ce851688b815cf3c98a5c14c970be400645af31db36fa2ad48f4
# py_virtual_thread_runtime.py:py_virtual_thread_fail: balanced, 2 paths, ad093a4f57dbfcd398083e61e94938723419a3654bfdd3b496a501ea97644a79
# py_virtual_thread_runtime.py:py_virtual_thread_result: balanced, 2 paths, e081c50a1ab830eed50185c9d14182ba37adea4cbe5ad75523fdffbf203b7350
# py_virtual_thread_runtime.py:py_virtual_thread_exception: balanced, 2 paths, 1470ffe4d9b9abe06822425ccd1b21832394a2c7d48b9f537795a2756d96b320
# py_virtual_thread_runtime.py:py_virtual_thread_outcome: balanced, 2 paths, 0f1dd9b8465e0e1fad805aa0356e9d2494220121dbfb5706df160268c972ea29
# py_virtual_thread_runtime.py:py_virtual_thread_pin_reason_event_count: balanced, 3 paths, b6ce80bdebe446fa4f97dabd80fed34071abfa7e5ce7d81ecfee379201fb1ee7
# py_virtual_thread_runtime.py:py_virtual_thread_pin_enter: balanced, 2 paths, 73440b9b77c0815c01db0c9779c531eb71f237bdfaa1ae38944a4a91aea4974f
# py_virtual_thread_runtime.py:py_virtual_thread_pin_leave: balanced, 2 paths, b51947a4fbe18e8014eb6bc9a0e57a62a6568dddff7032c43d69d0231d9b36fe
# py_virtual_thread_runtime.py:py_virtual_thread_pin_count: balanced, 2 paths, 75e7173673629f8d15dd85bd00184fbed66676b95a0d5661e181014c450dd2ae

def scheduler_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        ([], 0),
        ([True], 1),
        ([True, False], 0),
        ([True, False, True], 1),
        ([True, False, True, False], 0),
        ([True, False, True, False, True, False], 0),
        ([True, True, False, False], 0)
    ]


def physical_paths() -> list[tuple[list[Bool],Nat]]:
    return [
        ([], 0),
        ([True], 1),
        ([True, False], 0),
        ([True, False, True], 1),
        ([True, False, True, False], 0),
        ([True, False, True, False, True, False], 0)
    ]


def may_enter_exited(registered: Bool,depth: Nat) -> Bool:
    return registered and depth==0


def carrier_timeout_ms() -> Nat:
    return 1
