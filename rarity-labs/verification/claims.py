"""Quote the immutable preliminary Markdown, with a trace for each claim and table row."""
import re,html
from collections import Counter
from .base import *
from pathlib import Path

T=Path('output/science')
E={}
def register(ids,source,method,caveat='No conflict found within the defined archive.',state='Verified'):
    for i in ids:E[i]=(state,source,method,caveat)
register([1,14,16],'verification/database.py · output/verification/database.json · data/history.sqlite','Compare per-date SQL receipts, all price keys, omissions and separate pilot records. Inspect primary key.','Full available archive. Fewer than three calendar years. Day in source is not guaranteed publication time.')
register([2],'data/final/completed.json','Convert 01:03 UTC on December 18 to New York time.','Draft date is locally consistent. No journal publication is implied.')
register([4,9,88],'study.lock.json · confirmatory.lock.json · extensions/README.md','Compare study questions and stated future tests to the written design.','These are questions or proposals, not evidence of predictive effects.','Partially supported')
register([5,6,61,67,73,85],'output/verification/scores.csv · data/final/paired_7d.csv · confirmatory.lock.json · output/verification/simulation.csv','Paired daily losses, bootstrap, sign enumeration and Holm adjustment in verification/metrics.py. Compare log and USD errors. Check ensemble weights and net cash.','The small difference against persistence is not a benefit over price-only XGBoost. V2 did worse than v1 on the earlier validation period. No causation or proof of equivalence.')
register([8,92,93,94,95,96,97],'verification/literature.md · original publisher and provider URLs there','Check author, topic, publication year and intended use against publisher metadata and abstracts.','Title of the sales study is shortened. Source availability is not independent validation of this experiment.')
register([15,18,20],'cohort.json · quality.py · output/verification/coverage.csv · verification/metrics.py','Inspect product/finish key, release filter, default rarity exclusions and consecutive 31-price mask. Compare all archived forecast IDs to rebuilt keys.','Identity and set dates rely on the later catalog. No point-in-time master, true sale availability or condition.')
register([19],'output/verification/database.json · verification/database.py','Count positive pre-2026 cells and distinct active IDs. Pair observed endpoints at fixed lags. Compute price percentiles.','The unchanged rates apply to paired training quotes, not only forecast-eligible origins. A flat price has no known transaction status.')
register([23,24,26,27,56],'study.lock.json · confirmatory.lock.json · output/verification/fits.csv · verification/metrics.py · data/final/verification.json','Reconstruct the seed-20261217 sample, fit boundaries, date offsets, endpoint membership and hashes. Check all 68 fits and archival label masks.','Hash checks and saved metadata are local, without third-party preregistration or an access log. The test was prequential, with earlier matured targets allowed at later refits.')
register([29,30],'financial.py · verification/economy.py · data/final/market_indices.csv','Independently compound paired log changes and ratios of sums. Inspect feature masking and own-product exclusion.','Dynamic membership favors continuously quoted products. The indices are not tradable baskets.')
register([34,35,36],'research_models.py · financial.py · output/research-status.md','Cross-check matrix(), Fit, estimator objectives, depth, shrinkage, OLS intercept, jump threshold and constrained projection against the formula register.','Reduced-form point rules, not continuous-time likelihood fits. Fitted trees and every monthly coefficient were not retained. No test model was refitted.')
register([38,39],'network.py · output/science/network_nodes.csv','Inspect normalized strings, finite neighbor denominators, exclusion of product siblings and daily within-band seed 97421 shuffle.','No validated species or causal relation. One shuffle is a weak negative control.')
register([41,42],'network.py · events.json · events_final.json · confirmatory.py · verification/literature.md','Check 16 source dates. Confirm notice versus launch mapping, 1–28 day lag, half-life and two applications of the mean neighbor operator.','One release is in 2027, outside the archive. Pitch Black group 24688 is supplied by confirmatory.py. Entity mapping and completeness are unvalidated.')
register([46,47],'research_models.py · run_research.py · confirmatory.lock.json · verification/flat.py','Inspect date weights and constrained objective. Independently reconstruct all five point mixtures on the final snapshot.','The optimizer was not re-run. At seven days the two predictors RHM and XGB_full coincide to floating point precision.')
register([49,50,57,59,64],'output/verification/scores.csv · verification/metrics.py · research_figures.py','Recompute daily average absolute log loss, price levels and skill from saved prediction columns. Compare each series to the original figure source.','Dates are equally weighted for these losses. Other metrics have different weighting. No horizon was reselected in this audit.')
register([52,66,71],'data/final/paired_7d.csv · verification/metrics.py · research_figures.py','Rebuild daily paired differences and wins. Reproduce both 5,000-draw intervals, all sign flips of 14-day blocks and 12-test Holm correction within each split.','Only 12 test blocks, including a partial block. Symmetry and block independence are unproven. Individual intervals are unadjusted.')
register([53,74,75],'research_models.py · data/final/calibration.csv · output/interval_tails.csv · study_visuals/generate.py','Inspect finite-sample rank rule. Compare lower and upper endpoints, pooled width percentiles, counts above $10k and date-weighted coverage. Recompute GBM errors.','Empirical coverage is marginal. Extreme widths and lack of exchangeability preclude interpreting this as conditional confidence.')
register([78,79,80,81,82],'economics.py · confirmatory.lock.json · data/final/trades.csv · output/verification/simulation.csv','Inspect basket ranking and costs. Reprice each executed position against SQLite dates, enforce limits and replay terminal cash, missing exits and cycle drawdown.','Executed records alone cannot demonstrate why a rejected order failed. There are no transaction fills, inventory or liquidity measurements.')
register([87],'data/alternative/2026-12-17.json · data/alternative/daily.sqlite · collect_tone.py','Recount 12 batches, summed scanned documents, distinct match hashes and scored titles. Compare local classifier revision.','Counts are verifiable. Discarded titles prevent independent reclassification from local artifacts. This is a news sample, not collector sentiment.')
register([90],'output/research-status.md · data/final/completed.json · verification/literature.md','Inspect documented model specifications, receipts, URLs and extreme outputs.','Local files can be inspected. No external access history can establish that quotes always remained private.','Partially supported')
TABLES={1:16,2:24,3:57,4:64,5:74,6:80,7:81}

