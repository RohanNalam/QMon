"""Monitor separately launched workers and finalize their audit once complete."""
import sqlite3
import subprocess
import sys
import time
from history import DB
from download import END, START, utc

def main():
    expected=(END-START).days+1
    last=-1
    changed=time.monotonic()
    while True:
        try:
            with sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True,timeout=60) as db:
                days,latest=db.execute('SELECT count(*),max(day) FROM checked').fetchone()
                failures=db.execute('SELECT count(*) FROM failures').fetchone()[0]
            db.close()
        except sqlite3.OperationalError as exc:
            print(utc(),exc,flush=True)
            time.sleep(60)
            continue
        if days!=last:
            last=days
            changed=time.monotonic()
            print(utc(),days,latest,failures,flush=True)
            subprocess.run([sys.executable,'audit_history.py'])
        if days==expected:
            subprocess.run([sys.executable,'quality.py'],check=True)
            subprocess.run([sys.executable,'audit_history.py','--full'],check=True)
            print(utc(),'Full validation passed',flush=True)
            return
        if time.monotonic()-changed>2700:
            raise SystemExit('No committed dates for 45 minutes. Inspect logs and resume.')
        time.sleep(60)

if __name__=='__main__':
    main()
