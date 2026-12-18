"""Render the archived experiment. No forecasting code imports, database writes or reevaluation."""
from pathlib import Path
import csv
import hashlib
import json
import math
from html import escape as esc
import numpy as np
import pyarrow.parquet as pq

ROOT=Path(__file__).resolve().parent
DEV=ROOT/'data/research/experiments'
FINAL=ROOT/'data/final'
OUT=ROOT/'output'
H=(1,3,7,14,30)
parts=[]
md=[]
nav=[]


def read(p):
    return json.loads(p.read_bytes())


def rows(p):
    with p.open(encoding="utf8") as file:
        return list(csv.DictReader(file))


def section(name):
    anchor='section-'+str(len(nav)+1)
    nav.append(f'<a href="#{anchor}">{esc(name)}</a>')
    parts.append(f'<h2 id="{anchor}">{esc(name)}</h2>')
    md.append("## "+name)


def say(text):
    for s in text.strip().split('\n\n'):
        parts.append('<p>'+esc(s)+'</p>')
        md.append(s)


def table(name,columns,data):
    data=list(data)
    assert data and all(len(row)==len(columns) for row in data),name
    md.append('### '+name)
    def text(row):
        return '| '+' | '.join(str(c).replace('|','\\|') for c in row)+' |'
    md.append('\n'.join(map(text,[columns,['---']*len(columns),*data])))
    parts.append('<h3>'+esc(name)+'</h3><div class="scroll" tabindex="0"><table><thead><tr>'+
                 ''.join('<th>'+esc(c)+'</th>' for c in columns)+'</tr></thead><tbody>')
    for row in data:
        parts.append('<tr>'+''.join('<td>'+esc(str(c))+'</td>' for c in row)+'</tr>')
    parts.append('</tbody></table></div>')


def dec(x):
    x=float(x)
    return f'{x:.7g}' if abs(x)>10000 else f'{x:.8f}'