def create():
    check()
    md=Path('QMon-paper.md')
    lines=[l for l in md.read_text(encoding='utf8').splitlines() if l.strip() and not l.startswith('|')]
    assert len(lines)==98
    blocks=[]
    def append(loc,claim,key):
        state,source,method,note=E[key]
        if any(s in claim for s in ['could look','may reflect','can reflect','could hide','can favor','represent possible','approximate shared','limits inference','No public','cannot establish','were not used to select','assume the archive','could introduce','can share','prevent','was available earlier','are assumptions','remain private','no evidence','no persuasive','was far smaller','is too small','insufficient to validate']):
            state='Partially supported'
        if 'We ask three separate' in claim:state='Verified'
        if 'No actual' in claim:state='Verified'
        if 'The other components did not contribute meaningfully' in claim:state='Verified'
        if 'A missing target stays unscored' in claim:state='Verified'
        reproducible=('Interpretation or proposal only' if state!='Verified' else
                 'Source inspection' if key in [8,34,35,36,38,39,41,42,92,93,94,95,96,97] else 'Yes, within stated scope')
        blocks.append(dict(location=loc,claim=claim,classification=state,source=source,calculation=method,reproducibility=reproducible,qualification_and_counterevidence=note))
    page=1
    for i,line in enumerate(lines):
        if line=='---':page+=1;continue
        if i not in E:
            assert line.startswith(('#','![','> Keywords')),line
            continue
        parts=[line] if line.startswith('- ') else re.split(r'(?<=[.?!])\s+(?=[A-Z])',line)
        for j,part in enumerate(parts):
            append(f'p{page} · {i}.{j+1}',part,i)
    for j,b in enumerate(re.findall(r'(?:^\|.*\n)+',md.read_text(encoding='utf8'),flags=re.M),1):
        header,*data=b.strip().splitlines()
        for k,row in enumerate(data[1:],1):append(f'Table {j} row {k}',header+' '+row,TABLES[j])
    with closing_db() as db:
        assert db.execute("SELECT count(*),sum(scanned) FROM batches WHERE stamp LIKE '20261217%'").fetchone()==(12,13316)
        assert db.execute("SELECT count(*) FROM matches WHERE day='2026-12-17'").fetchone()[0]==2
        assert db.execute("SELECT count(score) FROM headline_scores WHERE day='2026-12-17'").fetchone()[0]==2
    write(T/'claims.csv',blocks)
    counts=Counter(r['classification'] for r in blocks)
    summary=', '.join(str(counts[k])+' '+k.lower() for k in ['Verified','Partially supported','Unsupported','Incorrect'])
    txt=['# Preliminary manuscript · claim verification','The audit unit is a sentence, reference entry or table row. Captions are included. Exact table text repeats its header for context. Non-assertive questions and plans are marked partially supported to separate them from empirical findings. Compound passages are read with their original paragraph. The classification counts do not measure scientific validity.','Review totals — '+summary+'.','The original PDF and manuscript remain unchanged. This is a computational cross-check by a new implementation in the same workspace. No independent human review, new external validation, test retraining or model selection was performed.','Manuscript SHA-256 '+sha(md),'PDF SHA-256 '+sha('output/pdf/QMon-research.pdf'),'See [reference review](../../verification/literature.md), [complete model formulas](../research-status.md), [the original visual sources](../../research_figures.py) and [row-by-row CSV](claims.csv).']
    for r in blocks:
        txt.extend(['### '+r['location']+' · '+r['classification'],'> '+r['claim'],'**Source**  '+r['source'],'**Check**  '+r['calculation'],'**Reproducibility**  '+r['reproducibility'],'**Qualification and counterevidence**  '+r['qualification_and_counterevidence']])
    (T/'claims.md').write_text('\n\n'.join(txt),encoding='utf8')
    print(summary)
def closing_db():
    from contextlib import closing
    return closing(sqlite3.connect('file:data/alternative/daily.sqlite?mode=ro',uri=True))
if __name__=='__main__':create()
