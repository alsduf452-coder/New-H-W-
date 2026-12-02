"""PC -> Neon direct sync. No HTTP receiver or Render token."""
import getpass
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
from classic_cloud.excel_prepare import prepare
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
    state, previews, pending = prepare(content, item['source_id'], item['mode'], review=review)
    if (current.get('file_hash') == state['file_hash']
            and current.get('mapping_hash') == state['mapping_hash']
            and current.get('pending_status') != 'conflict'):
        return True, '변경 없음'
    result = repo.ingest_local(item['source_id'], current['revision'],
        {**state, 'filename': selected.name, 'import_method': 'pc-neon-direct', 'imported_by': actor},
        previews, pending)
    if result.get('conflicts'):
        return False, 'Pending 충돌 확인 필요'
    return True, '저장 완료 v' + str(result['revision'])

def serve_once(config, repo, control, sync=sync_file):
    items = jobs(config)
    request = control.claim()
    if not request:
        return None
    messages, failed = [], False
    for item in items:
        try:
            success, message = sync(repo, item, request.get('actor', 'pc-neon-direct'))
            failed = failed or not success
        except (ValidationError, ConflictError, SyncError) as exc:
            failed = True
            message = str(exc)[:180]
        except Exception:
            failed = True
            message = '파일 또는 DB 처리 실패. 기존 데이터와 연결 상태를 확인해주세요.'
        messages.append(item.get('label', item['source_id']) + ': ' + message)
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
            time.sleep(30)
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
