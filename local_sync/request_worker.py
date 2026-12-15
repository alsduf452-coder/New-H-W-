"""PC -> Neon direct sync. No HTTP receiver or Render token."""
import getpass
import hashlib
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import re
import time
import sys
from urllib.parse import urlparse
from sqlalchemy import text
from agent import stable_read, resolve_excel, SyncError
from cloud_store import Repository, ConflictError
from sync_control import SyncControl
from domain import ValidationError
from classic_cloud.excel_prepare import prepare, mapping_digest
from classic_cloud.excel_corrections import load_review

ROOT = Path(__file__).resolve().parent
MODES = {'hw', 'hw86', 'pending_octa', 'pending_cpo', 'process15', 'process45'}

def jobs(config):
    if config.get('transport') != 'neon-direct':
        raise ValueError('Download the latest Neon direct package from the app.')
    result, seen = [], set()
    for item in config.get('files', []):
        source, mode = item.get('source_id', ''), item.get('mode')
        path = Path(item.get('path', ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', source) or source in seen or mode not in MODES:
            raise ValueError('Invalid source configuration')
        if not path.is_absolute() or path.suffix.lower() != '.xlsx' or path.name.startswith('~$') or '*' in str(path.parent):
            raise ValueError('Invalid workbook path')
        seen.add(source)
        result.append({**item, 'path': path})
    if not result:
        raise ValueError('No workbook configured')
    return result

def sync_file(repo, item, actor):
    selected = resolve_excel(item['path'])
    content = stable_read(selected)
    current = repo.local_status(item['source_id'])
    review = load_review(repo.engine, content, item['source_id']) if item['mode'] == 'process45' else None
    if (current.get('file_hash') == hashlib.sha256(content).hexdigest()
            and current.get('mapping_hash') == mapping_digest(item['mode'], review)
            and current.get('pending_status') != 'conflict'):
        return True, '변경 없음'
    state, previews, pending = prepare(content, item['source_id'], item['mode'], review=review)
    result = repo.ingest_local(item['source_id'], current['revision'],
        {**state, 'filename': selected.name, 'import_method': 'pc-neon-direct', 'imported_by': actor},
        previews, pending)
    if result.get('conflicts'):
        return False, 'Pending 충돌 확인 필요'
    return True, '저장 완료 v' + str(result['revision'])

def serve_once(config, repo, control, sync=sync_file):
    items = jobs(config)
    labels = [item.get('label',item['source_id']) for item in items]
    def heartbeat():
        try:
            if time.monotonic() >= getattr(control,'next_beat',0):
                control.heartbeat(labels)
                control.next_beat = time.monotonic()+30
        except Exception:
            pass
    heartbeat()
    request = control.claim()
    if not request:
        return None
    rows = [dict(label=label,status='pending') for label in labels]
    def report():
        try:
            control.report(request['request_id'],rows)
        except Exception:
            pass  # Telemetry must never prevent the actual sync.
    def run_file(i):
        begin = time.monotonic()
        try:
            ok, msg = sync(repo, items[i], request.get('actor','pc-neon-direct'))
        except (ValidationError, ConflictError, SyncError) as exc:
            ok, msg = False, str(exc)[:180]
        except Exception:
            ok, msg = False, '파일 또는 DB 처리 실패'
        return dict(status='done' if ok else 'failed',message=msg,
                    seconds=round(time.monotonic()-begin,1))
    # Limit simultaneous workbook memory and keep progress writes on one thread.
    limit = 2 if sync is sync_file else 1
    with ThreadPoolExecutor(max_workers=limit) as pool:
        active = {}
        queue = iter(range(len(items)))
        while True:
            while len(active)<limit:
                i = next(queue,None)
                if i is None: break
                rows[i].update(status='running',started=time.time())
                active[pool.submit(run_file,i)] = i
            report()
            if not active: break
            future = next(as_completed(active))
            rows[active.pop(future)].update(future.result())
    failed = any(row['status']=='failed' for row in rows)
    messages = [row['label']+': '+row['message'] for row in rows]
    summary = ' / '.join(messages)[:500]
    status = 'failed' if failed else 'done'
    if not control.finish(request['request_id'], status, summary):
        raise RuntimeError('Request completion could not be recorded')
    if sys.stdout is not None:
        print(summary, flush=True)
    return status

def main():
    config = json.loads((ROOT / 'pc-sync.json').read_text(encoding='utf-8-sig'))
    jobs(config)
    url = os.environ.get('NEON_DATABASE_URL') or getpass.getpass('Neon Database URL (hidden): ')
    parsed = urlparse(url)
    if parsed.scheme not in ('postgres', 'postgresql', 'postgresql+psycopg') or not (parsed.hostname or '').endswith('.neon.tech'):
        raise ValueError('A Neon PostgreSQL connection URL is required')
    repo = Repository(url)
    try:
        with repo.engine.connect() as connection:
            connection.execute(text('SELECT 1'))
        control = SyncControl(repo.engine)
        control.status()
        print('Neon connected. Press Data Refresh in the app. Keep this window open; Ctrl+C stops it.', flush=True)
        while True:
            try:
                serve_once(config, repo, control)
            except Exception:
                # Never print exceptions containing a connection URL/password.
                print('Neon request check failed. Check connection and app status.', flush=True)
            time.sleep(5)
    finally:
        repo.engine.dispose()

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Stopped.')
    except Exception:
        print('Startup failed. Check Neon Database URL, network and pc-sync.json. Credentials are not displayed.')
        raise SystemExit(1)
