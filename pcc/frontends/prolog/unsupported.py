"""Builtins of Scryer Prolog that are not compiled yet, with the code of the diagnostic."""

STREAMS = "prolog.unsupported.streams"
READING = "prolog.unsupported.read-term"
DATABASE = "prolog.unsupported.dynamic-database"
FLAGS = "prolog.unsupported.prolog-flags"

UNSUPPORTED = {}
for _code, _names in (
    (STREAMS, "at_end_of_stream/0 at_end_of_stream/1 close/1 close/2 current_input/1 current_output/1 "
              "flush_output/0 flush_output/1 get_byte/1 get_byte/2 get_char/1 get_char/2 get_code/1 get_code/2 nl/1 "
              "open/3 open/4 peek_byte/1 peek_byte/2 peek_char/1 peek_char/2 peek_code/1 peek_code/2 put_byte/1 "
              "put_byte/2 put_code/2 put_char/2 set_input/1 set_output/1 set_stream_position/2 stream_property/2 "
              "write/2 writeq/2 write_canonical/2 write_term/3"),
    (READING, "read/1 read/2 read_term/2 read_term/3"),
    (DATABASE, "abolish/1 current_predicate/1"),
    (FLAGS, "current_prolog_flag/2 set_prolog_flag/2"),
    ("prolog.unsupported.findall-with-tail", "findall/4"),
    ("prolog.unsupported.cyclic-terms", "acyclic_term/1"),
    ("prolog.unsupported.write-term", "write_term/2"),
    ("prolog.unsupported.goal-expansion", "goal_expansion/2 term_expansion/2 expand_goal/3 expand_term/2"),
    ("prolog.unsupported.declaration-as-goal", "dynamic/1 discontiguous/1 multifile/1 initialization/1 module/2 "
                                               "use_module/1 use_module/2 meta_predicate/1 consult/1 ensure_loaded/1"),
    # Exports of libraries that are here without them.
    ("prolog.unsupported.library-predicate", "bb_b_put/2 bb_get/2 bb_put/2 call_cleanup/2 setup_call_cleanup/3 "
                                             "call_residue_vars/2 call_with_inference_limit/3 copy_term/3 "
                                             "copy_term_nat/2 partial_string/1 partial_string/3 partial_string_tail/2 "
                                             "call_with_error_context/2 phrase/4 phrase/5"),
):
    for _name in _names.split():
        _name, _arity = _name.rsplit("/", 1)
        UNSUPPORTED[_name, int(_arity)] = _code
