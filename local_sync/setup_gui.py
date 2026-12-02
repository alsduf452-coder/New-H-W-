"""One-time graphical setup; no shell commands or plaintext credential files."""
import tkinter as tk
from tkinter import messagebox
from urllib.parse import urlparse
from sqlalchemy import text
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
        try:
            url = entry.get().strip()
            if not url:
                url = read_url()
            parsed = urlparse(url)
            if parsed.scheme not in ('postgres', 'postgresql', 'postgresql+psycopg') or not (parsed.hostname or '').endswith('.neon.tech'):
                raise ValueError()
            repo = Repository(url)
            with repo.engine.connect() as conn:
                conn.execute(text('SELECT 1'))
            save_url(url)
            enable()
            entry.delete(0, tk.END)
            messagebox.showinfo('연결 완료', '백그라운드 자동 실행을 등록했습니다.\n이 창을 닫고 앱의 데이터 새로고침을 사용하세요.')
        except Exception:
            messagebox.showerror('연결 실패', 'Neon 전체 접속 주소, 인터넷 및 DB 접근 권한을 확인해주세요.')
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
