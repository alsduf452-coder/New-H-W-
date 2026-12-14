"""Windows-only packaged app readiness check."""
import subprocess, time, urllib.request, sys
import psutil

with subprocess.Popen([sys.argv[1]]) as proc:
    try:
        for _ in range(120):
            if proc.poll() is not None:
                raise RuntimeError('Application exited during startup')
            for child in psutil.Process(proc.pid).children(recursive=True):
                for conn in child.net_connections('tcp'):
                    if conn.status == 'LISTEN':
                        assert conn.laddr.ip == '127.0.0.1'
                        with urllib.request.urlopen(f'http://127.0.0.1:{conn.laddr.port}/_stcore/health',timeout=5) as response:
                            assert response.read() == b'ok'
                        sys.exit(0)
            time.sleep(1)
        raise RuntimeError('Startup failed')
    finally:
        subprocess.run(['taskkill','/PID',str(proc.pid),'/T','/F'])
