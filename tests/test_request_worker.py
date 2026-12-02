import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local_sync'))
from request_worker import jobs, serve_once
from domain import ValidationError

class Control:
    def __init__(self, request):
        self.request = request
        self.results = []
    def claim(self): return self.request
    def finish(self, request_id, status, summary):
        self.results.append((request_id, status, summary))
        return True

def config(tmp_path):
    return {'transport': 'neon-direct', 'files': [
        {'label': 'first', 'source_id': 'first', 'mode': 'hw', 'path': str(tmp_path / 'one.xlsx')},
        {'label': 'second', 'source_id': 'second', 'mode': 'hw', 'path': str(tmp_path / 'two.xlsx')}]}

def test_no_request_never_reads_excel(tmp_path):
    def forbidden(*args): raise AssertionError('Unexpected file read')
    control = Control(None)
    serve_once(config(tmp_path), object(), control, sync=forbidden)
    assert not control.results

def test_failed_file_does_not_prevent_other_files_or_report_success(tmp_path):
    called = []
    def sync(repo, item, actor):
        called.append(item['source_id'])
        if item['source_id'] == 'first':
            raise ValidationError('Invalid workbook')
        return True, 'unchanged'
    control = Control({'request_id': 'a'*32, 'actor': 'admin'})
    assert serve_once(config(tmp_path), object(), control, sync=sync) == 'failed'
    assert called == ['first', 'second']
    assert control.results[0][1] == 'failed'

def test_temporary_excel_is_rejected(tmp_path):
    cfg = config(tmp_path)
    cfg['files'][0]['path'] = str(tmp_path / '~$one.xlsx')
    with pytest.raises(ValueError): jobs(cfg)

def test_old_receiver_config_rejected(tmp_path):
    cfg = config(tmp_path)
    cfg.pop('transport')
    cfg['server_url'] = 'https://old.example.com'
    with pytest.raises(ValueError): jobs(cfg)
