"""Poll for explicit app requests; read Excel files only after a request."""
import getpass
import json
import os
from pathlib import Path
import re
import time
import requests
from agent import sync_once, check_response, SyncError

ROOT = Path(__file__).resolve().parent

def jobs(config):
    url = config.get('server_url', '')
    from urllib.parse import urlparse
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path not in ('', '/'):
        raise ValueError('Invalid HTTPS server URL')
    result = []
    seen = set()
    for item in config.get('files', []):
        source = item.get('source_id', '')
        path = Path(item.get('path', ''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', source) or source in seen:
            raise ValueError('Invalid or duplicate source ID')
        if not path.is_absolute() or path.suffix.lower() != '.xlsx' or path.name.startswith('~$') or '*' in str(path.parent):
            raise ValueError('Invalid workbook path')
        seen.add(source)
        result.append((item.get('label', source), {'server_url': url.rstrip('/'), 'source_id': source, 'excel_path': path}))
    if not result:
        raise ValueError('No workbook configured')
    return result

def serve_once(config, token, session, sync=sync_once):
    headers = {'Authorization': 'Bearer ' + token}
    response = session.post(config['server_url'].rstrip('/') + '/v1/manual/claim',
        headers=headers, timeout=(10, 60), allow_redirects=False)
    request = check_response(response).get('request')
    if not request:
        return
    messages = []
    failed = False
    for label, job in jobs(config):
        try:
            message = sync(job, token, session)
            failed = failed or '충돌' in message or '설정 필요' in message
            messages.append(label + ': ' + message)
        except (SyncError, OSError, ValueError, KeyError, TypeError) as exc:
            failed = True
            # SyncError messages contain no credentials.
            message = str(exc) if isinstance(exc, SyncError) else '파일 또는 설정 확인 필요'
            messages.append(label + ': ' + message)
    summary = ' / '.join(messages)[:500]
    result = {'request_id': request['request_id'], 'status': 'failed' if failed else 'done', 'summary': summary}
    check_response(session.post(config['server_url'].rstrip('/') + '/v1/manual/result',
        headers=headers, json=result, timeout=(10, 60), allow_redirects=False))
    print(summary, flush=True)

def main():
    config = json.loads((ROOT / 'pc-sync.json').read_text(encoding='utf-8-sig'))
    jobs(config)
    token = os.environ.get('LOCAL_SYNC_TOKEN') or getpass.getpass('Render SYNC_TOKEN (hidden): ')
    if not re.fullmatch(r'[A-Za-z0-9_-]{43,}', token):
        raise ValueError('Invalid sync token')
    print('Waiting for app requests. Keep this window open. Excel is read only when the app requests it.', flush=True)
    with requests.Session() as session:
        while True:
            try:
                serve_once(config, token, session)
            except (requests.RequestException, SyncError, OSError, ValueError, KeyError, TypeError):
                print('Request check failed. Check network/server/token. Retrying in 10 seconds.', flush=True)
            time.sleep(10)

if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Stopped.')