def pct(x):
    return f'{float(x)*100:.4f}%' if abs(float(x))>1e-14 else '0.0000%'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def sample():
    audit=read(ROOT/'data/history.audit.json')
    q=read(ROOT/'data/history.quality.json')
    assert audit['full_validation_passed'] and q['dates']==audit['checked_dates']==1043
    assert q['matched']+audit['unmatched']==q['source_rows']
    indices=rows(FINAL/'market_indices.csv')
    variants=rows(FINAL/'variants.csv')
    pid=np.array([int(r['product_id']) for r in variants])
    assert all(int(r['variant'])==i for i,r in enumerate(variants))
    table("Archive and cohort",["Measure","Count"],[
        ("Source rows audited",f"{q['source_rows']:,}"),("Catalog-matched archive rows",f"{q['matched']:,}"),
        ("Unmatched rows, separate",f"{audit['unmatched']:,}"),("Matched products",f"{q['unique_cards']:,}"),
        ("Matched product and finish pairs",f"{q['unique_variants']:,}"),
        ("Missing market quotes among matches",f"{q['null_market']:,}"),
        ("Matched positive market prices",f"{q['matched']-q['null_market']-q['zero_market']:,}"),
        ("Rows passing release and cohort screen",f"{q['eligible_rows']:,}"),
        ("Positive observations after screen",f"{sum(int(r['available']) for r in indices):,}"),
        ("Study products in variant map",f"{len(set(pid)):,}"),("Study printings in map",f"{len(pid):,}"),
        ("Duplicate archive keys",q['duplicate_keys']),("Dates audited",q['dates'])])
    say("""All daily archives from February 8, 2024 to December 16, 2026 were accounted for. This covers the available 1,043 days of the requested three years. The pilot snapshot is separate with 455 matched rows. A matched row passes the catalog join even if its market value is missing. Unmatched keys include missing metadata, code cards, group changes and absent products. Archive validation does not authenticate the underlying quotes as sales.

The release and rarity screen in cohort.json excludes common, uncommon, code, standard energy, non-card patterns and other specified groups. Ordinary rare cards require a holo finish. The 2026-12-17 catalog retrospectively supplies names, sets and publication dates. The initial history through December 2025 contains 8,712,072 positive observations on 11,868 products and 13,795 printings. Of consecutive eligible training pairs 68.80% remained unchanged. At seven days 37.76% did.

A training row is an eligible origin, printing and matured target. For each horizon, daily sampling starts at zero-based archive day 60 with seed 20261217. Draw up to 120 eligible printings per day without replacement before filtering for available endpoints. A model fitted at c may see a target only if t+h < c. June 2025 and October 2025 fits serve the weight and calibration windows, respectively. Monthly expanding refits follow. Counts overlap across months and horizons. Never sum them to estimate independent observations.""")
    schedules=[]
    samples=[]
    fits=[]
    for h in H:
        d=read(DEV/f'walk_{h}d.json')
        f=read(FINAL/f'test_{h}d.json')
        assert f['lock']==sha(ROOT/'confirmatory.lock.json')
        fits.append([h,d['folds'][0]['training_rows'],d['tune_n'],d['folds'][1]['training_rows'],d['calibration_n']])
        for r in d['folds']:
            schedules.append([h,r['phase'],r['forecast_from'],r['last_training_target'],r['training_rows'],dec(r['ou_fraction'])])
        for r in f['folds']:
            schedules.append([h,'test',r['start'],r['train_through'],r['training_rows'],'unrecorded'])
        for label,meta,p in [('Validation',d,DEV/f'walk_{h}d.parquet'),('Test',f,FINAL/f'test_{h}d.parquet')]:
            # Count saved sample membership only. No forecasts or losses are recomputed.
            parquet=pq.ParquetFile(p)
            v=set()
            n=0
            for b in parquet.iter_batches(columns=['variant','actual']):
                ids=b.column(0).to_numpy()
                ok=np.isfinite(b.column(1).to_numpy(zero_copy_only=False))
                v.update(np.unique(ids[ok]).tolist())
                n+=int(ok.sum())
            assert n==meta['scored']
            samples.append([label,h,parquet.num_row_groups,f'{n:,}',f'{parquet.metadata.num_rows-n:,}',
                            f'{len(set(pid[list(v)])):,}',f'{len(v):,}'])
    table("Development chronology",['Days','June fit','Weight cases','October fit','Interval cases'],fits)
    table("Saved evaluation samples",['Period','Days ahead','Origins','Scored','Missing target','Products','Printings'],samples)
    say("""Validation covers January 1 to June 30, 2026. The test covers July 1 to December 16, 2026. Each origin requires a continuous 31-day quote history and valid paired market data. All eligible origins are predicted. All methods share the same observed endpoints. Product counts in each row refer to printings with at least one scorable outcome. The final monthly fits use earlier test months only as labels mature. The one-time release followed the scheduled fits.""")
    return schedules


models=[
("Persistence","0","Current quote"),
("SMA7","ln(mean₇(P)/Pₜ)","Seven prices ending today"),
("Drift30","h r₃₀/30","30 daily returns"),
("Market","h β₆₀ M₃₀/30","Peer market log change and slope"),
("Kalman","Lₜ − ln Pₜ. Update L ← L + 0.5(ln P − L)","Initialize at ln Pₜ₋₃₀ and process 30 updates"),
("GBM","h(mean(r) + σ²/2)","30 daily returns, expected-price plug-in"),
("OU","clip(Σg y / max(Σg²,10⁻¹²), 0, 1) g","g = mean₃₀(ln P) − ln Pₜ. Fit per horizon"),
("Jump","h(mean(r J) − Var(r given J=0)/2)","30 days. Variance zero if no non-jumps"),
("Linear","b + aᵀF","Least squares with intercept"),
("Ridge","b + aᵀz(F)","Standardized penalized least squares"),
("AR","b + a r₁","Direct pooled least squares with intercept"),
("Graph","b + aᵀz(G)","Standardized graph-only ridge"),
("LightGBM","Bₗ(F)","Huber boosted trees"),
("XGB","Bₓ(F)","Financial inputs"),
("XGB_graph","Bₓ(F,G)","Peer signals added"),
("XGB_events","Bₓ(F,E)","Direct events added"),
("XGB_direct_graph","Bₓ(F,G,E)","Direct events and peers"),
("XGB_full","Bₓ(F,G,E,D)","Includes two propagation steps"),
("XGB_shuffled","Bₓ(F,N* r₇)","Permuted name signal"),
("XGB_name","Bₓ(F,N r₇)","Actual name signal"),
("XGB_local","Bₓ(F minus market block)","Remove β₆₀, M₇, M₃₀ and excess₇"),
("RHM","A(XGB_full)","All historical inputs"),
("RHM_no_graph","A(XGB_events)","No graph or diffusion"),
("RHM_no_events","A(XGB_graph)","No events or diffusion"),
("RHM_no_spread","A(XGB_direct_graph)","No propagation"),
("RHM_price","A(XGB)","Financial inputs only")]

