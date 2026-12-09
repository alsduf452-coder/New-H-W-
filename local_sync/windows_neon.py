"""Windows per-user credential and startup helpers."""
import os
from pathlib import Path
import subprocess
import winreg
import win32cred
import win32crypt

ROOT = Path(__file__).resolve().parent
TARGET = 'HWExcelNeon/Database'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME = 'HWExcelNeon'
CONFIG_KEY = r'Software\HWExcelNeon'
CONFIG_VALUE = 'DatabaseUrlDPAPI'

def save_url(url, progress=None):
    report = progress or (lambda message: None)
    # DPAPI defaults to the current user; never use CRYPTPROTECT_LOCAL_MACHINE.
    raw = url.encode('utf-8')
    report('3-1 · Windows 암호화 호출 (CryptProtectData)')
    encrypted = win32crypt.CryptProtectData(raw, 'HWExcelNeon', None, None, None, 1)
    report('3-2 · 복호화 검증 (CryptUnprotectData)')
    if win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1] != raw:
        raise RuntimeError('Credential encryption verification failed')
    # Store only user-bound ciphertext; no temporary credential file is needed.
    report('3-3 · 사용자 레지스트리에 암호화 정보 저장')
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CONFIG_KEY) as key:
        winreg.SetValueEx(key, CONFIG_VALUE, 0, winreg.REG_BINARY, encrypted)
    report('3-4 · 저장된 연결정보 읽기 검증')
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CONFIG_KEY) as key:
        saved, kind = winreg.QueryValueEx(key, CONFIG_VALUE)
    if kind != winreg.REG_BINARY or saved != encrypted:
        raise RuntimeError('Credential storage verification failed')
    if win32crypt.CryptUnprotectData(saved, None, None, None, 1)[1] != raw:
        raise RuntimeError('Stored credential decryption verification failed')

def read_url():
    # Only a missing registry value falls back to older installations.
    # Corrupt or inaccessible current credentials must not silently use an old DB.
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CONFIG_KEY) as key:
            encrypted, kind = winreg.QueryValueEx(key, CONFIG_VALUE)
    except FileNotFoundError:
        pass
    else:
        if kind != winreg.REG_BINARY:
            raise RuntimeError('Invalid credential storage type')
        return win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1].decode('utf-8')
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
