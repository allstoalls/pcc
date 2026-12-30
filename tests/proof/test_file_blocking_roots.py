from pathlib import Path
import shutil
import subprocess
import sys
import pytest
from pcc.proof import extract_file_blocking_roots as source


def test_current_file_root_window():
    assert source.translate() == Path('pcc/proof/file_blocking_roots_source.py').read_text()


@pytest.mark.parametrize('name,old,new', [
    ('py_file.py', 'pcc_gc_frame_enter(global_addr("pcc_file_owned_map"), slots)\n    index: int = 0',
     'pass\n    index: int = 0'),
    ('py_file.py', 'if pcc_gc_root_copy_borrowed(ptr_add(slots, index * _FILE_BYTES), ptr_add(borrowed, index * _FILE_BYTES)) < 0:',
     'if False:'),
    ('py_file.py', 'received: int = fread(target, 1, count, fp)\n    pcc_file_blocking_leave(entered)',
     'pcc_file_blocking_leave(entered)\n    received: int = fread(target, 1, count, fp)'),
    ('py_file.py', '_FILE_FIRST = 0', '_FILE_FIRST = 5'),
    ('freestanding_thread_kernel_pthread.py', '_thread_record_mark(2, frame)',
     '_thread_record_mark(0, frame)'),
    ('freestanding_thread_kernel_pthread.py', '_thread_record_mark(0, null())\n    _world_store_i64(\n        global_addr("pcc_exited_thread_count_py")',
     '_thread_record_mark(2, null())\n    _world_store_i64(\n        global_addr("pcc_exited_thread_count_py")'),
])
def test_changed_read_root_window_rejected(tmp_path, name, old, new):
    for file in source.PINS:
        shutil.copy2(source.ROOT / file, tmp_path / file)
    path = tmp_path / name
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    if name == 'py_file.py' and old == '_FILE_FIRST = 0':
        assert source.translate(tmp_path) != source.translate()
    else:
        with pytest.raises(ValueError):
            source.translate(tmp_path)


def test_independent_file_root_chain(tmp_path):
    certificate = tmp_path / 'file-blocking-roots.cert'
    subprocess.run([sys.executable, '-m', 'pcc.proof', 'export', str(certificate),
                    'pcc/proof/file_blocking_roots.py', 'pcc/proof/file_stream_custody.py'], check=True)
    subprocess.run([sys.executable, '-m', 'pcc.proof.recheck', str(certificate)], check=True)
