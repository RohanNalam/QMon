"""Run or resume the full study locally on Windows with a single command."""
import subprocess
import sys
import tempfile
from pathlib import Path
from verify_pilot import verify

def main():
    verify()
    python=sys.executable
    with tempfile.TemporaryDirectory() as tmp:
        marker=Path(tmp)/'done'
        download=subprocess.Popen([python,'-u','download.py'])
        try:
            import time
            while not Path('cache/catalog-build.txt').exists() and download.poll() is None:
                time.sleep(1)
            if not Path('cache/catalog-build.txt').exists():
                raise SystemExit('Catalog incomplete. Check the downloader log.')
            worker=subprocess.Popen([python,'-u','history.py','--follow','--finished',str(marker),*sys.argv[1:]])
            network=download.wait()
            marker.touch()
            build=worker.wait()
        except BaseException:
            if download.poll() is None:
                download.terminate()
            raise
    if build or network:
        subprocess.run([python,'audit_history.py'],check=True)
        raise SystemExit('Partial run. Review the logs and data/history.progress.json, then resume.')
    subprocess.run([python,'quality.py'],check=True)
    subprocess.run([python,'audit_history.py','--full'],check=True)

if __name__=='__main__':
    if Path.cwd().resolve()!=Path(__file__).resolve().parent:
        raise SystemExit('Run from the rarity-labs folder.')
    main()
