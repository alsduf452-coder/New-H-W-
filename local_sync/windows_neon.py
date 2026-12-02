"""Windows per-user credential and startup helpers."""
import os
from pathlib import Path
import subprocess
import winreg
import win32cred
import win32crypt
import time

ROOT = Path(__file__).resolve().parent
TARGET = 'HWExcelNeon/Database'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME = 'HWExcelNeon'

def save_url(url, progress=None):
    report = progress or (lambda message: None)
    # DPAPI defaults to the current user; never use CRYPTPROTECT_LOCAL_MACHINE.
    raw = url.encode('utf-8')
    report('3-1 · Windows 암호화 호출 (CryptProtectData)')
    encrypted = win32crypt.CryptProtectData(raw, 'HWExcelNeon', None, None, None, 1)
    report('3-2 · 복호화 검증 (CryptUnprotectData)')
    if win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1] != raw:
        raise RuntimeError('Credential encryption verification failed')
    temporary = None
    try:
        report('3-3a · 저장 파일명 준비')
        # Use an exclusive normal file open, without tempfile's name generation.
        candidate = ROOT / f'.neon-{os.getpid()}-{time.time_ns()}.tmp'
        report('3-3b · 로컬 파일 열기 (일반 파일 생성)')
        with candidate.open('xb') as file:
            # Only clean up a file that this invocation successfully created.
            temporary = candidate
            report('3-4 · 암호화된 내용 쓰기')
            file.write(encrypted)
            report('3-5 · 쓰기 버퍼 반영')
            file.flush()
            report('3-6 · 디스크 저장 완료 대기 (fsync)')
            os.fsync(file.fileno())
        report('3-7 · 암호화 파일 교체')
        os.replace(temporary, ROOT / 'neon-url.dpapi')
        temporary = None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)

def read_url():
    path = ROOT / 'neon-url.dpapi'
    if path.exists():
        return win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1].decode('utf-8')
    # Preserve compatibility with successful installations of the previous version.
    blob = win32cred.CredRead(TARGET, win32cred.CRED_TYPE_GENERIC, 0)['CredentialBlob']
    return blob.decode('utf-16-le') if isinstance(blob, bytes) else blob

def enable():
    pythonw = ROOT / '.venv' / 'Scripts' / 'pythonw.exe'
    command = subprocess.list2cmdline([str(pythonw), str(ROOT / 'background_neon.py')])
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, command)
    (ROOT / 'stop.flag').unlink(missing_ok=True)
    subprocess.Popen([str(pythonw), str(ROOT / 'background_neon.py')], cwd=ROOT,
                     creationflags=subprocess.CREATE_NO_WINDOW)

def disable():
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        try:
            winreg.DeleteValue(key, RUN_NAME)
        except FileNotFoundError:
            pass
    (ROOT / 'stop.flag').touch()
