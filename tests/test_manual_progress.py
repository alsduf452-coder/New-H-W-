import hashlib
from types import SimpleNamespace
from test_request_worker import Control,config
import request_worker as worker
from sync_control import SyncControl
from sqlalchemy import create_engine
from classic_cloud.sync_status import render_pc_status

def test_no_parse_if_identical(tmp_path,monkeypatch):
    item=worker.jobs(config(tmp_path))[0]
    monkeypatch.setattr(worker,'resolve_excel',lambda p:p)
    monkeypatch.setattr(worker,'stable_read',lambda p:b'unchanged')
    monkeypatch.setattr(worker,'prepare',lambda *a,**k:1/0)
    repo=SimpleNamespace(local_status=lambda s:dict(file_hash=hashlib.sha256(b'unchanged').hexdigest(),mapping_hash=worker.mapping_digest('hw')))
    assert worker.sync_file(repo,item,'test')==(True,'변경 없음')

def test_progress_and_expiry(tmp_path):
    ctl=SyncControl(create_engine('sqlite://'),initialize=True)
    ctl.request('test')
    assert worker.serve_once(config(tmp_path),None,ctl,lambda *args:(True,'변경 없음'))=='done'
    req=ctl.status()
    assert len(req['files'])==2 and all(r['seconds']>=0 for r in req['files'])
    ctl.request('test')
    ctl.report(req['request_id'],req['files'])
    assert 'files' not in ctl.status()

def test_status_failure_does_not_block(tmp_path):
    ctl=Control(dict(request_id='id'))
    ctl.report=ctl.heartbeat=lambda *args:1/0
    assert worker.serve_once(config(tmp_path),None,ctl,lambda *args:(True,'ok'))=='done'
