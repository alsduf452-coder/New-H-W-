"""Windows per-user credential and startup helpers."""
import os
from pathlib import Path
import subprocess
import winreg
import win32cred

ROOT = Path(__file__).resolve().parent
TARGET = 'HWExcelNeon/Database'
RUN_KEY = r'Software\Microsoft\Windows\CurrentVersion\Run'
RUN_NAME = 'HWExcelNeon'

def save_url(url):
    win32cred.CredWrite({'Type': win32cred.CRED_TYPE_GENERIC, 'TargetName': TARGET,
        'UserName': 'Neon', 'CredentialBlob': url.encode('utf-16-le'),
        'Persist': win32cred.CRED_PERSIST_LOCAL_MACHINE}, 0)

def read_url():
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