def methods(plan):
    section('2 · Equations and inputs')
    say("""For a specific printing let Pₜ denote the USD quote on day t, rₖ = ln(Pₜ/Pₜ₋ₖ), r denote a daily log change, and y = ln(Pₜ₊ₕ/Pₜ). Each table equation predicts y. Convert back as P̂ = Pₜ exp(ŷ). Each horizon h is estimated directly. Closed-form rules update from historical inputs at each date without training on future responses.

F contains 21 financial predictors. The first block is ln P, returns over 1, 3, 7, 14, 30 and 90 days, a valid-90-day flag, and 30-day population standard deviation σ of daily log changes. The 90-day return uses zero for an unavailable endpoint with flag off. The next block contains ln(SMA₇/P), ln(EMA₁₄/P) with smoothing 2/15 and reset after a gap, 14-day total positive change divided by total absolute log change (0.5 when flat), ln(P/max₃₀ P), consecutive unchanged age and count of changes in 30 days.

The market block contains β₆₀, M₇, M₃₀ and r₇ − M₇. Mₖ sums k daily equal-weight mean log changes for paired positive printings excluding every finish of the focal product. β uses centered market covariance divided by variance over up to 60 paired days and defaults to zero for a near-zero denominator. The final inputs are the latest jump flag J = 1 when abs(r) > max(3σ, 0.08) and the mean jump flag over 30 observations using that threshold.

Two indices start at 100 and rebalance among positive paired quotes daily. The geometric index multiplies its prior value by exp(mean(r)). The price-weighted index multiplies by ΣPₜ/ΣPₜ₋₁ over that same paired set. They ended at 206.40 and 299.46. Neither models a fixed inventory. The input market block separately removes the focal product.""")
    table("Implemented specifications",["Identifier","Predicted log return","Input or fitting detail"],models)
    say("""Least squares minimizes Σ(y−ŷ)². Ridge adds 0.01 n Σa² with n training rows and an unpenalized intercept. Standardization z uses the current training sample. OU is a constrained projection onto a log-mean gap. GBM, jump and OU are reduced-form point rules. No continuous-time likelihood or simulation paths were estimated.

B(x) = b₀ + η Σₘ Tₘ(x) with 40 depth-four regression trees. Bₓ uses XGBoost 3.2.0, absolute error, histogram splits, b₀ = 0, η = 0.10, minimum child weight 120 and 96 bins. Bₗ uses LightGBM 4.7.0, Huber objective, alpha 0.05, η = 0.07, 12 leaves, minimum 120 samples per leaf, deterministic column-wise construction and library initialization. Both use two workers and seed 20261217. Unspecified settings follow the frozen library defaults. Each tree ablation refits its own learner. The repository retains forecast outputs, recipes and some coefficients. It does not retain every monthly fitted estimator or tree split.""")
    section('3 · Network and event propagation')
    say("""Each node is one product and finish. Nᵢⱼ,t = 1/nᵢ for active finite neighbors j with the same normalized name and a different product ID, otherwise zero. S uses the same rule within an expansion. Counts also exclude all finishes of i’s product. If no neighbor is eligible, the row contributes zero. Names remove selected prefixes and suffixes, owner text and descriptive qualifiers. These are imperfect proxies for Pokémon identity. Repeated trainer names may also match.

G = (S r₇, N r₇, N r₁, ln(1+nᵢ)) with the name count from valid seven-day peers. N* permutes product name keys daily within rarity and the first active finish’s price band (boundaries $1, $5, $25 and $100), seed 97421. This is one randomized control path.

For lag d after an event, k(d) = 2^(-(d−1)/7) for 1 ≤ d ≤ 28 and zero otherwise. The direct inputs E are summed distinct announcement kernels for matched names and release kernels for matched names or sets. Same-day announcements and releases contribute only a release. Let e be their sum, W = (N + S)/2. The two propagation features D = (We, W(We)) use same-date active neighbors. Two steps can return exposure to the original product. The procedure models attention exposure without estimating a causal effect.

The 13 development notices and three later records in events.json and events_final.json contain dated first-party links. They were collected retrospectively. A next-day lag limits same-day leakage but cannot remove editorial selection, retrospective metadata or timestamp uncertainty.""")
    section('4 · Learned weights and ranges')
    say("""A(X) = w₁ Persistence + w₂ Ridge + w₃ OU + w₄ LightGBM + w₅ X. The fitted vector minimizes mean daily mean absolute log loss + 0.0001 Σ(wᵢ−0.2)² on June–September 2025 predictions with targets through September 30. SLSQP starts at uniform weights, enforces wᵢ ≥ 0 and Σwᵢ = 1, tolerance 10⁻¹⁰ and 300 iterations. All RHM ablations share weights. Only the last learner changes.""")
    weights=[]
    for h in H:
        p=plan['parameters'][str(h)]
        assert math.isclose(sum(p['weights']),1) and all(w>=0 for w in p['weights'])
        weights.append([h,*[format(x,'.9g') for x in p['weights']],dec(p['radius'])])
    table('Frozen weights as fractions and calibration multiplier',
          ['Days','Persistence','Ridge','OU','LightGBM','XGB_full','Multiplier'],weights)
    say("""The near-zero weights are numerical residue. At seven days XGB_full accounts for effectively the entire forecast. Comparing the historical RHM with XGB_full cannot demonstrate an ensemble gain. The interval uses s = max(0.01, σ√h) and the ceil(0.8(n+1)) order statistic q of absolute calibration residuals divided by s, capped at rank n. The October–December calibration fit yields endpoints Pₜ exp(ŷ ± q s). Only RHM has these bounds.""")
    table("RHM intervals",['Split','Days','Target','Covered','Log width','USD width'],
          ([name,r['horizon'],pct(r['nominal']),pct(r['coverage']),dec(r['width_log']),dec(r['width_usd'])]
           for name,dir_ in [('Validation',DEV),('Test',FINAL)] for r in rows(dir_/'calibration.csv')))
    table("Post-hoc held-out width diagnostics in USD",['Days','Median','95th pct','99th pct','Maximum','Above $10k'],
          ([r['horizon'],*[dec(r[k]) for k in ['median','p95','p99','maximum']],r['over_10000']]
           for r in rows(OUT/'interval_tails.csv')))
    say("""Coverage and mean width weight dates equally. Width quantiles pool individual scored cases. Nominal coverage near 80% masks exceptionally wide intervals after extreme returns, especially at longer horizons. For 310 seven-day cases the width exceeded $10,000. The uncapped GBM benchmark also produces economically implausible dollar errors. Original values are preserved. Interval coverage for other specifications is unavailable.""")


