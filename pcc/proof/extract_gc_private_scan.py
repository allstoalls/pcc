"""Bind private frame scan admission to actual construction and mutation."""
from pathlib import Path
import ast
import hashlib
import sys

from pcc.proof import extract
from pcc.proof.extract_root_transfer import normalized, validate_bindings
from pcc.proof.extract_primary_side_index import function
from pcc.proof import extract_gc_cext_stop_resume as resume

ROOT=Path(extract.RUNTIME)
PINS={'py_gen.py': {'_frame_list_raw': '6a0ed38f702f0ff855b5363a85e0205be75f0a0c364846e070841cc162902a22',
               'py_gen_frame_new': '987ba9e84c0a6d8f2b20e2851d4b5a0cd21b457988d7c0e9506404c1e4989419',
               'py_gen_frame_get': '9730fd9a5876960dab8a6f633a34b0e8a2d7a0c022bbc71be8d5fa4385194a16',
               'py_gen_frame_take': '7fc580b4b405be9d184dc8b73ec75afa0d5802fb2355af9cfddb8c04a2462c58',
               'py_gen_frame_set': '394cf0531e01462f7dc5e59b857e8aff46f223f3cb38b57c94565c6b4329a5f2',
               'py_gen_frame_save': 'e56df753204770652819525a3d29bc77958da16e618390450d628b295b182dde',
               'py_gen_frame_move': 'f022e63ad0de52a57cae20e7a411f16b54b254b6905efaabe58c78b3ab60562b',
               'py_gen_frame_take_group': '6f7178c4142d8a5b21ca71911b70dc751370731c4417e499e0c5f3ba9f0012c7',
               'py_gen_frame_clear_group': '53661f2961f3853f9d767dc9743674bae994398fe2a82007e97c041f196e3d99',
               '_set_send_value': '87329e49dae814ee2b512a0e2f96e5571765424679add6b5ba1c2ca47384a796'},
 'py_coroutine.py': {'py_continuation_set_slot': 'c9687b092c6cb57e00ebcf11d6e24d8ebf254f725563c8c876d9ea329410b59b',
                     'py_continuation_unmount': '22128d409505e471d1a48dca7973b4d2487d4d7bd9878a47811f9ed4fab57e11',
                     'py_coroutine_run': '78ffbdf89c103f888f4e6c1f1e07b1e27345cca74aaa3af6a2a16e8aa3e81b24',
                     'py_task_set_result': 'df22daf6717552649f3c7d0f2520799f90f928b7655c6324376e44e283c4afff',
                     'py_task_set_waiter': '6787fad8feae9223c83769370ee04d46a16388f107d6ea2115b06eb913dcd924'},
 'py_virtual_thread_runtime.py': {'_channel_group_reserve': '5bb95d21d4d6914bb01cdd1039a5846041b7e683a5a7565273f4ab2009b3f6b1',
                                 '_channel_group_release': 'f218de9199110dc5d0c195ff32886f11218fc555d2d281e40d86f09e2038bba6',
                                 '_channel_queue_push': '4f466e7ec94800dc82fa2c21f346e96bf0ec9a17942ea6d39024f9506b414148',
                                 '_channel_queue_unlink': '3b9beb332e00e6152749c5975408f8b5d083076af5240b668b5c610da6c9cdba',
                                 '_channel_queue_pop': '5bd9a361c730859a3b2567ac50f3ac33fe12e6ccc3ae7d3fce5c77056da94602',
                                 '_ready_commit': 'c2e0e80d440cbf116e6dc88f40b997150b4b14e93a576f17066a6407066ac744',
                                 '_pooled_node_root': '78bb0144a8e4ba7ffd6127c798fd146a3720f7ee429789cd5f2d9d08494d2c1c',
                                 '_channel_wake_recv_arm': '74c04d45ebed97c7a30790d416d7c1a7ff76bc2b67ea89d5cf4cf517fefd74a0',
                                 '_channel_store_immediate': '6b5879b5cd6470ad6e994c39d84c7bfc64d6c7f89678a21823f9d2c090b0c701',
                                 'py_virtual_thread_channel_select2_begin': 'ff65246ddf274d39c81d37cbf7a478d1431bceff4c77d7aebe9f3fdcffd96d97',
                                 '_ready_release': 'afac3b4eb748486d97808d3d0bfd02f3b55441fda3eb76cc61f1c513d6393cb8',
                                 '_channel_detach_wait_locked': '3a7d374bcccd6cf24dd0bbc60958f85e4bfc758be477564cb4180c130a5d51d2',
                                 '_channel_endpoint_new': 'c6fb90aa3cea448223a8d2cc578555fca519b846079428a76867899dc6dd4297',
                                 '_channel_fill_from_sender': '83b07f4e1ea44f6161269bc00146ec34b41730f7ab1cc7e7b2480de659d3c1b8',
                                 '_channel_pair_new': '621001f29b21c119738c81dc76b519f2d2a82c7ff9554bc005c539599bbbe7b7',
                                 '_channel_publish_ready': '278784431b0dac0e1c7d9f841e2372566014acc21f16ae34c6c03a87905447bf',
                                 '_channel_recv_now': '3f4b06bf470b2e22f083637278bf6f985862cecae3740d4b08e03573b72dfc28',
                                 '_channel_result_tuple': 'da9e3f27fb61d983321c4953f789b51b98d12448713dc46f7a63fd86bd5123d7',
                                 '_channel_ring_clear': 'fea943e090f41fa0479ef93c817a6c116909c5a3c540648382e1237c59961675',
                                 '_channel_ring_pop': '9d1d27c62f9f292f58808b007d1e4902596578b98b6d48c6c688395b7b009716',
                                 '_channel_ring_push': 'f3f5499751859db4e939bf19be3873983517fdb41d0bfce90e6eff05e26a5d96',
                                 '_channel_ring_slot': '20cebcc2c5c2df8f27e197572e9f4f4670111be762579a6ec19585c6ae79ddf3',
                                 '_channel_take_sender': '8bb4f9649526c17030c54e756dfcde8d53d9f009158707b74b0d856920d28f17',
                                 '_channel_task_clear': 'aa944e41efe08c6301c3d811bbd0f932d7e59b6d32f5ec896fd6c2bfd618b278',
                                 '_channel_terminal_cleanup_locked': 'c18444fe174c1e5fb22d92676d879e628a3d247829e69f54e632e6cf6af0ea2e',
                                 '_channel_wake_sender_arm': 'b0da94a629239c2c5abe27c7795dc5be8261b1b08d49828323391758ea3ffd12',
                                 '_run_ready_step': '099f5080c775b2f6708098507192eb9968b714b125c7af3519c51a825ec5fc3f',
                                 '_scheduler_lock': '49e7b154b171326778f6533311913b2f81ba262754c46624bec05b961a9e2c54',
                                 '_scheduler_unlock': 'e0d21530d70098159ac16ae5275353a68b016902dcd522b74ea1b1082a11fd7b',
                                 'py_virtual_thread_channel_close_receiver': '3434130ec56715c722d092c3f1c9544e1df48fa645bc7648225919c46a8df0ba',
                                 'py_virtual_thread_channel_recv_begin': 'b218521b0ac764e9666d9c4e02dace4b1a11ba783d6dc588bdb14cf68bafccae',
                                 'py_virtual_thread_channel_send_begin': '9d626f85c33e2c58b358c9c79fa693344494654aa8fdf1b1409d55a0fd5e53d7',
                                 'py_virtual_thread_channel_send_result': 'ddbb86172b19a6e02f906739057903c21519275f51718270b687a3c78c9ddbee',
                                 'py_virtual_thread_new': '4d337a9c1ae9c663f797b6eebadfba4d7b2df8a0381edfa305e86a664e35100a'},
 'py_exc_objects.py': {'py_exc_state': '3d9c6aac200534047b956a5c472bf297c8d2f5c96d510753917ac1d9f3ae4f31',
                                  'py_exc_state_ensure_slot': '53fbf702bdda35b1a1fed6ab1f0bd9cf4e1a7b2fa1af7097b0cfb39874a946c8',
                                  'py_exc_set_cause': '03cbc832603702de20f3893b053fc8271ef074cbc24fd47cea3e8c923bf3fe39',
                                  'py_exc_set_context': '9c0861a03bbbd2cfee073d6606bbd811f7ca2662fbc79cc63914f85f66b485a8',
                                  'py_exc_replace_dict': '43ebd86d0cdf943dda21701752a034bd9c632c1df2b0a4ef5ac8d3231d8744ee',
                                  '_exc_construct_body': '1a3e9925f475ac769cbce310e900ecf2bae4679e0b38a44aec93cc9b190d5f68',
                                  '_exc_construct_finish': 'e4dab002249416f39320bce5fded9b14dd155f24ffa91cec6cd8e664ba624696',
                                  '_exc_store_constructed_slot': 'b2b30dce5700c3b7ff0835ee342e6bfa118708bbf7542bb54700da7fbe882601',
                                  'py_exc_alloc': 'd3b9142f43e065cb00f5c75fa668e9247fad6f691156e23cb6c16eab323f77a6',
                                  'py_exc_new': '48a7a9c1dfedcaf6a2c968b846f60cb496bd32a60ec0e06e50ed4ba239039aa4',
                                  'py_exc_new_with_class': '24a20dac17669a21d0836ef0cffcf77c7a1292fac481321d97af212394b4a882',
                                  'py_exc_new_with_value': '8ac2b1cef2530a0b2a91f83475fce0ea90438d0f614a177b657224ad54e7c8cb',
                                  '_exception_keep': 'd50860e9cdfabdb0c4efba1bf0b33782a6d434990ce95e52416a4dcc5474ec67',
                                  '_exc_publish_record': '829056a5e1b832d39eaf2d4cc5e73efa9a87eacba4638b0d51c43fbe7e0644a0',
                                  'py_exc_set_args': '0de88c554dfc0554fcf176022af3efc095276bc921c97397de3f5535e4a3dc82',
                                  '_exc_new_alone': 'c7dab5a857451c746a467996286e90b48b135e5d62d977da5dc5ed0568aed362',
                                  '_exception_new_kept': 'ab5e889a908e2cd2bff28b22f9929879d263dd9d02f016a080d143a48a4250f9',
                                  'py_dealloc_exc': 'b75881b180b837e7e6bdb17470fb6b899bb68701b380646ff7355aa247d08a22'},
 'py_exc_traceback.py': {'py_exc_set_traceback': 'e8d87d832f99e90a5a90cd841f4e9f0c38b3f2f9e4060abef1602cae2443467c',
                                  'py_exc_traceback_object': '4fde92db4210548dca87f195836ef9e981684fc71e5f663f6c4b9d375ad20870'},
 'py_iter.py': {'_iter_new': '9f98615c29ec83c47b240b21c553daa03bbf4d65ca12053d6fc1033642ef8ea0',
                                  '_iter_new_watching': 'a9f62e22ae003fd0c3a41cdcdfa6d1697b8b9cbdbf12def32d326ceab871bb56',
                                  'py_dict_entries_iter': 'a9a71c29136bb578372fa95f6147f73c7a81d9b6bd04bea65183cfe3c4568e4f',
                                  '_dict_entries_next': 'a1f0cb0af30f8da8a67f4a5fa8c603e39cb1a977e86518d2ea61ddeea46c652e',
                                  '_watched_step_failed': 'e36d7fbb41fd41dd9f35f3d31256bc961f5e0554f2f5fb55f8384ce4cd07fb5b',
                                  '_obj_next_body': '5088c7b961b9f00cc15662e658e11df1aa2aec31a699a717bb1a4ba1fede1db5',
                                  'py_iter_copy': 'b748389764d9eab6e531c23981e3a75291c4163280f9a6a802344044c303b390',
                                  'py_obj_iter_next': 'd072e3e102442396ecf567a55d6ddbc23d8af37a9fd2628b6da893611de716c3'},
 'py_threading.py': {'py_threading_thread_new': '02c103121d40bff44b5a7a722ac495f23775c0f77e32790cdac289760ed592fe',
                 '_thread_invoke': 'dbd4a70cd8b4d366582e72bf23e0ad83d03f7d9c781d046aab4aa9fbb5bc5436',
                 'py_threading_thread_main': '01158c66dfe772a181eba7146205fca65bc29a47110d07a94d9f0b8ee9202035',
                 'py_threading_thread_start': 'eac7989c085d21e258b640441af58f2150c071dffbea1251923bb3968402b98d',
                 'py_dealloc_thread_thread': '749d432e95b6039eb4da7aaff7a58831f5363ceb4d08723551dcb17553624bdf',
                 'pcc_thread_gc_release_hold': 'f8a66025c8a1465986a7a37cbee4af0a23fbca1b8fb03a0bf2bf133bcc73ab2d'},
 'py_func.py': {'_func_new': '08052225466118a28d18b7c63405580913101d7c6f9cafe525f15b8d2762314e',
                                  '_new_method': 'fab0df81451535300051cd8ade1b4f70393bc81b76c50cfeb849a0482089783b',
                                  'py_func_attach_code_metadata': 'a5f9b5a97432dfcf25d2ee19c9b8c52991ddd8c3c0e79eb553793c9d4e8a4718',
                                  'py_func_set_defaults': 'f160ced2470d04072cbb2021a1616930d58d63c108a6e4229b636d15e2e6142f'},
 'py_obj_ops_dispatch.py': {'_func_member_dict': 'de40e78ec8f3eb43e90a1475d698b47e57039615bde719e08718eae44ab8263a',
                                  '_func_attribute_dict': '00f8a77f8e8c5335b6bd12acb7ddb694b3b342d2d63a14a44a35b5c19c497fb0',
                                  'pcc_obj_setattr_by_record': '1f58adf84419bdd04749e4d08927e2283439945f20ade8e92bb92a6a5ab3c9ed'},
 'py_class.py': {'py_property_keep_doc': '746ef8bf6d57f4f05a676f43bea88f380695a4581e536b361a7d4b15927a11de',
                                  'py_property_set_doc': 'a3fe2203313360e61a2e5b891309f194e59fc2304a192e9ec75ffeb9c867e496',
                                  'py_property_new_doc': '6682223cf029195e7bc2abb9bbd117b331f38ba7b15132b6981f8fd79eefc371',
                                  'py_class_attrs_dict': '7bf052437b190fb7caec404660075d0dbf1ecaa08606f43f3ead29ad807f89de',
                                  'py_class_attrs_retarget': '1f680626d24ebc79a6004ae01c3ee5e61d124223ca84c86eb31e5e0cf4bd7fd3',
                                  'py_class_set_metaclass': '237b04e97023d1107b19344fc30cb42461efec3c5f4344458859b0e279783002',
                                  'py_class_add_method': '0106c6f747e21a97d8c5dadbbadecd6ae94e4ce5059686e5f512bf52ae488774',
                                  'py_class_setattr': '60524516e15ea2269437a21437dab04c2a61690128d7c1686d19b3a393c63a96'},
 'py_class_create.py': {'py_class_new': '8c4fca6285a8316546070f35d3f25a11b63edc4fb536d064a87b6d41a6a9d337', '_class_new_body': '392568ca0d22914e6b9498c78498a11680e2fc9762143c1ae90df48e5e6e3e6d'},
 'py_tuple.py': {'py_tuple_new': '1a4fc3f030e19a837042e34a3f3ee9640d64761297fd098a6d230a91960467ef',
                                  'py_tuple_set_item': 'e6b5e8fce6769de618ab4c1cab940e97390c66a2d24b2afda169bfc91cf7a491',
                                  'py_tuple_from_owned_roots': '5a37865770509d87ac0e3d7fff0a4b6b7032ca38511fe124c26c2b5673dfc949',
                                  '_tuple_item_can_participate_in_cycle': 'fd77fe283cb049fada8e37bf170d2a185b80cc707dccdfa4385f4c106898833d',
                                  '_tuple_track_if_needed': '75082fc7971084190b190d01e1e9f918553a1792029ebc81b8d4eac8fa85fadd'},
 'py_capi_collections_runtime.py': {'PyTuple_New': '729e791cd130bc908e9ae00443479ee04996b1c75757576c4238ef5bb73136c5',
                                  'PyTuple_SetItem': 'e09df645ef6cc14bfbe27f8f3488eadf048363b064791a47fa0476e70878ec2d'},
 'py_obj.py': {'pcc_gc_store_field_ptr': '96dffc62aca59ec8499f702be81c03898055aeff2d1a675e3ecda70468046978',
               'pcc_gc_alloc': '18570384dfcca6009e96de458570868056767005e32edb255e7a752d2db707e2',
               'pcc_gc_store_ptr': '6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b'},
 'freestanding_allocator.py': {'pcc_allocator_alloc_live_alone': 'b34b80f9d4836c748b0c284841b503b1f4f1dbba7535c6311b28c6846039283a'},
 'freestanding_gc_tracking.py': {'py_gc_track': 'b1910cf03239fef210f28dafa25e00e7f394cb6e7a748d41aabdc596253ad159',
                                 'py_gc_untrack': '7760cdb822d89c92ad1073737410585cfaf172cf43974e522f4b3f185e580fae',
                                 '_release_tracked_view': '5507b596046203f058eaa4c2a4dccfcc5a9b37ef19bef4622e4013f97da76605',
                                 'pcc_gc_tracking_enter_flag_mode': 'a8ba2868fe71d37cc938aaf268c2677f06a5042c855e48c806fb26d5a300b5fa'},
 'freestanding_gc_cycle_incremental.py': {'_scan_requires_stop': '4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c',
                                             '_scan': 'f38e0d9422473dab7977aadec49e255e2a1537d730cb70501d1e26386b9393a4',
                                             '_stop': 'c4f79411f619abf9a4bb981ec7948c9d967d1faa238df7de3a764ced104cb991',
                                             '_concurrent_batch': 'b36a7193dcc00302fd72851956bc310fe27e586a5c3ab25dbebdc29b522795d2',
                                             '_demote': '10ec559c5b6d411df06f241d0a2144f8ec537dab2e0fc5ddfcbb228996c5d794'},
 'freestanding_gc_object_slots.py': {'pcc_gc_visit_object_slots_slice': 'deafba0b66a9e880bb11c7b09f512830d5de8f1bee6f3d5479736b7b0fb221b5'}}

