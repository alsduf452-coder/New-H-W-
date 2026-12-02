"""One-time graphical setup; no shell commands or plaintext credential files."""
import tkinter as tk
from tkinter import messagebox
from urllib.parse import urlparse
from sqlalchemy import text
from sqlalchemy.engine import make_url
import re
from cloud_store import Repository
from windows_neon import ROOT, save_url, read_url, enable, disable

def main():
    window = tk.Tk()
    window.title('PC Excel - Neon 연결 설정')
    window.geometry('620x280')
    tk.Label(window, text='최초 한 번 연결하면 Windows 로그인 시 자동 실행됩니다.').pack(pady=12)
    tk.Label(window, text='Neon Database URL (Streamlit Secrets의 database.url)').pack()
    entry = tk.Entry(window, show='*', width=75)
    entry.pack(padx=15, pady=8)
    tk.Label(window, text='주소는 Windows 자격 증명 관리자에 보관합니다.\nPC가 켜져 있고 Q: 드라이브에 접근 가능해야 합니다.').pack()
    def start():
        repo = None
        stage = '주소 확인'
        try:
            url = entry.get().strip()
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
            # Bound connection attempts; preserve the supplied password and query options.
            url = make_url(url).update_query_dict({'connect_timeout': '10'}).render_as_string(hide_password=False)
            repo = Repository(url)
            with repo.engine.connect() as conn:
                conn.execute(text('SELECT 1'))
            stage = 'Windows 자격 증명 저장'
            save_url(url)
            stage = 'Windows 자동 실행 등록'
            enable()
            entry.delete(0, tk.END)
            messagebox.showinfo('연결 완료', '백그라운드 자동 실행을 등록했습니다.\n이 창을 닫고 앱의 데이터 새로고침을 사용하세요.')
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
            elif stage == 'Windows 자격 증명 저장':
                code, hint = 'WINDOWS_CREDENTIAL', 'DB 접속은 성공했지만 Windows 자격 증명 저장에 실패했습니다.'
            elif stage == 'Windows 자동 실행 등록':
                code, hint = 'WINDOWS_STARTUP', 'DB 접속과 자격 증명 저장은 성공했지만 자동 실행 등록에 실패했습니다.'
            # Never display raw exceptions, URLs, hostnames or passwords.
            messagebox.showerror('연결 실패 · 상세 진단',
                f'실패 단계: {stage}\\n진단 코드: {code}\\nSQLSTATE: {sqlstate or "없음"}\\n\\n{hint}\\n\\n이 진단 코드만 알려주세요. DB 주소는 공유하지 마세요.')
        finally:
            if repo is not None:
                repo.engine.dispose()
    def stop():
        disable()
        messagebox.showinfo('중지', '자동 실행을 해제했습니다. 진행 중인 파일 처리가 끝나면 프로그램이 종료됩니다.')
    tk.Button(window, text='연결 확인 · 자동 실행 시작', command=start).pack(pady=10)
    tk.Button(window, text='자동 실행 해제 · 중지', command=stop).pack()
    window.mainloop()

if __name__ == '__main__':
    main()
