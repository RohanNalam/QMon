"""Generate archive-only diagnostics and a separately versioned cohort screen."""
import bisect
from collections import Counter, defaultdict
import csv
import datetime as dt
import json
from pathlib import Path
import re
import sqlite3
from history import DB
from download import digest, utc

SCHEMA="""
CREATE TABLE IF NOT EXISTS data_sources(
 source TEXT PRIMARY KEY, marketplace TEXT, currency TEXT, price_type TEXT,
 access TEXT, storage TEXT, redistribution TEXT, commercial_use TEXT, documentation TEXT);
CREATE TABLE IF NOT EXISTS card_variants(
 product_id INTEGER REFERENCES cards,printing TEXT,language TEXT,condition TEXT,grade TEXT,
 first_seen TEXT,last_seen TEXT,observations INTEGER,eligible INTEGER,decision TEXT,
 PRIMARY KEY(product_id,printing)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS cohort_version(policy TEXT PRIMARY KEY,generated TEXT,through_day TEXT);
CREATE VIEW IF NOT EXISTS price_history AS
 SELECT p.*,v.language,v.condition,v.grade,d.currency,d.marketplace,d.price_type,
 CASE WHEN s.release_date IS NULL THEN 'release_unknown'
 WHEN p.day<substr(s.release_date,1,10) THEN 'before_set_release'
 ELSE 'on_or_after_set_release' END AS release_status
 FROM prices p JOIN cards c USING(product_id) JOIN sets s USING(group_id)
 LEFT JOIN card_variants v USING(product_id,printing) JOIN data_sources d USING(source);
CREATE VIEW IF NOT EXISTS study_prices AS
 SELECT p.* FROM price_history p JOIN card_variants v USING(product_id,printing)
 WHERE p.source='TCGCSV historical archive' AND v.eligible=1
 AND p.release_status='on_or_after_set_release';
CREATE VIEW IF NOT EXISTS ingestion_runs AS
 SELECT day,sha256,groups,matched,unmatched,committed,extraction_seconds,verified
 FROM archives LEFT JOIN checked USING(day);
"""

def classify(rule,pid,name,rarity,gid,printing):
    override=rule['overrides'].get(f'{pid}|{printing}')
    if override is not None:
        if type(override) is not bool:
            raise ValueError('Cohort overrides must be boolean')
        return int(override),'manual review'
    if gid in rule['exclude_groups']:
        return 0,'excluded group'
    if re.search(rule['standard_energy'],name,re.I) or re.search(rule['exclude_name'],name,re.I):
        return 0,'excluded name'
    if rarity.casefold() in rule['excluded_rarities']:
        return 0,'excluded rarity'
    if rarity.casefold() in rule['require_holo'] and 'holo' not in printing.casefold():
        return 0,'ordinary printing'
    if printing=='Unknown':
        return 0,'unresolved printing'
    return 1,'candidate'