def results():
    section("5 · Validation and held-out scores")
    say("""Each row uses the same eligible targets within its horizon and period. MAE is the mean of daily mean absolute errors. RMSE is the square root of the mean of daily mean squared errors. USD columns use predicted minus observed prices. Log columns use predicted minus observed log changes. Skill = 1 − log MAE / persistence log MAE. Direction is the case-weighted fraction of matching signs, treating absolute log changes ≤ 10⁻¹² as flat. Moving restricts that denominator to observed changes. sMAPE averages twice the absolute dollar error divided by the sum of predicted and observed prices.

These are the extended experiment’s saved scores. The four original reference methods also have an earlier validation record in data/analysis/metrics.json from a separate implementation. Small floating-point differences may occur. No scoring, refitting or model ranking was run to generate these tables.""")
    datasets=[('Validation',DEV,'validation.csv'),('Held-out',FINAL,'results.csv')]
    for h in (7,1,3,14,30):
        for name,path,file in datasets:
            scores=[r for r in rows(path/file) if int(r['horizon'])==h]
            assert len(scores)==len(models) and {m[0] for m in models}=={r['model'] for r in scores}
            table(f'{name} · {h} day'+('s' if h>1 else ''),
                  ['Method','USD MAE','Log MAE','USD RMSE','Log RMSE','Direction','Moving','Skill','sMAPE'],
                  ([r['model'],*[dec(r[k]) for k in ('usd_mae','log_mae','usd_rmse','log_rmse')],
                    *[pct(r[k]) for k in ('direction','direction_changes','skill','smape')]] for r in scores))
    section("6 · Ablations and significance")
    say("""Each cell below is full-model log MAE minus reduced-model log MAE. Negative means the extra inputs reduced error. The primary contrast removes graph features and both propagation steps, retaining direct events. The price-only ablation also removes direct events. Sentiment was absent from the historical experiment. No valid sentiment contrast exists yet.""")
    for name,path,file in datasets:
        a={(r['model'],int(r['horizon'])):float(r['log_mae']) for r in rows(path/file)}
        pairs=[('RHM',b) for b in ('RHM_no_graph','RHM_no_events','RHM_no_spread','RHM_price','XGB_full')]
        pairs+=[(b,'XGB') for b in ('XGB_local','XGB_name','XGB_shuffled','XGB_graph','XGB_events','XGB_direct_graph','XGB_full')]
        pairs.extend([('XGB_full','XGB_direct_graph'),('XGB_name','XGB_shuffled')])
        table(name+' · descriptive changes',['First minus second',*[f'{h}d' for h in H]],
              ([f'{u} − {v}',*[f'{a[u,h]-a[v,h]:+.9f}' for h in H]] for u,v in pairs))
        stats=rows(path/'paired_7d.csv')
        assert len(stats)==12
        table(name+' · paired seven-day inference',['Contrast','Difference','95% interval, 14d','95% interval, 28d','Wins','Ties','p','Holm p'],
              ([r['model']+' − '+r['reference'],dec(r['delta']),
                *['['+dec(r['lower'+key])+', '+dec(r['upper'+key])+']' for key in ['14','28']],
                r['wins'],r['ties'],dec(r['p_block']),dec(r['p_holm'])] for r in stats))
    say("""Intervals use 5,000 paired moving-block samples of daily differences at each block length, seed 7142026. They are unadjusted percentile intervals. Exact conditional two-sided sign flips act on nonoverlapping 14-day sums including the last partial block. Holm adjustment covers 12 comparisons per period. The limited number of approximately independent, symmetric blocks constrains interpretation. Other horizons and contrasts have descriptive results only.

The test estimate for the graph is −0.000000489, with Holm p = 1.00 and both intervals spanning zero. It helped on 67 of 162 dates. Removing events tied on 131 dates. Price-only XGBoost and RHM each beat persistence on every seven-day date with adjusted p = 0.005859375. Their own dollar MAEs differ by under $0.001. Significance against persistence cannot establish that the graph or blending helped.""")

