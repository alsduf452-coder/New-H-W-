"""Install the extracted package into a stable per-user directory."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tkinter as tk
from tkinter import messagebox

def main():
    source = Path(__file__).resolve().parent
    target = Path(os.environ['LOCALAPPDATA']) / 'HWExcelNeon'
    target.mkdir(parents=True, exist_ok=True)
    if source != target:
        shutil.copytree(source, target, dirs_exist_ok=True,
            ignore=shutil.ignore_patterns('.venv', '__pycache__', 'stop.flag', 'background-status.txt', '*.dpapi', '.neon-*.tmp'))
    python = target / '.venv' / 'Scripts' / 'python.exe'
    if not python.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(target / '.venv')], check=True)
    subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(target / 'requirements.txt')], check=True)
    subprocess.Popen([str(python.with_name('pythonw.exe')), str(target / 'setup_gui.py')], cwd=target)

if __name__ == '__main__':
    try:
        main()
    except Exception:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror('설치 실패', 'Python 3.12와 인터넷 연결을 확인하고 압축을 모두 해제한 뒤 다시 실행해주세요.')
        raise SystemExit(1)
