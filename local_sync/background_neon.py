"""No-console Neon worker; credentials remain in Windows Credential Manager."""
import json
import time
import win32api
import win32event
from sqlalchemy import text
from cloud_store import Repository
from sync_control import SyncControl
from request_worker import jobs, serve_once
from windows_neon import ROOT, read_url

def run():
    mutex = win32event.CreateMutex(None, False, 'Local\\HWExcelNeonWorker')
    if win32api.GetLastError() == 183:
        win32api.CloseHandle(mutex)
        return
    repo = None
    def status(code):
        (ROOT / 'background-status.txt').write_text(time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + code, encoding='utf-8')
    try:
        config = json.loads((ROOT / 'pc-sync.json').read_text(encoding='utf-8-sig'))
        jobs(config)
        while not (ROOT / 'stop.flag').exists():
            try:
                if repo is None:
                    repo = Repository(read_url())
                    with repo.engine.connect() as conn:
                        conn.execute(text('SELECT 1'))
                result = serve_once(config, repo, SyncControl(repo.engine))
                status(result or 'connected_waiting')
            except Exception:
                status('connection_or_sync_error')
                if repo is not None:
                    repo.engine.dispose()
                    repo = None
            for _ in range(30):
                if (ROOT / 'stop.flag').exists():
                    break
                time.sleep(1)
    except Exception:
        status('configuration_error')
    finally:
        if repo is not None:
            repo.engine.dispose()
        win32api.CloseHandle(mutex)

if __name__ == '__main__':
    run()