def economics(plan):
    section('7 · Simulated resale')
    say("""All rules start with $1,000 and rank day-t printings priced $1–$95 with enough changes in the preceding 30 days. The first ten distinct products are fixed before observing t+1. Buy one copy each at P(t+1)(1+spread), subject to available cash and a per-item cap of min($100, starting cycle cash/10). A missing or excessive entry is skipped without replacement. Exit seven days after purchase plus delay. Proceeds are max(0, quote × (1−spread)(1−fee) − shipping). An unavailable exit loses the full cost. The next signal follows 8 + delay days later. Cycle drawdown measures the worst decline from peak cash at exits.

Cash holds funds. Fixed uses seeded random rankings (121726 plus day index). Momentum ranks Drift30. OU, LightGBM, XGB, XGB_full and RHM use predicted log gains. RHM_net requires positive proceeds after modeled costs relative to buying at the current quote plus spread. BuyHold and Immediate use the same seeded initial basket and sell at the last date or after one day plus delay respectively.""")
    table("Cost and activity assumptions",["Scenario","Sale fee","Spread each side","Shipping USD","Extra days","Minimum changes"],
          ([k,pct(f),pct(s),f'{c:.2f}',d,m] for k,(f,s,c,d,m) in plan['simulation'].items()))
    for label,path in [('Validation',DEV),('Held-out',FINAL)]:
        runs=rows(path/'simulation.csv')
        assert len(runs)==33
        table(label+' · all simulation policies',['Costs','Policy','Rounds','Bought','Skipped','Lost exits','End USD','Return','Drawdown'],
              ([*[r[k] for k in ['scenario','policy','rounds','positions','skipped','missing_sales']],
                f"{float(r['terminal_usd']):,.2f}",pct(r['net_return']),pct(r['cycle_drawdown'])] for r in runs))
    say("""Under central test assumptions, RHM bought 150 copies and lost 23.06%. RHM_net took no positions under any test scenario. BuyHold ended at $979.31 under central costs. Low-cost OU ($1,960.69) reversed under central costs ($607.73). Scenarios change both universe and timing. A 7-day forecast drives a later sale than its target. Simulated fills, exits and price changes cannot establish market depth, availability or profits. No order execution is connected.""")


