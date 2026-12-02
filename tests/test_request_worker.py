import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local_sync'))
from request_worker import jobs, serve_once
from agent import SyncError

class Reply:
    status_code = 200
    def __init__(self, data): self.data = data
    def json(self): return self.data

class Session:
    def __init__(self, request):
        self.request = request
        self.results = []
    def post(self, url, **kwargs):
        if url.endswith('/claim'):
            return Reply({'request': self.request})
        self.results.append(kwargs['json'])
        return Reply({'ok': True})

def config(tmp_path):
    return {'server_url': 'https://sync.example.com', 'files': [
        {'label': 'first', 'source_id': 'first', 'path': str(tmp_path / 'one.xlsx')},
        {'label': 'second', 'source_id': 'second', 'path': str(tmp_path / 'two.xlsx')}]}

def test_no_request_never_reads_excel(tmp_path):
    def forbidden(*args): raise AssertionError('Unexpected file read')
    session = Session(None)
    serve_once(config(tmp_path), 'x'*43, session, sync=forbidden)
    assert not session.results

def test_partial_failure_is_not_success_and_other_files_continue(tmp_path):
    called = []
    def sync(job, token, session):
        called.append(job['source_id'])
        if job['source_id'] == 'first':
            raise SyncError('Invalid workbook')
        return '변경 없음'
    session = Session({'request_id': 'a'*32})
    serve_once(config(tmp_path), 'x'*43, session, sync=sync)
    assert called == ['first', 'second']
    assert session.results[0]['status'] == 'failed'

def test_temporary_excel_is_rejected(tmp_path):
    cfg = config(tmp_path)
    cfg['files'][0]['path'] = str(tmp_path / '~$one.xlsx')
    with pytest.raises(ValueError):
        jobs(cfg)
