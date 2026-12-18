"""Candidate species, illustrator and generation links for study printings (Experiment B input).

Source: TCGdex card database (MIT licence), queried through its public GraphQL endpoint.
Writes CANDIDATES only. v2 reads data/prospective/approved_entities.json, which a person
creates after reviewing the stratified sample. Nothing here touches Experiment A or the
v2 model signature, and no match is inferred from prices.

Usage (from rarity-labs):
  python entities.py fetch     # cache TCGdex pages once (about 25 requests, paced)
  python entities.py match     # build candidates, report and review sample from the cache
"""
from collections import Counter, defaultdict
import csv, datetime as dt, hashlib, json, random, re, sqlite3, sys, time, unicodedata, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'data/prospective/entities'
RAW = OUT/'tcgdex'
ENDPOINT = 'https://api.tcgdex.net/v2/graphql'
PAGE = 1000
# An empty name filter is required: the endpoint rejects an unfiltered cards() query.
QUERY = ('{ cards(filters:{name:""}, pagination:{page:%d,itemsPerPage:%d}) '
         '{ id localId name illustrator dexId rarity set { id name } } }')
# National Pokédex boundaries of each game generation (first species of generations II–IX).
GENERATION_STARTS = [152, 252, 387, 494, 650, 722, 810, 906]


def generation(dex):
    """Generation of a National Pokédex number, 1–9. Meltan/Melmetal (808–809) count as VII."""
    if not isinstance(dex, int) or dex < 1 or dex > 1025:
        return None
    return 1 + sum(dex >= s for s in GENERATION_STARTS)