# What writes the owning slots of a file that is registered.
PINS['py_file_layers.py'] = {'pcc_file_layer': '0fca2f97496cf41e795b92e1f90644b6f314de778a68cc40b10643e05bb0110b',
                        'pcc_file_dict': '2ea9c36df5d89f53fc51cebfd47e358edc9c613f706b47f55b1fe3d498e1e12c',
                        '_detach': '011aef31d5ee7a44ef34f60996a05daeeb392570dbedeb81500052bdc0147311',
                        '_use_library_text': '0ed0d62c440f05483e324edfe7a507701b29f2511e09c08ef942f92a54b41734'}

# Actual descriptor publication, replace and common stripe paths.
DESCRIPTOR_PINS = {'py_class.py': {'py_classmethod_new': '749e89c949dfb40de36fecfdf08f2f3c363eeeaa2eeacf5ded055b8bc34c7444',
                 'py_staticmethod_new': 'f2fbc52f103e21533701c2d1ec664f2023543231105ea422310c95a7563b9faa',
                 '_instance_field_load': '498108c520475de6f00e1d405d362451348cc801d34a67b5abf2f1872f795034',
                 '_fields_lock_themselves': '42db361536e024c5c380b71f149ffd9da808e36ca7c42c483a1846d55f84f3d6'},
 'py_descriptor_members.py': {'_replace': 'fba00a311b5b716fcd6b734862ab433cf134c3e3555aaf14d767814406ef7d81',
                              '_init': '0a4bccb3a18b1bbd3d18d0465414f4157dc866a7d188433b30cdfcc5be0473b2',
                              '_new': 'ff82e9f51ed44f1d687778159839317a8bbdd3e01e26d7c8d8910f534780bd14'},
 'py_obj.py': {'_fields_lock_themselves': '94ebe0060e0fcf3b3fad1938ea3420b165fc1d7ddaefb15de57935bb010da020',
               'pcc_gc_counts_alone': '687c1a2456ebe8dbd93ab4f07a46b6d9cb975cd432d846a22db4d7d34f5b85f2',
               'pcc_gc_store_alone': 'b08baad3450215b0e6b995cc94368b7687e0996cf7b2b3a7e57749165203e985'},
 'freestanding_runtime_debug.py': {'publish_counts_alone': '463be07675577deb1a7074bfe1c5361c91cdf2301c61a140505f07b5f6a3c82b'},
 'freestanding_thread_kernel_pthread.py': {'pcc_container_lock': '6678866b7d0f7752235b7dd5cbb4c2f60eadae0326a1ee6b124ba8cc37eb68ba',
                                           'pcc_container_unlock': '585bcdfce1890acdf5462154a01ad9bf001ace30b5e6f38716d12d7258279293'},
 'freestanding_gc_cycle_incremental.py': {'_worker_start': '4471ecac0196676b235f295b76ce1546685a3ad97b0d1454b17909673c1ff6f0'}}
