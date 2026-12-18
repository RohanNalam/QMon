"""Validate the original database read-only, including both derivative files."""
import contextlib
import io
import json
import sqlite3
import tempfile
from pathlib import Path
import ingest

def verify(folder=Path('.')):
    with contextlib.closing(sqlite3.connect('file:'+(folder/'pilot.sqlite').as_posix()+'?mode=ro', uri=True)) as db:
        if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or db.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('SQLite integrity or foreign key failure')
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)/'check'
            with contextlib.redirect_stdout(io.StringIO()):
                ingest.report(db,out)
            audit=json.loads(out.read_text())
            if audit != json.loads((folder/'pilot.audit.json').read_text()):
                raise ValueError('Audit mismatch')
            ingest.export(db,out)
            if out.read_bytes() != (folder/'pilot.csv').read_bytes():
                raise ValueError('CSV mismatch')
        for day,gid,src,status,count,unmatched,sha in db.execute('SELECT * FROM imports'):
            actual=db.execute('SELECT count(*) FROM prices JOIN cards USING(product_id) WHERE day=? AND group_id=? AND source=?',(day,gid,src)).fetchone()[0]
            if status!='ok' or count!=actual or len(sha)!=64:
                raise ValueError(f'Invalid manifest {day}')
        for row in db.execute('SELECT market,low,mid,high,direct_low FROM prices'):
            for value in row:
                ingest.money(value)
        return audit

if __name__ == '__main__':
    print(verify())