def norm_name(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().casefold()
    s = re.sub(r'\([^)]*\)|\[[^\]]*\]', ' ', s)                         # "(Secret)", "[Staff]"
    s = re.sub(r'\s+-\s+[a-z]*\d+[a-z0-9]*(/[a-z]*\d+)?\s*$', '', s.strip())  # "Sandile - 216/198"
    s = s.replace('&', ' and ').replace("'s ", 's ')
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', s).split())


def norm_number(s):
    """'008/012' -> '8', 'SWSH013' -> 'SWSH13', 'TG29/TG30' -> 'TG29'."""
    if not s:
        return ''
    head = s.split('/')[0].strip().upper()
    m = re.fullmatch(r'([A-Z-]*?)0*(\d+)([A-Z]*)', head)
    return f'{m[1]}{m[2]}{m[3]}' if m else head


def tokens(s):
    return set(norm_name(s).split())


def fetch():
    """Cache every page of English TCGdex cards with retrieval time and checksum."""
    RAW.mkdir(parents=True, exist_ok=True)
    page = 1
    while True:
        dest = RAW/f'page_{page:03d}.json'
        if not dest.exists():
            body = json.dumps({'query': QUERY % (page, PAGE)}).encode()
            req = urllib.request.Request(ENDPOINT, data=body, headers={
                'Content-Type': 'application/json', 'User-Agent': 'RarityLabsResearch/2.0 (academic study)'})
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read(50_000_000)
            doc = json.loads(raw)
            if 'errors' in doc:
                raise RuntimeError(str(doc['errors'])[:300])
            record = dict(source=ENDPOINT, licence='MIT (tcgdex/cards-database)', page=page,
                          retrieved=dt.datetime.now(dt.timezone.utc).isoformat(),
                          sha256=hashlib.sha256(raw).hexdigest(), cards=doc['data']['cards'])
            dest.write_text(json.dumps(record), encoding='utf8')
            time.sleep(1.0)
        n = len(json.loads(dest.read_text(encoding='utf8'))['cards'])
        print('page', page, n, flush=True)
        if n < PAGE:
            break
        page += 1


def load_tcgdex():
    cards = []
    for p in sorted(RAW.glob('page_*.json')):
        cards += json.loads(p.read_text(encoding='utf8'))['cards']
    if not cards:
        raise SystemExit('No cached TCGdex pages. Run: python entities.py fetch')
    return [c for c in cards if c.get('set')]


def load_study():
    """One record per study product (finishes share a product's identity)."""
    with (ROOT/'data/final/variants.csv').open(encoding='utf8') as f:
        variants = list(csv.DictReader(f))
    pids = sorted({int(v['product_id']) for v in variants})
    db = sqlite3.connect((ROOT/'data/history.sqlite').as_uri()+'?mode=ro', uri=True)
    rows = db.execute(f"""SELECT c.product_id,c.name,c.number,c.group_id,s.name,s.release_date
                          FROM cards c JOIN sets s USING(group_id)
                          WHERE c.product_id IN ({','.join(map(str, pids))})""").fetchall()
    db.close()
    return [dict(product_id=r[0], name=r[1], number=r[2] or '', group_id=r[3], expansion=r[4],
                 year=(r[5] or '')[:4]) for r in rows]


def species_names(cards):
    """Most common single-species card name per Pokédex number, for readable labels."""
    drop = re.compile(r"\b(ex|EX|GX|V|VMAX|VSTAR|V-UNION|BREAK|LV\.X|Prime|LEGEND|Star|δ|◇|Radiant|Shining|Dark|Light|"
                      r"Mega|M|Galarian|Alolan|Hisuian|Paldean|Origin Forme|Single Strike|Rapid Strike|Ancient|Future)\b|"
                      r"^[A-Z][a-z]+'s ")
    seen = defaultdict(Counter)
    for c in cards:
        if c.get('dexId') and len(c['dexId']) == 1:
            base = ' '.join(drop.sub(' ', c['name'].replace('-EX', ' EX').replace('-GX', ' GX')).split())
            if base:
                seen[c['dexId'][0]][base] += 1
    return {d: n.most_common(1)[0][0] for d, n in seen.items()}


def match(study, cards):
    """Two stages. 1) For each TCGplayer group, vote for TCGdex sets using exact
    (number, name) agreements. 2) Within the accepted sets, match each product by number,
    then confirm by name-token overlap. Every outcome is recorded."""
    by_key = defaultdict(list)
    by_set_number = defaultdict(list)
    for c in cards:
        num = norm_number(c['localId'])
        by_key[(num, norm_name(c['name']))].append(c)
        by_set_number[(c['set']['id'], num)].append(c)
    votes = defaultdict(Counter)
    for s in study:
        for c in by_key.get((norm_number(s['number']), norm_name(s['name'])), []):
            votes[s['group_id']][c['set']['id']] += 1
    accepted = {}
    for g, v in votes.items():
        total = sum(v.values())
        accepted[g] = [sid for sid, n in v.most_common() if n >= 3 and n >= .2*total] or \
                      ([v.most_common(1)[0][0]] if v.most_common(1)[0][1] >= 2 else [])
    out = {}
    for s in study:
        sets = accepted.get(s['group_id'], [])
        num = norm_number(s['number'])
        cand = [c for sid in sets for c in by_set_number.get((sid, num), [])]
        mine = tokens(s['name'])
        scored = []
        for c in cand:
            theirs = tokens(c['name'])
            overlap = len(mine & theirs)/max(1, len(mine | theirs))
            scored.append((overlap, c))
        scored.sort(key=lambda x: -x[0])
        rec = dict(name=s['name'], number=s['number'], expansion=s['expansion'], year=s['year'],
                   group_id=s['group_id'], sets=sets)
        def take(c, status, confidence):
            rec.update(status=status, confidence=round(confidence, 3), tcgdex_id=c['id'], tcgdex_name=c['name'],
                       illustrator=c.get('illustrator') or None, dex=sorted(set(c.get('dexId') or [])))
        if scored and not (len(scored) > 1 and scored[0][0] == scored[1][0]) and scored[0][0] >= .5:
            take(scored[0][1], 'matched', scored[0][0])
        else:
            # TCGplayer reprint groups (league, blister, stamped, prize pack) have no TCGdex set.
            # Fall back to an exact (number, name) key that identifies exactly one card anywhere.
            exact = by_key.get((num, norm_name(s['name'])), [])
            if len(exact) == 1:
                take(exact[0], 'matched_reprint', .75)
            elif len(exact) > 1:
                art = {(c.get('illustrator'), tuple(sorted(c.get('dexId') or []))) for c in exact}
                if len(art) == 1:  # several printings of one card: identity is still unique
                    take(exact[0], 'matched_reprint', .7)
                else:
                    rec['status'] = 'ambiguous'
            elif not sets:
                rec['status'] = 'no_set'
            elif not scored:
                rec['status'] = 'missing'
            elif len(scored) > 1 and scored[0][0] == scored[1][0]:
                rec['status'] = 'ambiguous'
            else:
                rec.update(status='name_conflict', tcgdex_id=scored[0][1]['id'], tcgdex_name=scored[0][1]['name'])
        out[s['product_id']] = rec
    return out, accepted


def era(year):
    return '≤2002' if year <= '2002' else '2003–2010' if year <= '2010' else '2011–2016' if year <= '2016' \
        else '2017–2019' if year <= '2019' else '2020–2022' if year <= '2022' else '2023+'


def build():
    cards = load_tcgdex()
    study = load_study()
    links, accepted = match(study, cards)
    names = species_names(cards)
    for rec in links.values():
        if not rec['status'].startswith('matched'):
            continue
        dex = rec['dex']
        rec['species_names'] = [names.get(d, f'#{d}') for d in dex]
        # v2 feature keys are single strings; multi-species cards form their own key here,
        # and the full lists are kept for a Jaccard-weighted layer later.
        rec['species'] = '|'.join(map(str, dex)) if dex else ''
        gens = sorted({generation(d) for d in dex} - {None})
        rec['generation'] = '|'.join(map(str, gens)) if gens else ''
        rec['artist'] = rec.pop('illustrator') or ''
    OUT.mkdir(parents=True, exist_ok=True)
    pages = sorted(RAW.glob('page_*.json'))
    meta = dict(created=dt.datetime.now(dt.timezone.utc).isoformat(), source=ENDPOINT,
                licence='MIT (tcgdex/cards-database)', tcgdex_cards=len(cards),
                page_sha256=[json.loads(p.read_text(encoding='utf8'))['sha256'] for p in pages],
                status='candidate — requires manual review before copying to approved_entities.json',
                set_links={str(k): v for k, v in accepted.items()})
    (OUT/'candidates.json').write_text(json.dumps(dict(meta=meta, products={str(k): v for k, v in links.items()}),
                                                 indent=1, ensure_ascii=False), encoding='utf8')
    # Report by status and era.
    status = Counter(r['status'] for r in links.values())
    by_era = defaultdict(Counter)
    for r in links.values():
        by_era[era(r['year'])][r['status']] += 1
    matched = [r for r in links.values() if r['status'].startswith('matched')]
    have = lambda k: sum(1 for r in matched if r.get(k))
    kinds = ['matched', 'matched_reprint', 'name_conflict', 'ambiguous', 'missing', 'no_set']
    lines = ['# TCGdex entity candidates', '',
             f'Generated {meta["created"][:16]} UTC from {len(cards):,} cached TCGdex cards. '
             f'{len(links):,} study products were checked. These are candidates. '
             'Nothing enters a model until a person reviews review_sample.csv and creates approved_entities.json.', '',
             '| Outcome | Products | Share |', '|---|---:|---:|']
    lines += [f'| {k} | {status[k]:,} | {status[k]/len(links):.1%} |' for k in kinds]
    lines += ['', 'Among matched products:', '',
              f'- with an illustrator: {have("artist"):,} ({have("artist")/max(1,len(matched)):.1%})',
              f'- with at least one Pokédex number: {have("species"):,} ({have("species")/max(1,len(matched)):.1%}); '
              'trainers and energy have none, which is expected',
              f'- with more than one species (tag teams and similar): {sum(1 for r in matched if "|" in r.get("species","")):,}',
              '', '| Era | ' + ' | '.join(kinds) + ' |', '|---|' + '---:|'*len(kinds)]
    for e in sorted(by_era):
        lines.append(f'| {e} | ' + ' | '.join(f'{by_era[e][k]:,}' for k in kinds) + ' |')
    lines += ['', '## Rules', '',
              '- Sets are linked by voting: a TCGdex set is accepted for a TCGplayer group when at least three of the '
              "group's products agree on both normalized collector number and normalized name, and it holds at least 20% "
              'of that group\'s votes. Trainer and Galarian Gallery subsets therefore link to their parent set.',
              '- Products are then matched by collector number inside the accepted sets and confirmed when name tokens '
              'overlap by at least half (Jaccard). Ties are ambiguous. A number match with a different name is a conflict.',
              '- matched_reprint: TCGplayer reprint groups (league, blister, stamped, prize pack) have no TCGdex set. '
              'They are linked only when the exact normalized (number, name) key identifies one card, or several printings '
              'that share one illustrator and species list.',
              '- Generation is the first game generation of each National Pokédex number. It is separate from expansion era.',
              '- Unmatched, conflicting and ambiguous products contribute no edges for these layers.']
    (OUT/'report.md').write_text('\n'.join(lines)+'\n', encoding='utf8')
    # Stratified review sample: up to 25 per era for matched, plus 10 per era of each failure type.
    rng = random.Random(20261218)
    sample = []
    for e in sorted(by_era):
        for kind, k in [('matched', 25), ('matched_reprint', 15), ('name_conflict', 10), ('ambiguous', 5), ('missing', 10)]:
            pool = sorted((pid, r) for pid, r in links.items() if era(r['year']) == e and r['status'] == kind)
            sample += rng.sample(pool, min(k, len(pool)))
    with (OUT/'review_sample.csv').open('w', newline='', encoding='utf8') as f:
        w = csv.writer(f)
        w.writerow(['product_id', 'era', 'status', 'tcgplayer_name', 'number', 'expansion', 'tcgdex_id',
                    'tcgdex_name', 'species', 'artist', 'reviewer_ok (y/n)', 'reviewer_note'])
        for pid, r in sample:
            w.writerow([pid, era(r['year']), r['status'], r['name'], r['number'], r['expansion'], r.get('tcgdex_id', ''),
                        r.get('tcgdex_name', ''), ';'.join(r.get('species_names', [])), r.get('artist', ''), '', ''])
    print('\n'.join(lines[:12]))


if __name__ == '__main__':
    {'fetch': fetch, 'match': build}[sys.argv[1] if len(sys.argv) > 1 else 'match']()