def generate():
    lock=ROOT/'confirmatory.lock.json'
    plan=read(lock)['plan']
    done=read(FINAL/'completed.json')
    assert sha(lock)==done['lock']==read(FINAL/'verification.json')['lock']
    assert done['scores']==sha(FINAL/'results.csv')
    assert plan['validation_scores']==sha(DEV/'validation.csv')
    assert all(sha(ROOT/k)==v for k,v in plan['code'].items())
    title="QMon research status and model reference"
    md.append('# '+title)
    say("""Rarity Labs  /  Experiment A  /  17 December 2026

At seven days, carrying the latest price forward scored 0.04018437 log MAE, price-only XGBoost 0.03938013 and historical RHM 0.03937964. Both learned methods reduced average log error by about 2%. The network contrast is inconclusive. A simulated strategy that repeatedly bought RHM’s top-ranked cards lost $230.61 per initial $1,000 under central assumptions. This is evidence on reference quotes, with no demonstrated trading advantage or incremental benefit from the hybrid.""")
    section("1 · Data and actual samples")
    schedules=sample()
    methods(plan)
    results()
    economics(plan)
    section('8 · Specification review and limitations')
    table('Original research objectives',['Area','What is established','Missing evidence or constraints'],[
      ['Data','All 1,043 dated archives, resumable ingestion, checks and pilot preservation','No earlier coverage, archived daily metadata, condition, grading, authenticated sales or order books'],
      ['Forecast design','Chronological eligibility, target purging, monthly refits, features, two indices, five horizons','Unknown archive publication lags, survivorship, stale quotes, selection and correlated cases'],
      ['Forecast families','Four benchmarks, regression, AR, fixed-gain filter, stochastic rules and boosting','ARIMA, ARIMAX, separate exponential smoothing, GARCH, random forest and optional sequence networks were not evaluated'],
      ['Graph and events','Daily name and set operators, control shuffle, two propagation steps, 16 notices','No verified identity graph, illustrator, generation, rarity edges, return correlation layers or causal impulse estimates'],
      ['Alternative data','First daily GDELT sample with 12 batches and two matching URLs, document tone and two classified headlines','No validated collector sentiment, card-specific demand, historical backdating or sentiment ablations'],
      ['Hybrid','Simplex weights by horizon and empirical ranges','No residual branch, regime-specific weights, true sentiment-augmented RHM, per-segment calibration or 90-day model'],
      ['Inference','Matched forecasts, daily paired blocks and multiplicity correction at seven days','Short test, limited blocks, baseline-only subgroup analysis, no external market replication'],
      ['Economics','66 simulation summaries and transaction logs','No real sale probabilities, time-to-sale, tax, inventory, realized fills, Sharpe study or optimal listing-time validation'],
      ['Reproducibility','Local code and dataset hashes, versions, folds and stored predictions','No external preregistration, original Git commit or complete fitted-model archive'],
      ['Application at review','Stored projections anchored on December 16','No prospective accuracy record, licensed public data distribution, account service, scanner or deployed website']])
    say("""The catalog and event register were assembled retrospectively. Quality counts were available before model scoring. Local locks detect file changes but cannot prove who viewed data. One validation printing accounted for 71.52% of persistence squared dollar error in a post-hoc influence check. The first news sample is too small to support an inference. The classifier was trained on movie reviews. Publication and availability must precede feature use. No current sentiment may be substituted into historical records.

Keep the 2026 test closed to model selection. Use a separate experiment with fresh evaluation dates. Generation time on archived projections can fall after a target date. Such estimates are ineligible for prospective claims.""")
    section('9 · Fit ledger and provenance')
    table('All saved monthly training counts and preliminary fits',['Days ahead','Purpose','First origin','Last training target','Training cases','OU fraction'],schedules)
    say("Test metadata retain sample counts and cutoff dates but omit the OU coefficient. Those values are marked unrecorded. Library versions in the locked manifest apply to all folds. Source paths below are relative to rarity-labs.")
    say("Final lock SHA-256 "+sha(lock)+"\n\nStudy dataset SHA-256 "+read(ROOT/'study.lock.json')['design']['dataset']+
        "\n\nFinal score SHA-256 "+done['scores'])
    say("""The archived verification receipt records 2,370 independently checked quote pairs and reproduction of all daily losses. This report checks file hashes and counts membership using saved variant and availability columns only. It does not evaluate any model.

Sources include data/history.audit.json, data/history.quality.json, data/analysis, data/research/experiments, data/final, confirmatory.lock.json, PROTOCOL.md, output/interval_tails.csv and the code pinned in the lock. Statements reserving the final window in baseline documents record the earlier status.""")
    css="""body{margin:0;background:#f5f7fa;color:#173448;font:16px/1.55 system-ui,sans-serif}main{max-width:1220px;margin:auto;padding:3vw}h1{font:700 2.45em/1.15 Georgia,serif;letter-spacing:-.03em}p{max-width:89ch;overflow-wrap:anywhere}nav{display:flex;flex-wrap:wrap;gap:8px 24px}a,h3{color:#08676b}h2{margin:2em 0 .6em;border-top:1px solid #bbcdd5;padding-top:1em}h3{margin:2em 0 .4em;font-size:1.04em}.scroll{overflow:auto;background:white;margin-bottom:20px;max-height:77vh}table{border-collapse:collapse;width:100%;font-size:13px;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:7px 10px;vertical-align:top}td:first-child,th:first-child{text-align:left;font-weight:600}th{background:#173448;color:white;position:sticky;top:0}tr:nth-child(even){background:#eaf1f4}tr:hover{background:#dcf6ee}@media print{body{background:white;font-size:10pt}.scroll{max-height:none;overflow:visible}table{font-size:8pt}td,th{padding:3px}th{position:static;color:black}tr{break-inside:avoid}h3,h2{break-after:avoid}nav{display:none}@page{size:A4 landscape;margin:13mm}}"""
    html='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+title+'</title><style>'+css+'</style><main><h1>'+title+'</h1><nav>'+''.join(nav)+'</nav>'+''.join(parts)+'</main></html>'
    (OUT/'research-status.html').write_text(html,encoding='utf8')
    (OUT/'research-status.md').write_text('\n\n'.join(md)+'\n',encoding='utf8')
    print('Rendered',len(schedules),'fits and',html.count('<table>'),'tables')


if __name__=='__main__':
    generate()
