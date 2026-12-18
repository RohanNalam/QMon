"""Record which study cards have a picture on TCGplayer's image server.

Reads the newest TCGCSV product catalog saved under cache/catalog/<day>/ and writes
data/card_images.json: the product IDs whose catalog entry has a picture at the usual
TCGplayer address. The site shows those pictures straight from TCGplayer, so no image
is copied or stored here. Cards without a picture get none, rather than TCGplayer's
"no image" placeholder.

    .venv\\Scripts\\python.exe card_images.py
"""
from pathlib import Path
import csv
import json
import os
import re

ROOT = Path(__file__).resolve().parent
BASE = 'https://tcgplayer-cdn.tcgplayer.com/product/'
OUT = ROOT/'data/card_images.json'


def newest_catalog(root=ROOT/'cache/catalog'):
    days = sorted(d for d in root.iterdir() if d.is_dir() and re.fullmatch(r'\d{4}-\d{2}-\d{2}', d.name))
    if not days:
        raise SystemExit('No saved catalog under cache/catalog.')
    return days[-1]


def pictured(folder, wanted):
    """Product IDs in `wanted` whose catalog entry has a picture at BASE<id>_200w.jpg."""
    found = set()
    for f in sorted(folder.glob('*.json')):
        for p in json.loads(f.read_text(encoding='utf8')).get('results', []):
            pid = p.get('productId')
            if (isinstance(pid, int) and pid in wanted and (p.get('imageCount') or 0) > 0
                    and p.get('imageUrl') == f'{BASE}{pid}_200w.jpg'):
                found.add(pid)
    return found


def main():
    with open(ROOT/'data/final/variants.csv', encoding='utf8', newline='') as f:
        wanted = {int(r['product_id']) for r in csv.DictReader(f)}
    folder = newest_catalog()
    have = pictured(folder, wanted)
    record = dict(catalog=folder.name, base=BASE, products=len(wanted), with_image=sorted(have))
    tmp = OUT.with_suffix('.tmp')
    tmp.write_text(json.dumps(record, separators=(',', ':')), encoding='utf8')
    os.replace(tmp, OUT)
    print(f'{len(have):,} of {len(wanted):,} study cards have a picture (catalog {folder.name}).')


if __name__ == '__main__':
    main()
