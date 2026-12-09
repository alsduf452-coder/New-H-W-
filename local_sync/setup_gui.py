"""One-time graphical setup; no shell commands or plaintext credential files."""
import tkinter as tk
from tkinter import messagebox, ttk
from queue import Queue, Empty
import threading
import time
from urllib.parse import urlparse
from sqlalchemy import text
from sqlalchemy.engine import make_url
import re
from cloud_store import Repository
from windows_neon import ROOT, save_url, read_url, enable, disable

def main():
    window = tk.Tk()
    window.title('PC Excel - Neon 연결 설정')
    window.geometry('660x430')
    tk.Label(window, text='최초 한 번 연결하면 Windows 로그인 시 자동 실행됩니다.').pack(pady=12)
    tk.Label(window, text='Neon Database URL (Streamlit Secrets의 database.url)').pack()
    entry = tk.Entry(window, show='*', width=75)
    entry.pack(padx=15, pady=8)
    tk.Label(window, text='주소는 Windows 사용자 계정으로 암호화해 레지스트리에 보관합니다.\nPC가 켜져 있고 Q: 드라이브에 접근 가능해야 합니다.').pack()
    events = Queue()
    running = False
    started = 0.0
    current_stage = '대기'
    progress_text = tk.StringVar(value='연결 시작을 기다리고 있습니다.')
    elapsed_text = tk.StringVar(value='')
    tk.Label(window, textvariable=progress_text, anchor='w').pack(fill='x', padx=20, pady=(15, 5))
    progress = ttk.Progressbar(window, mode='indeterminate')
    progress.pack(fill='x', padx=20)
    tk.Label(window, textvariable=elapsed_text, anchor='w').pack(fill='x', padx=20, pady=5)
    tk.Label(window, text='주소 확인 → DB 접속·테이블 확인 → 암호화 저장 → 자동 실행 등록 → 연결 정리',
             wraplength=610).pack(padx=15, pady=5)

    def work(url):
        repo = None
        stage = '주소 확인'
        events.put(('stage', '1/5 · ' + stage))
        outcome = ('success', '')
        try:
            if not url:
                url = read_url()
            if re.match(r'^url\s*=', url):
                url = url.split('=', 1)[1].strip()
            if len(url) >= 2 and url[0] == url[-1] and url[0] in ('"', "'"):
                url = url[1:-1].strip()
            parsed = urlparse(url)
            if parsed.scheme not in ('postgres', 'postgresql', 'postgresql+psycopg') or not (parsed.hostname or '').endswith('.neon.tech'):
                raise ValueError()
            stage = 'Neon DB 접속 및 테이블 권한 확인'
            events.put(('stage', '2/5 · ' + stage))
            # Bound connection attempts; preserve the supplied password and query options.
            url = make_url(url).update_query_dict({'connect_timeout': '10'}).render_as_string(hide_password=False)
            repo = Repository(url)
            with repo.engine.connect() as conn:
                conn.execute(text('SELECT 1'))
            stage = 'Windows 암호화 연결정보 저장'
            events.put(('stage', '3/5 · ' + stage))
            def credential_progress(message):
                nonlocal stage
                stage = 'Windows 암호화 연결정보 저장 / ' + message
                events.put(('stage', message))
            save_url(url, progress=credential_progress)
            stage = 'Windows 자동 실행 등록'
            events.put(('stage', '4/5 · ' + stage))
            enable()

        except Exception as exc:
            original = getattr(exc, 'orig', exc)
            sqlstate = getattr(original, 'sqlstate', None)
            sqlstate = sqlstate if isinstance(sqlstate, str) and re.fullmatch(r'[A-Z0-9]{5}', sqlstate) else ''
            detail = str(original).lower()
            hint = '주소 형식과 입력 범위를 확인해주세요.'
            code = 'URL_FORMAT'
            if stage.startswith('Neon'):
                code = 'DB_CONNECTION'
                hint = 'PC의 DB 접속 경로 또는 연결 설정을 확인해야 합니다.'
                if sqlstate in ('28P01', '28000') or 'password authentication failed' in detail:
                    code, hint = 'DB_AUTH', 'Neon 사용자명·비밀번호가 일치하지 않습니다. 현재 연결 주소를 다시 확인해주세요.'
                elif sqlstate == '42501':
                    code, hint = 'DB_PERMISSION', 'DB 연결 계정에 테이블 조회·저장 또는 생성 권한이 없습니다.'
                elif 'translate host name' in detail or 'name or service not known' in detail or 'getaddrinfo' in detail:
                    code, hint = 'DB_DNS', 'PC에서 DB 호스트를 찾지 못했습니다. 주소와 사내 DNS 설정을 확인해주세요.'
                elif 'timeout' in detail or 'timed out' in detail:
                    code, hint = 'DB_TIMEOUT', 'DB 연결 시간이 초과됐습니다. 사내망의 DB 접속 허용 여부를 확인해주세요.'
                elif 'ssl' in detail or 'certificate' in detail:
                    code, hint = 'DB_TLS', '암호화 연결 확인에 실패했습니다. SSL 설정과 사내 네트워크를 확인해주세요.'
                elif 'invalid dsn' in detail or 'invalid connection option' in detail:
                    code, hint = 'DB_OPTIONS', '접속 주소의 옵션 형식이 올바르지 않습니다.'
            elif stage.startswith('Windows 암호화 연결정보 저장'):
                code, hint = 'WINDOWS_DPAPI', 'DB 접속은 성공했지만 Windows 암호화 연결정보 저장에 실패했습니다.'
            elif stage == 'Windows 자동 실행 등록':
                code, hint = 'WINDOWS_STARTUP', 'DB 접속과 암호화 저장은 성공했지만 자동 실행 등록에 실패했습니다.'
            winerror = getattr(original, 'winerror', None)
            if not isinstance(winerror, int) and getattr(original, 'args', ()) and isinstance(original.args[0], int):
                winerror = original.args[0]
            winerror = str(winerror) if isinstance(winerror, int) else '없음'
            # Never display raw exceptions, URLs, hostnames or passwords.
            outcome = ('error',
                f'실패 단계: {stage}\n진단 코드: {code}\nSQLSTATE: {sqlstate or "없음"}\nWindows 오류 번호: {winerror}\n\n{hint}\n\n이 진단 코드만 알려주세요. DB 주소는 공유하지 마세요.')
        finally:
            events.put(('stage', '5/5 · 연결 정리'))
            try:
                if repo is not None:
                    repo.engine.dispose()
            except Exception:
                if outcome[0] == 'success':
                    outcome = ('error', '연결 정리 단계에서 오류가 발생했습니다. 자동 실행 등록은 완료됐을 수 있습니다.')
            events.put(outcome)

    def poll():
        nonlocal running, current_stage
        try:
            while True:
                kind, message = events.get_nowait()
                if kind == 'stage':
                    current_stage = message
                    progress_text.set(message)
                else:
                    running = False
                    progress.stop()
                    start_button.config(state=tk.NORMAL)
                    stop_button.config(state=tk.NORMAL)
                    entry.config(state=tk.NORMAL)
                    if kind == 'success':
                        entry.delete(0, tk.END)
                        progress_text.set('완료 · 백그라운드 자동 실행 등록')
                        messagebox.showinfo('연결 완료', '백그라운드 자동 실행을 등록했습니다.\n이 창을 닫고 앱의 데이터 새로고침을 사용하세요.')
                    else:
                        progress_text.set('실패 · 상세 진단을 확인해주세요.')
                        messagebox.showerror('연결 실패 · 상세 진단', message)
        except Empty:
            pass
        if running:
            seconds = int(time.monotonic() - started)
            elapsed_text.set(f'전체 경과 시간: {seconds // 60}분 {seconds % 60}초 · 진행 중')
            window.after(150, poll)
        else:
            seconds = int(time.monotonic() - started)
            elapsed_text.set(f'전체 경과 시간: {seconds // 60}분 {seconds % 60}초')

    def start():
        nonlocal running, started
        if running:
            return
        url = entry.get().strip()
        running = True
        started = time.monotonic()
        start_button.config(state=tk.DISABLED)
        stop_button.config(state=tk.DISABLED)
        entry.config(state=tk.DISABLED)
        progress.start(12)
        threading.Thread(target=work, args=(url,), daemon=True).start()
        window.after(0, poll)

    def stop():
        disable()
        messagebox.showinfo('중지', '자동 실행을 해제했습니다. 진행 중인 파일 처리가 끝나면 프로그램이 종료됩니다.')
    start_button = tk.Button(window, text='연결 확인 · 자동 실행 시작', command=start)
    start_button.pack(pady=10)
    stop_button = tk.Button(window, text='자동 실행 해제 · 중지', command=stop)
    stop_button.pack()
    window.mainloop()

if __name__ == '__main__':
    main()
