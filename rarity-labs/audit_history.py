"""Read-only coverage and acceptance checks for the historical database."""
import argparse
from collections import Counter
import json
import sqlite3
from pathlib import Path
import ingest
from history import DB, SOURCE, catalog_data
from download import ARCH, CACHE, START, END, digest, utc
from verify_pilot import verify

def audit(full=False):
    db=sqlite3.connect('file:'+DB.as_posix()+'?mode=ro',uri=True,timeout=60)
    db.execute('PRAGMA query_only=ON')
    db.execute('PRAGMA cache_size=-131072')
    db.execute('BEGIN')
    def rows(sql):
        return db.execute(sql).fetchall()
    def one(sql):
        return rows(sql)[0][0]
    days=set(ingest.day_range(START,END))
    archives=dict(rows('SELECT day,sha256 FROM archives'))
    checked={d for d, in rows('SELECT day FROM checked')}
    cached={p.name[7:17] for p in ARCH.glob('prices-*.ppmd.7z')}
    out=dict(as_of=utc(),expected_days=len(days),cached_dates=len(cached&days),
             committed_dates=len(archives),checked_dates=len(checked),
             missing_downloads=sorted(days-cached),missing_commits=sorted(days-archives.keys()),
             unchecked=sorted(archives.keys()-checked),failures=rows('SELECT * FROM failures'),
             catalog=rows('SELECT * FROM catalog_build'),groups=one('SELECT count(*) FROM sets'),
             cards=one('SELECT count(*) FROM cards'),archive_prices=one('SELECT sum(matched) FROM archives'),
             unmatched=one('SELECT sum(unmatched) FROM archives'),
             mean_extraction_seconds=one('SELECT avg(extraction_seconds) FROM archives'),
             status=rows('SELECT source,status,count(*),sum(rows),sum(unmatched) FROM imports GROUP BY source,status'),
             overlapping_daily_keys=one("""SELECT count(*) FROM prices d JOIN historical_prices h USING(day,product_id,printing)
                WHERE d.day='2026-12-16' AND d.source='TCGCSV daily snapshot'"""))
    attempts=Counter()
    receipts={}
    for line in (CACHE/'downloads.jsonl').read_text(encoding='utf8').splitlines():
        if line:
            entry=json.loads(line)
            attempts[str(entry.get('status','error'))]+=1
            if entry.get('status')==200 and entry['url'].endswith('.7z'):
                receipts[Path(entry['url']).name]=entry['sha256']
    out['network_log']=dict(attempts)
    errors=[]
    if days!=checked or days!=archives.keys() or days-cached or out['failures']:
        errors.append('Incomplete window')
    if full:
        verify()
        db.execute('COMMIT')
        db.execute("ATTACH 'file:pilot.sqlite?mode=ro' AS pilot")
        db.execute('BEGIN')
        stamp,sha,groups,cards,excluded=catalog_data()
        if [(stamp,sha)]!=rows('SELECT stamp,sha256 FROM catalog_build'):
            errors.append('Catalog fingerprint mismatch')
        if (sorted(cards)!=rows('SELECT * FROM main.cards ORDER BY product_id')
                or sorted(excluded)!=rows('SELECT * FROM excluded ORDER BY product_id')
                or sorted((g['groupId'],g['name'],g.get('publishedOn')) for g in groups)
                   !=rows('SELECT * FROM main.sets ORDER BY group_id')):
            errors.append('Catalog rows differ from pinned input')
        out['dataset_sha256']=digest(json.dumps([stamp,sha,sorted(archives.items())]).encode())
        out['receipt_count']=len(receipts)
        for day,sha in archives.items():
            path=ARCH/f'prices-{day}.ppmd.7z'
            sidecar=path.with_suffix('.7z.sha256')
            if (not path.exists() or digest(path.read_bytes())!=sha or not sidecar.exists()
                    or sidecar.read_text().strip()!=sha or receipts.get(path.name)!=sha):
                errors.append('Cache checksum mismatch '+day)
        out['integrity']=rows('PRAGMA main.integrity_check')
        out['foreign_keys']=rows('PRAGMA main.foreign_key_check')
        if out['integrity']!=[('ok',)] or out['foreign_keys']:
            errors.append('Database integrity failure')
        out['lost_pilot_rows']=one("""SELECT count(*) FROM pilot.prices p WHERE NOT EXISTS
            (SELECT 1 FROM main.prices q WHERE q.day=p.day AND q.product_id=p.product_id
             AND q.printing=p.printing AND q.source=p.source AND q.market IS p.market
             AND q.low IS p.low AND q.mid IS p.mid AND q.high IS p.high AND q.direct_low IS p.direct_low)""")
        if out['lost_pilot_rows']:
            errors.append('Lost pilot prices')
        actual=rows("""SELECT day,count(*),sum(market IS NULL),sum(market=0),sum(printing='Unknown'),
                     sum(market<0 OR low<0 OR mid<0 OR high<0 OR direct_low<0)
                     FROM historical_prices GROUP BY day""")
        out['market_nulls']=sum(x[2] for x in actual)
        out['market_zeros']=sum(x[3] or 0 for x in actual)
        out['unknown_printings']=sum(x[4] for x in actual)
        if any(x[5] for x in actual):
            errors.append('Negative prices')
        if {x[0]:x[1] for x in actual}!=dict(rows('SELECT day,matched FROM archives')):
            errors.append('Price counts differ from archive manifests')
        if dict(rows('SELECT day,count(*) FROM unmatched GROUP BY day'))!=dict(rows('SELECT day,unmatched FROM archives WHERE unmatched>0')):
            errors.append('Unmatched totals differ')
        out['unmatched_reasons']=rows('SELECT reason,count(*),count(DISTINCT product_id) FROM unmatched_reasons GROUP BY reason')
        out['manifest_errors']=rows("""SELECT a.day FROM archives a LEFT JOIN imports i ON a.day=i.day
           AND i.source='TCGCSV historical archive' GROUP BY a.day
           HAVING sum(i.rows)!=a.matched OR sum(i.unmatched)!=a.unmatched OR
           sum(i.status='ok')!=a.groups OR count(i.group_id)<(SELECT count(*) FROM sets)
           OR sum(i.status='ok' AND length(coalesce(i.sha256,''))!=64)>0""")
        if out['manifest_errors']:
            errors.append('Invalid group manifests')
        out['interior_group_gaps']=rows("""WITH spans AS (
            SELECT group_id,min(day) first_seen,max(day) last_seen FROM imports
            WHERE source='TCGCSV historical archive' AND status='ok' GROUP BY group_id)
            SELECT group_id,count(*),min(day),max(day) FROM imports JOIN spans USING(group_id)
            WHERE status='group_missing' AND day BETWEEN first_seen AND last_seen GROUP BY group_id""")
        out['group_ranges']=rows("""SELECT group_id,name,min(day),max(day),count(day),sum(rows),sum(unmatched)
            FROM sets LEFT JOIN imports USING(group_id)
            WHERE source='TCGCSV historical archive' AND status='ok' GROUP BY group_id ORDER BY group_id""")
        out['research_sample']=rows("""SELECT count(*),count(DISTINCT product_id),count(market)
            FROM research_prices WHERE source='TCGCSV historical archive'""")
        quality_path=DB.with_suffix('.quality.json')
        if not quality_path.exists():
            errors.append('Generate quality.py before the full audit')
        else:
            quality=json.loads(quality_path.read_text(encoding='utf8'))
            out['policy_sha256']=digest(Path('cohort.json').read_bytes())
            out['study_rows']=one('SELECT count(*) FROM study_prices')
            if (quality['policy_sha256']!=out['policy_sha256']
                    or quality['observations_by_day']!={x[0]:x[1] for x in actual}
                    or quality['eligible_rows']!=out['study_rows']
                    or quality['matched']!=out['archive_prices']
                    or quality['source_rows']!=out['archive_prices']+out['unmatched']
                    or quality['unique_variants']!=one('SELECT count(*) FROM card_variants')
                    or quality['null_market']!=out['market_nulls']):
                errors.append('Quality report differs from study data')
        out['database_bytes']=DB.stat().st_size
        out['database_modified_ns']=DB.stat().st_mtime_ns
    db.close()
    out['errors']=errors
    out['full_validation_passed']=full and not errors
    out['completed_at']=utc()
    full_path=DB.with_suffix('.audit.json')
    if not full and not errors and full_path.exists():
        prior=json.loads(full_path.read_text(encoding='utf8'))
        if (prior.get('full_validation_passed') and prior.get('database_modified_ns')==DB.stat().st_mtime_ns
                and prior.get('database_bytes')==DB.stat().st_size
                and prior.get('policy_sha256')==digest(Path('cohort.json').read_bytes())):
            out['full_validation_passed']=True
            out['last_full_audit']=prior['completed_at']
    target=DB.with_suffix('.audit.json' if full else '.progress.json')
    tmp=target.with_suffix('.tmp')
    tmp.write_text(json.dumps(out,indent=2)+'\n',encoding='utf8')
    tmp.replace(target)
    if full:
        audit(False)
    print({k:v for k,v in out.items() if k not in ('missing_downloads','missing_commits','unchecked','group_ranges')})
    return out

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--full',action='store_true')
    args=parser.parse_args()
    if audit(args.full)['errors'] and args.full:
        raise SystemExit(1)