for file, pins in DESCRIPTOR_PINS.items():
    PINS.setdefault(file,{}).update(pins)

def stopped_types(root, constants):
    """The types that ``_scan_requires_stop`` compares the tag with, in its order."""
    body=function(ast.parse((root/"freestanding_gc_cycle_incremental.py").read_text()),"_scan_requires_stop").body
    chain=[stmt.test for stmt in body if isinstance(stmt,ast.If) and isinstance(stmt.test,ast.BoolOp)]
    if len(chain)!=1 or not isinstance(chain[0].op,ast.Or):
        raise ValueError("unsupported private scan types")
    tags=[]
    for part in chain[0].values:
        named=part.comparators[0] if isinstance(part,ast.Compare) and len(part.ops)==1 and isinstance(part.ops[0],ast.Eq) else None
        if (not isinstance(named,ast.Call) or ast.unparse(part.left)!="tag" or ast.unparse(named.func)!="abi_constant"
                or len(named.args)!=1 or not isinstance(named.args[0],ast.Constant)):
            raise ValueError("unsupported private scan types")
        tags.append(constants[named.args[0].value])
    return tags


def translate(root=ROOT):
    root=Path(root)
    for file, pins in PINS.items():
        tree=ast.parse((root/file).read_text())
        validate_bindings(tree,{name:("function",name) for name in pins})
        for name,wanted in pins.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=wanted:
                raise ValueError("unsupported private scan source: "+name)
    flag=ast.parse((root/"py_abi_constants.py").read_text())
    expected={"PY_FLAG_LIST_GENERATOR_FRAME":4194304,"PY_TYPE_LIST":5,
              "PY_TYPE_GEN":15,"PY_TYPE_COROUTINE":20,"PY_TYPE_TASK":28,
              "PY_TYPE_CONTINUATION":29,"PY_TYPE_VIRTUAL_THREAD":30,
              "PY_TYPE_VTHREAD_CHANNEL":31,"PY_TYPE_EXC":12,"PY_TYPE_FILE":13,"PY_TYPE_ITER":14,"PY_TYPE_THREAD":27,"PY_TYPE_TUPLE":7,"PY_TYPE_FUNC":9,"PY_TYPE_CLASS":10,"PY_TYPE_PROPERTY":101,"PY_TYPE_CLASSMETHOD":102,"PY_TYPE_STATICMETHOD":103}
    for name,value in expected.items():
        wanted=normalized(ast.parse(f"{name} = {value}").body[0])
        if sum(normalized(node)==wanted for node in flag.body)!=1:
            raise ValueError("unsupported private scan flag/type: "+name)
    # The generated ABI is part of the same source binding. The compiler
    # uses the generated mapping for _scan_requires_stop.
    from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS
    if ABI_CONSTANTS["object.list.generator_frame_flag"]!=4194304:
        raise ValueError("unsupported private scan ABI flag")
    for name,value in (("list",5),("gen",15),("coroutine",20),("task",28),("continuation",29),("virtual_thread",30),("vthread_channel",31),("exc",12),("file",13),("iter",14),("thread",27),("tuple",7),("func",9),("class",10),("property",101),("classmethod",102),("staticmethod",103)):
        if ABI_CONSTANTS["object.type."+name]!=value:
            raise ValueError("unsupported private scan ABI tag")
    for key,value in {
        "object.pointer.size":8,
        "object.vthread_channel.core.kind_offset":16,
        "object.vthread_channel.core.capacity_offset":24,
        "object.vthread_channel.core.items_offset":128,
        "object.vthread_channel.endpoint.core_offset":24,
        "object.virtual_thread.channel_owner_a_offset":136,
        "object.virtual_thread.channel_owner_b_offset":144,
        "object.virtual_thread.channel_value_offset":168,
        "object.virtual_thread.channel_arm_a_offset":152,
        "object.virtual_thread.channel_arm_b_offset":160,
    }.items():
        if ABI_CONSTANTS[key]!=value:
            raise ValueError("unsupported scheduler slot ABI: "+key)
    resume.translate(root/"freestanding_gc_cycle_incremental.py")
    stopped=" or ".join(f"tag == {tag}" for tag in stopped_types(root,ABI_CONSTANTS))
    return '''"""Completed private-slot admission and cursor projection.

A successful retained concurrent scan still is not ownership of the
mutable slot. The classified families return the existing stopped sentinel.
The LIST flag is type-specific and set by the private frame constructor;
unmarked lists use the ordinary synchronized list entry. Virtual thread
and channel pointer readers use stopped turns, not the scheduler mutex.
Exception, iterator and file mutable owner slots use stopped turns too.
Tuple construction can become tracked before its remaining plain stores;
function members and class metadata are mutable after tracking.
Descriptors publish initial owner slots before tracking. Derived property
doc lookup may expose the tracked descriptor via gc.get_objects(); the late
write, reinitialization, public mutations and concurrent visits all use
the same container stripe in container mode.
Object/flag
identity, a successful stop and the existing exact disposition proof are
premises. The Done value below is only the absence of a request in this
projection, not a completed physical visit. No statement about other
object families is made here. A raw writable instance dictionary alias has a
separate post-stripe admission in gc_instance_dict_alias_source.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat
from pcc.proof.gc_cext_stop_resume_source import NeedStop, Done, ScanResult

def payload_edges(outside:Nat,waiting:Bool,ring:Bool)->Nat:
    # Only the two distinct owning slots are projected. The queue arm
    # points to a raw group whose root owns the task, not its payload.
    return outside+(1 if waiting else 0)+(1 if ring else 0)

def publish_ring(outside:Nat,accepted:Bool)->Nat:
    return payload_edges(outside,True,accepted)

def retire_waiter(outside:Nat,accepted:Bool)->Nat:
    return payload_edges(outside,False,accepted)

def private_list(tag: Nat, flag: Bool) -> Bool:
    return tag == 5 and flag

def requires_stop(tag: Nat, flag: Bool, cext: Bool) -> Bool:
    return cext or '''+stopped+''' or private_list(tag, flag)

# The actual scan enters this stripe for all three exact descriptor tags.
def descriptor_stripe(tag:Nat)->Bool:
    return tag == 101 or tag == 102 or tag == 103

# The ordinary initial private stores precede tracking. After that cut,
# constructor-derived doc and public replacement both use the field transaction.
def write_needs_field_transaction(tracked:Bool)->Bool:
    return tracked

def stopped_request(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->Bool:
    return concurrent and live and requires_stop(tag,flag,cext)

def request_projection(tag:Nat,flag:Bool,cext:Bool,concurrent:Bool,live:Bool)->ScanResult:
    return NeedStop() if stopped_request(tag,flag,cext,concurrent,live) else Done()
'''

if __name__=="__main__":
    sys.stdout.write(translate())
