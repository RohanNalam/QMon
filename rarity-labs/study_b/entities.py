"""Automatic validation of the TCGdex entity candidates (species, illustrator, generation).

entities.py proposed links from each study product to a TCGdex card. Before any relation layer uses them, this
module checks every candidate against independent evidence in the TCGplayer catalog and keeps only links that
pass. It does not replace the manual review of review_sample.csv and it never writes approved_entities.json,
which feeds the live model; the validated table here is for development experiments only.

Checks, per product:
  name      the TCGdex card name and the TCGplayer product name share their main name tokens
  species   every TCGdex species name appears in the TCGplayer product name (Pokemon cards only)
  number    the collector number matches after removing leading zeros and set totals
  artist    present, and the same artist string is used for that TCGdex card in every product linked to it
  generation  derived from the National Pokedex number with fixed boundaries; checked to be one of 1 to 9
"""
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES = ROOT/'data/prospective/entities/candidates.json'
BOUNDS = [151, 251, 386, 493, 649, 721, 809, 905, 1025]


def tokens(text):
    text = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode().lower()
    text = re.sub(r"[’'`]", '', text)
    return [t for t in re.split(r'[^a-z0-9]+', text) if t]


def number_key(value):
    head = str(value).split('/')[0].strip().upper()
    head = re.sub(r'^([A-Z]*)0+(\d)', r'\1\2', head)
    return head


def generation(dex):
    for g, top in enumerate(BOUNDS, 1):
        if dex <= top:
            return g
    return None


def validate(path=CANDIDATES):
    data = json.loads(Path(path).read_text(encoding='utf8'))['products']
    by_card = defaultdict(set)
    for pid, c in data.items():
        if c.get('tcgdex_id') and c.get('artist'):
            by_card[c['tcgdex_id']].add(c['artist'])
    table, counts = {}, defaultdict(int)
    for pid, c in data.items():
        status = c.get('status')
        counts['products'] += 1
        if status not in ('matched', 'matched_reprint'):
            counts['not linked'] += 1
            continue
        counts['linked'] += 1
        product = set(tokens(c['name']))
        dex_name = [t for t in tokens(c.get('tcgdex_name', '')) if t not in ('ex', 'gx', 'v', 'vmax', 'vstar', 'lv', 'x')]
        ok_name = bool(dex_name) and sum(t in product for t in dex_name) >= max(1, len(dex_name)//2+len(dex_name) % 2)
        species = c.get('species_names') or []
        ok_species = all(set(tokens(s)) <= product for s in species) if species else True
        ok_number = number_key(c.get('number', '')) == number_key(str(c.get('tcgdex_id', '')).rsplit('-', 1)[-1])
        artist = c.get('artist') or ''
        ok_artist = bool(artist) and len(by_card[c['tcgdex_id']]) == 1
        dex = c.get('dex') or []
        gens = sorted({generation(int(d)) for d in dex if 0 < int(d) <= BOUNDS[-1]})
        for name, ok in [('name', ok_name), ('species', ok_species), ('number', ok_number), ('artist', ok_artist)]:
            counts[name+' ok'] += bool(ok)
        keep = ok_name and ok_species
        counts['validated'] += keep
        if keep:
            table[int(pid)] = dict(species='|'.join(sorted(str(d) for d in dex)) if dex and ok_species else '',
                                   artist=artist if ok_artist else '',
                                   generation=str(gens[0]) if len(gens) == 1 else '',
                                   number_checked=ok_number, status=status)
    counts['with species'] = sum(bool(v['species']) for v in table.values())
    counts['with artist'] = sum(bool(v['artist']) for v in table.values())
    counts['with generation'] = sum(bool(v['generation']) for v in table.values())
    return table, dict(counts)


if __name__ == '__main__':
    t, c = validate()
    print(json.dumps(c, indent=1))
