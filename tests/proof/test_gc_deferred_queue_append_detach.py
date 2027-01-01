"""The actual successful raw FIFO append and detach preserve physical queue rows."""
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract_deferred_queue_words

PROOF = Path(extract_deferred_queue_words.__file__).parent


def test_actual_queue_word_source():
    assert extract_deferred_queue_words.translate() == (PROOF/'deferred_queue_words_source.py').read_text()


def test_independent_queue_append_and_detach(tmp_path):
    cert = tmp_path / 'queue-append-detach.cert'
    modules = ('gc_deferred_queue_append_run.py', 'gc_deferred_queue_append_empty.py',
               'gc_deferred_queue_empty_frame.py', 'gc_deferred_queue_detach.py',
               'gc_deferred_queue_link_tail.py', 'gc_deferred_queue_append_nonempty.py')
    for command in ([sys.executable, '-m', 'pcc.proof', 'export', str(cert), *[str(PROOF/m) for m in modules]],
                    [sys.executable, '-m', 'pcc.proof.recheck', str(cert)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
