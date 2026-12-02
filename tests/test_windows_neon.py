import sys
from pathlib import Path
import pytest
pytest.importorskip('win32crypt')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'local_sync'))
import windows_neon

def test_dpapi_round_trip_and_no_plaintext(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_neon, 'ROOT', tmp_path)
    url = 'postgresql://test:sample-secret@example.neon.tech/test'
    windows_neon.save_url(url)
    assert windows_neon.read_url() == url
    encrypted = (tmp_path / 'neon-url.dpapi').read_bytes()
    assert b'sample-secret' not in encrypted
    assert not list(tmp_path.glob('.neon-*.tmp'))

def test_encrypt_failure_preserves_existing_file(tmp_path, monkeypatch):
    monkeypatch.setattr(windows_neon, 'ROOT', tmp_path)
    windows_neon.save_url('original')
    original = (tmp_path / 'neon-url.dpapi').read_bytes()
    def fail(*args):
        raise RuntimeError('test failure')
    monkeypatch.setattr(windows_neon.win32crypt, 'CryptProtectData', fail)
    with pytest.raises(RuntimeError):
        windows_neon.save_url('replacement')
    assert (tmp_path / 'neon-url.dpapi').read_bytes() == original
