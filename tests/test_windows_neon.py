import sys
from pathlib import Path
from uuid import uuid4
import pytest
pytest.importorskip('win32crypt')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local_sync'))
import windows_neon

@pytest.fixture
def isolated_store(tmp_path, monkeypatch):
    key = 'Software\\HWExcelNeonTest_' + uuid4().hex
    monkeypatch.setattr(windows_neon, 'CONFIG_KEY', key)
    monkeypatch.setattr(windows_neon, 'ROOT', tmp_path)
    yield tmp_path
    try:
        windows_neon.winreg.DeleteKey(windows_neon.winreg.HKEY_CURRENT_USER, key)
    except FileNotFoundError:
        pass

def test_registry_round_trip_without_credential_files(isolated_store):
    url = 'postgresql://test:sample-secret@example.neon.tech/test'
    windows_neon.save_url(url)
    assert windows_neon.read_url() == url
    with windows_neon.winreg.OpenKey(windows_neon.winreg.HKEY_CURRENT_USER, windows_neon.CONFIG_KEY) as key:
        encrypted, kind = windows_neon.winreg.QueryValueEx(key, windows_neon.CONFIG_VALUE)
    assert kind == windows_neon.winreg.REG_BINARY
    assert b'sample-secret' not in encrypted
    assert not list(isolated_store.iterdir())

def test_encrypt_failure_preserves_existing_credentials(isolated_store, monkeypatch):
    windows_neon.save_url('original')
    def fail(*args):
        raise RuntimeError('test failure')
    monkeypatch.setattr(windows_neon.win32crypt, 'CryptProtectData', fail)
    with pytest.raises(RuntimeError):
        windows_neon.save_url('replacement')
    assert windows_neon.read_url() == 'original'

def test_legacy_file_remains_readable(isolated_store):
    encrypted = windows_neon.win32crypt.CryptProtectData(b'legacy', 'HWExcelNeon', None, None, None, 1)
    (isolated_store / 'neon-url.dpapi').write_bytes(encrypted)
    assert windows_neon.read_url() == 'legacy'
    windows_neon.save_url('current')
    assert windows_neon.read_url() == 'current'