def quality():
    rules=Path('cohort.json').read_bytes()
    config=json.loads(rules)
    db=sqlite3.connect(DB,timeout=120)
    db.execute('PRAGMA foreign_keys=ON')
    db.executescript(SCHEMA)
    meta={pid:(name,r,g,(d or '')[:10]) for pid,name,r,g,d in db.execute(
        'SELECT product_id,c.name,rarity,group_id,release_date FROM cards c JOIN sets USING(group_id)')}
    by_day={}
    by_card=Counter()
    by_set=Counter()
    by_rarity=Counter()
    by_print=Counter()
    distribution=Counter()
    last={}
    variants={}
    unchanged=pairs=early=unknown=eligible=missing=zero=0
    min_price=max_price=None
    bins=[1,5,10,25,50,100,500,1000]
    labels=['under 1','1–<5','5–<10','10–<25','25–<50','50–<100','100–<500','500–<1000','1000+']
    through=db.execute('SELECT max(day) FROM checked').fetchone()[0]
    if not through:
        raise ValueError('No complete archives')
    prev=None
    current=None
    for day,pid,printing,value in db.execute("""SELECT day,product_id,printing,market FROM historical_prices
          WHERE day<=? ORDER BY day,product_id,printing""",(through,)):
        if day!=current:
            current=day
            prev=(dt.date.fromisoformat(day)-dt.timedelta(days=1)).isoformat()
            by_day[day]=0
        name,rarity,gid,release=meta[pid]
        key=(pid,printing)
        if key not in variants:
            decision=classify(config,pid,name,rarity,gid,printing)
            variants[key]=[day,day,0,*decision]
        v=variants[key]
        v[1]=day
        v[2]+=1
        by_day[day]+=1
        by_card[pid]+=1
        by_set[gid]+=1
        by_rarity[rarity]+=1
        by_print[printing]+=1
        if not release:
            unknown+=1
        elif day<release:
            early+=1
        elif v[3]:
            eligible+=1
        if value is None:
            missing+=1
            continue
        if value==0:
            zero+=1
        if min_price is None or value<min_price:
            min_price=value
        if max_price is None or value>max_price:
            max_price=value
        distribution[labels[bisect.bisect_right(bins,value)]]+=1
        if key in last and last[key][0]==prev:
            pairs+=1
            unchanged+=value==last[key][1]
        last[key]=(day,value)
    with db:
        for source in ('TCGCSV historical archive','TCGCSV daily snapshot'):
            db.execute('INSERT OR IGNORE INTO data_sources VALUES(?,?,?,?,?,?,?,?,?)',
                (source,'TCGplayer','USD','market reference','public HTTP','private local cache per provider docs',
                 'not verified','not verified','https://tcgcsv.com/docs'))
        db.executemany("""INSERT INTO card_variants VALUES(?,?,'English',NULL,NULL,?,?,?,?,?)
            ON CONFLICT(product_id,printing) DO UPDATE SET first_seen=excluded.first_seen,
            last_seen=excluded.last_seen,observations=excluded.observations,
            eligible=excluded.eligible,decision=excluded.decision""",
            [(pid,pr,*v) for (pid,pr),v in variants.items()])
        db.execute('INSERT OR REPLACE INTO cohort_version VALUES(?,?,?)',(digest(rules),utc(),through))
    def query(sql):
        return db.execute(sql,(through,)).fetchall()
    rejects=query('SELECT product_id,reason,count(*),min(day),max(day) FROM unmatched_reasons WHERE day<=? GROUP BY product_id,reason')
    counts=query("""SELECT source,count(DISTINCT day),sum(rows),sum(unmatched) FROM imports
       WHERE status='ok' AND (day<=? OR source='TCGCSV daily snapshot') GROUP BY source""")
    duplicate_keys=db.execute("PRAGMA table_info(prices)").fetchall()
    if [x[1] for x in sorted(duplicate_keys,key=lambda x:x[5]) if x[5]]!=['day','product_id','printing','source']:
        raise ValueError('Unexpected uniqueness constraint')
    total=sum(by_day.values())
    if total!=query('SELECT sum(matched) FROM archives WHERE day<=?')[0][0]:
        raise ValueError('Unreconciled observations')
    missing_dates=sorted(set((dt.date(2024,2,8)+dt.timedelta(days=n)).isoformat() for n in range(1043))-set(by_day))
    limits=('Current category 3 metadata can omit delisted products or reflect later edits. '
            'Set dates are proxies for release, not verified card-level dates. Earlier quotes are retained '
            'and excluded from study_prices without inferring presale status. Condition and grade are unknown. '
            'A flat reference quote does not establish whether any transaction occurred.')
    stats=dict(first=min(by_day),last=max(by_day),dates=len(by_day),missing_dates=missing_dates,
        matched=total,source_rows=total+sum(x[2] for x in rejects),unique_cards=len(by_card),
        unique_variants=len(variants),null_market=missing,zero_market=zero,market_range_usd=[min_price,max_price],
        before_set_release=early,unknown_release=unknown,eligible_rows=eligible,policy_sha256=digest(rules),
        duplicate_keys=0,uniqueness='enforced by primary key, conflicting imports rollback',
        adjacent_nonnull_pairs=pairs,unchanged=unchanged,unchanged_fraction=unchanged/pairs if pairs else None,
        market_bins_usd=distribution,observations_by_day=by_day,observations_by_product=by_card,
        observations_by_group=by_set,observations_by_rarity=by_rarity,observations_by_printing=by_print,
        unmatched_id_reason_count_first_last=rejects,source_days_matched_unmatched=counts,limitations=limits)
    db.close()
    DB.with_suffix('.quality.json').write_text(json.dumps(stats,indent=2),encoding='utf8')
    with DB.with_suffix('.variants.csv').open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f)
        w.writerow(['product_id','printing','first','last','observations','candidate','reason'])
        w.writerows((pid,pr,*v) for (pid,pr),v in sorted(variants.items()))
    with DB.with_suffix('.quality.md').open('w',encoding='utf8') as f:
        def line(s=''):
            print(s,file=f)
        line('# Pokémon archive quality report\n')
        line(f"**{len(by_day):,} of 1,043 dates** from {min(by_day)} through {max(by_day)}. "
             f"{len(missing_dates):,} dates missing. The pilot daily snapshot is counted separately.\n")
        line('| Measure | Count |\n|---|---:|')
        for k in ('source_rows','matched','unique_cards','unique_variants','null_market','zero_market',
                  'before_set_release','unknown_release','eligible_rows','duplicate_keys','unchanged','adjacent_nonnull_pairs'):
            line(f"| {k.replace('_',' ')} | {stats[k]:,} |")
        line(f'\n{len(set(x[0] for x in rejects)):,} distinct unmatched IDs. Market range in USD is {min_price} to {max_price}.')
        if pairs:
            line(f'\n{unchanged/pairs:.2%} of adjacent daily pairs with two observed market prices were unchanged.')
        line('\n## Coverage by source\n\n| Source | Dates | Matched | Unmatched |\n|---|---:|---:|---:|')
        for source,n,m,u in counts:
            line(f'| {source} | {n:,} | {m:,} | {u:,} |')
        for title,data in [('Market price in USD',distribution),('Printing',by_print),('Rarity',by_rarity),('Set ID',by_set)]:
            line(f'\n## {title}\n\n| Category | Observations |\n|---|---:|')
            for key,count in data.most_common():
                line(f'| {key} | {count:,} |')
        line('\n## Interpretation\n\n'+limits)
        line('\nSee history.quality.json for daily and product counts, missing dates and unmatched IDs. '
             'See history.variants.csv for the candidate screen before applying the release filter.')
    print('Quality report',through,total,len(variants),'eligible observations',eligible)

if __name__=='__main__':
    quality()
