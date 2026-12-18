"""Audit the available metadata only. No price, training or outcome data."""
from collections import Counter
from pathlib import Path
import json
from contextlib import closing
import sqlite3

root=Path(__file__).resolve().parents[1]
def inspect():
    folder=root/'cache/catalog'/(root/'cache/catalog-build.txt').read_text().strip()[:10]
    with closing(sqlite3.connect((root/'data/history.sqlite').as_uri()+'?mode=ro',uri=True)) as db:
        ids={p for p, in db.execute('SELECT product_id FROM cards')}
    counts=Counter()
    checked=set()
    for file in folder.glob('[0-9]*.json'):
        for product in json.loads(file.read_bytes())['results']:
            pid=product['productId']
            if pid in ids and pid not in checked:
                checked.add(pid)
                counts.update({row['name'] for row in product['extendedData'] or [] if row.get('value')})
    assert checked==ids
    print(len(ids),counts.most_common())
if __name__=='__main__':
    inspect()
