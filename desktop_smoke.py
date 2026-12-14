import subprocess, time, tempfile, sys, re
from pathlib import Path
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as d:
    log=Path(d)/'test.log'
    with log.open('wb') as output:
        proc=subprocess.Popen([sys.argv[1],'--browser-test'],stdout=output,stderr=subprocess.STDOUT)
        try:
            for _ in range(90):
                data=log.read_bytes().decode('utf8','replace')
                if proc.poll() is not None:
                    print(re.sub(r'key=\S+', 'key=hidden',data[-1400:]))
                    raise RuntimeError('EXE exited')
                match=re.search(r'TEST_URL=(http://127\.0\.0\.1:\d+/\?key=[\w-]+)',data)
                if match: break
                time.sleep(1)
            else: raise RuntimeError('No local address')
            import urllib.request
            for _ in range(60):
                try:
                    with urllib.request.urlopen(match[1].split('?')[0]+'_stcore/health',timeout=2) as resp:
                        if resp.read()==b'ok': break
                except OSError: pass
                time.sleep(1)
            else: raise RuntimeError('Server unavailable')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(channel='msedge',headless=True)
                page=browser.new_page()
                page.goto(match[1])
                try:
                    page.get_by_text('Q 드라이브 원본 설정',exact=True).first.wait_for(timeout=30000)
                    page.locator('input').nth(6).wait_for(state='attached',timeout=30000)
                    page.get_by_text('최신 Data 새로고침',exact=True).first.wait_for(timeout=30000)
                    assert not page.locator('[data-testid="stException"]').count()
                    print('Desktop browser checks passed')
                except Exception:
                    print(ascii(page.locator('body').inner_text()[:1200]))
                    raise
                finally: browser.close()
        finally:
            if proc.poll() is None: proc.terminate()
            proc.wait(timeout=15)
