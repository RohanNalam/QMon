from verification.base import *
import os
os.environ.setdefault('MPLCONFIGDIR',str(Path('cache/matplotlib').resolve()))
import matplotlib as mpl
mpl.use('Agg')
from matplotlib import pyplot as plt, dates as md
import networkx as nx
from scipy.stats import spearmanr
from PIL import Image
from matplotlib.ticker import MaxNLocator
from matplotlib.colors import LogNorm
from verification import metrics, database, economy

TARGET=Path('output/science')
OUT=TARGET/'figures'
OUT.mkdir(exist_ok=True,parents=True)
DOC=[]
NAVY='#254e72';TEAL='#007565';OCHRE='#a34610';PURPLE='#765398';GRAY='#4d535b'
C=[NAVY,TEAL,OCHRE,PURPLE,GRAY]
mpl.rcParams.update({'font.family':'STIXGeneral','font.size':9.7,'mathtext.fontset':'stix','svg.fonttype':'none',
 'pdf.fonttype':42,'axes.spines.top':False,'axes.spines.right':False,'axes.linewidth':.55,'axes.labelcolor':'#222222',
 'axes.titlesize':11,'axes.titleweight':'bold','axes.titlepad':8,'axes.edgecolor':'#4b5054','xtick.color':'#333333',
 'ytick.color':'#333333','axes.axisbelow':True,'axes.grid':True,'grid.color':'#dde1e5','grid.linewidth':.43,
 'legend.frameon':False,'legend.fontsize':8.4,'xtick.labelsize':8.5,'ytick.labelsize':8.5,'lines.linewidth':1.25,
 'figure.facecolor':'white','axes.facecolor':'white','axes.prop_cycle':mpl.cycler(color=C)})
def panels(names,h=3.0,w=8,vertical=False):
    fig,axes=plt.subplots(len(names) if vertical else 1,1 if vertical else len(names),figsize=(w,h),layout='constrained',squeeze=False)
    for j,ax in enumerate(axes.flat):
        ax.set_title('('+chr(97+j)+')  '+names[j],loc='left')
        ax.grid(axis='x',visible=False)
    return fig,list(axes.flat)
def fmt_time(ax):
    loc=md.AutoDateLocator(minticks=3,maxticks=6)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(md.ConciseDateFormatter(loc))
def finish(fig,key,title,caption,files,period,filters,n,method):
    paths=[]
    for ext in ['pdf','svg','png']:
        p=OUT/(key+'.'+ext)
        fig.savefig(p,dpi=400)
        paths.append(str(p))
    plt.close(fig)
    DOC.append(dict(id=key,title=title,caption=caption,dataset=read('study.lock.json')['design']['dataset'],
                    model_lock=sha('confirmatory.lock.json'),period=period,filters=filters,n=n,method=method,
                    inputs=[str(x) for x in files],outputs=paths))
    print(key,flush=True)
def main():
    check()
    if not (O/'verified.json').exists():
        if not (O/'database.json').exists():database.audit()
        metrics.main()
    assert read(O/'verified.json')['lock']==sha('confirmatory.lock.json')
    economy.audit()
    p=np.load(O/'panel.npy',mmap_mode='r')
    cov=rows(O/'coverage.csv')
    d=np.array([dt.date.fromisoformat(x['day']) for x in cov])
    allperiod='2024-02-08 to 2026-12-16'
    test='2026-07-01 to 2026-12-16'
    study='Positive quotes after catalog, release and rarity screen'
    s=rows(O/'scores.csv')
    s=[r for r in s if r['period']=='test']
    n=[int(next(r['cases'] for r in s if int(r['h'])==h)) for h in H]
    def values(name,k):
        return np.array([float(next(r[k] for r in s if int(r['h'])==h and r['model']==name)) for h in H])
    f,(a,b)=panels(['Historical coverage','Distribution of observed prices'])
    for k,name in [('matched','Catalog matched'),('positive','Usable')]:
        a.plot(d,[int(r[k])/1000 for r in cov],label=name)
    a.set_ylabel('Daily observations (thousands)');a.legend(loc='lower right');a.set_ylim(bottom=0);fmt_time(a)
    valid=p[np.isfinite(p)]
    b.hist(valid,bins=np.geomspace(valid.min(),valid.max(),64),weights=np.full(len(valid),100/len(valid)),color=NAVY)
    b.set_xscale('log');b.set_xlabel('USD per printing (log scale)');b.set_ylabel('Share of positive quotes (%)')
    finish(f,'01_coverage','Coverage and price distribution',
      f'Across {len(p):,} daily archives, 39,930,654 matched quotes yielded {len(valid):,} positive screened observations. Each printing-day contributes once to the log-spaced USD bins. Counts describe this archive without sampling intervals.',
      [O/'panel.npy',O/'coverage.csv','data/history.sqlite'],allperiod,study,len(valid),'Daily counts and empirical log-spaced price bins')
    indices=rows(A/'market_indices.csv')
    geo=np.array([float(r['geometric']) for r in indices]);rw=np.diff(np.log(geo))
    sd=np.lib.stride_tricks.sliding_window_view(rw,30).std(1)
    f,(a,b,c)=panels(['Paired price indices','Daily log return','Rolling 30-day volatility'],5.55,vertical=True)
    a.plot(d,geo,label='Geometric');a.plot(d,[float(r['price_weighted']) for r in indices],'--',label='Price weighted')
    a.legend(loc='upper left',ncol=2);a.set_ylabel('Index (start = 100)')
    b.plot(d[1:],rw*100,lw=.7);b.axhline(0,c=GRAY,lw=.55);b.set_ylabel('Log return × 100')
    c.plot(d[30:],sd*100,color=TEAL);c.set_ylabel('Daily SD × 100')
    for ax in [a,b,c]:fmt_time(ax)
    finish(f,'02_market','Market behavior',
      'Daily paired positive quotes form two rebalanced indices over 1,043 dates. The geometric series supplies 1,042 daily log changes and 1,013 trailing population standard deviations. Volatility measures dispersion, with no annualization or inferential band.',
      [A/'market_indices.csv',O/'panel.npy'],allperiod,study,1043,'Compounded paired returns and rolling population SD')
    f,(a,b)=panels(['Error by horizon','Improvement over persistence'])
    methods=['Persistence','Ridge','OU','XGB','RHM','LightGBM']
    for j,(name,sty) in enumerate(zip(methods,['o-','^--','s:','x-.','+--','d:'])):
        a.plot(range(5),100*values(name,'log_mae'),sty,ms=4,label=name)
        if j:b.plot(range(5),100*values(name,'skill'),sty,ms=4,label=name,color=(C+[NAVY])[j])
    a.set_ylabel('Log MAE × 100');b.set_ylabel('Skill (%)');b.axhline(0,lw=.65,c=GRAY)
    for ax in (a,b):ax.set_xticks(range(5),H);ax.set_xlabel('Calendar days ahead');ax.legend(ncol=2,loc='upper left' if ax==a else 'lower right',fontsize=7.9)
    finish(f,'03_models','Matched model comparison',
      'Mean absolute log errors weight each origin equally. Percent skill divides the error reduction by persistence error. Sample counts at 1, 3, 7, 14 and 30 days are '+', '.join(f'{v:,}' for v in n)+'. Curves overlap. Intervals are in the ranking tables.',
      [O/'scores.csv'],test,'Matched outcomes in each horizon',n,'Equal-date means and relative change')
    path=A/'test_7d.parquet'
    tab=pq.read_table(path,columns=['actual','price','RHM','XGB','lower80','upper80','day','variant'])
    ok=np.isfinite(tab['actual'].to_numpy())
    col=lambda k:tab[k].to_numpy()[ok]
    truth=np.log(col('actual')/col('price'))
    preds=[col('XGB'),col('RHM')]
    f,ax=panels(['Financial XGBoost','Historical RHM'],3.25)
    bounds=(-.06,.06,-.18,.18)
    mask=lambda z:(abs(z)<=.06)&(abs(truth)<=.18)
    data=[]
    for a,z in zip(ax,preds):
        use=mask(z)
        data.append(int(use.sum()))
        h=a.hexbin(z[use],truth[use],extent=bounds,gridsize=(50,40),norm=LogNorm(1,1e6),mincnt=1,cmap='cividis',linewidths=0)
        a.plot([-.06,.06],[-.06,.06],color=OCHRE,ls='--',lw=1)
        a.set(xlim=bounds[:2],ylim=bounds[2:],xlabel='Predicted log change',ylabel='Observed log change')
    f.colorbar(h,ax=ax,label='Cases per hexagon')
    finish(f,'04_density','Seven-day forecasts and outcomes',
      f'Of {n[2]:,} matched seven-day test outcomes, {data[0]:,} and {data[1]:,} fall within the displayed forecast and return bounds. Counts use a common log color scale. The dashed line is perfect agreement. Cropping affects only this descriptive view.',
      [path],test,'Absolute predicted ≤0.06 and observed ≤0.18',data,'Hexagonal counts, common scale')
    f,(a,b)=panels(['Center of signed errors','Absolute error exceedance'])
    for y,name,c,ls in zip([np.zeros_like(truth),*preds],['Persistence','XGB','RHM'],C,['-','--',':']):
        err=y-truth
        a.hist(err,bins=np.linspace(-.1,.1,82),weights=np.full(len(err),100/len(err)),histtype='step',label=name,color=c,ls=ls)
        z=np.sort(abs(err));xs=np.geomspace(.0001,2,160)
        tail=1-np.searchsorted(z,xs,'right')/len(z)
        b.loglog(xs[tail>0],tail[tail>0],label=name,c=c,ls=ls)
    a.set(xlabel='Predicted minus observed log return',ylabel='Share per bin (%)');a.legend()
    b.set(xlabel='Absolute log error threshold',ylabel='Fraction above threshold');b.legend()
    finish(f,'05_residuals','Residual concentration and tails',
      'Seven-day test errors over 2,262,323 cases. The central histogram retains the full denominator and displays ±0.10 log units. The empirical tail uses all cases. No independence or normality assumption is imposed.',
      [path],test,'All seven-day observed endpoints',n[2],'Equal case weight, binned and tail frequencies')
    # One deterministic subgraph with complete training returns. Retain real identifiers.
    candidates=[i for i,v in enumerate(variants) if v['name_key'] in ('charizard','pikachu','mewtwo') and np.isfinite(p[500:693,i]).all() and np.std(p[500:693,i])>0]
    chosen=[];used=set()
    for key in ['charizard','pikachu','mewtwo']:
        pool=[i for i in candidates if variants[i]['name_key']==key]
        for j in sorted(pool,key=lambda i:(-sum(variants[z]['group_id']==variants[i]['group_id'] for z in candidates),i)):
            if variants[j]['product_id'] in used:continue
            used.add(variants[j]['product_id']);chosen.append(j)
            if len(chosen)%4==0:break
    G=nx.Graph();G.add_nodes_from(range(len(chosen)))
    for i,u in enumerate(chosen):
        for j,v in enumerate(chosen[:i]):
            relation='name' if variants[u]['name_key']==variants[v]['name_key'] else 'set' if variants[u]['group_id']==variants[v]['group_id'] else ''
            if relation:G.add_edge(i,j,rel=relation)
    labels={j:str(i) for j,i in enumerate(chosen)}
    f,(a,b)=panels(['Name and expansion links','Daily return correlations'],3.65)
    pos=nx.circular_layout(G)
    for relation,sty,clr in [('name','solid',NAVY),('set','dashed',OCHRE)]:
        nx.draw_networkx_edges(G,pos,edgelist=[(u,v) for u,v,r in G.edges(data='rel') if r==relation],edge_color=clr,style=sty,alpha=.8,width=.85,ax=a)
    nx.draw_networkx_nodes(G,pos,node_color='white',node_size=450,edgecolors=NAVY,linewidths=.7,ax=a)
    nx.draw_networkx_labels(G,pos,labels=labels,font_size=7,font_family='STIXGeneral',ax=a)
    a.margins(.18);a.set_axis_off()
    m=np.corrcoef(np.diff(np.log(p[500:693,chosen]),axis=0).T)
    b.grid(False);im=b.imshow(m,cmap='RdBu_r',vmin=-1,vmax=1)
    b.set_xticks(range(len(chosen)),labels.values(),rotation=90,fontsize=7);b.set_yticks(range(len(chosen)),labels.values(),fontsize=7)
    f.colorbar(im,ax=b,shrink=.8,label='Pearson r')
    write(TARGET/'network_nodes.csv',[variants[i] for i in chosen])
    finish(f,'06_network','A training-period subgraph',
      f'{len(chosen)} product-distinct printings with 192 complete daily log changes ending December 31, 2025. Labels are variant IDs. Solid edges share a normalized name, dashed edges share only an expansion. Cards were chosen for coverage and shared sets, independently of correlation. This example gives no population or causal estimate.',
      [O/'panel.npy',A/'variants.csv'],date(500)+' to 2025-12-31','Up to four per name in three keys, shared set count then ID',len(chosen),'Induced unweighted subgraph and Pearson correlation')
    pairs=rows(A/'paired_7d.csv')[:4]
    f,(a,b)=panels(['14-day blocks','28-day blocks'],2.65)
    for ax,k in zip([a,b],['14','28']):
        u=lambda key:np.array([float(r[key])*1e4 for r in pairs])
        ax.axvline(0,c=GRAY,lw=.8,ls='--')
        ax.errorbar(u('delta'),range(4),xerr=[u('delta')-u('lower'+k),u('upper'+k)-u('delta')],fmt='o',ms=4,capsize=2,color=NAVY)
        ax.set_yticks(range(4),['Graph','Events','Propagation','Both families']);ax.invert_yaxis()
        ax.set(xlim=(-1,.65),xlabel='RHM minus reduced log MAE × 10,000')
    finish(f,'07_ablation','Seven-day component contrasts',
      'Paired daily differences on 162 dates and 2,262,323 common cases. Each row names the removed features. Lines show individual 95% moving-block percentile intervals from 5,000 resamples. Negative values favor historical RHM. All intervals cross zero.',
      [A/'paired_7d.csv',path],test,'Four locked RHM ablations',n[2],'Paired moving-block percentile intervals')

    events=read('events.json')+read('events_final.json')
    kernel=np.arange(-7,15)
    lines=[];touch=[];events_data=[]
    for e in events:
        t=(dt.date.fromisoformat(e['scheduled_release'])-d[0]).days
        if t<7 or t+14>=len(p):continue
        related=np.array([r['name_key'] in [z.casefold() for z in e['entities']] for r in variants])
        window=p[t+kernel]
        ok=related&np.isfinite(window).all(0)
        if not ok.any():continue
        broad=np.log(geo[t+kernel]/geo[t-1])
        excess=np.log(window[:,ok]/p[t-1,ok]).mean(1)-broad
        lines.append(excess*100);touch.append(broad*100)
        events_data.append(dict(event=e['expansion'],day=date(t),printings=int(ok.sum()),relative_7d=excess[14]))
    write(TARGET/'event_windows.csv',events_data)
    f,(a,b)=panels(['Geometric market index','Named printings less market'])
    for ax,arr in zip((a,b),(touch,lines)):
        ax.fill_between(kernel,*np.percentile(arr,[25,75],axis=0),color=NAVY,alpha=.15,label='Middle 50%')
        ax.plot(kernel,np.median(arr,axis=0),label='Median')
        ax.axvline(0,ls='--',c=GRAY,lw=.8);ax.axhline(0,c=GRAY,lw=.6)
        ax.set(xlabel='Days from scheduled release',ylabel='Cumulative log change × 100');ax.legend()
    finish(f,'08_event','Price movements around selected releases',
       f'{len(lines)} release windows and {sum(z["printings"] for z in events_data):,} printing-event pairs with complete day −7 to +14 prices. Changes start from day −1. Name-matched changes are averaged per release before subtracting the market. Shading is between-release interquartile variation. Overlap, event selection and contemporaneous shocks prevent causal interpretation.',
       ['events.json','events_final.json',O/'panel.npy',A/'market_indices.csv'],allperiod,'Complete observed windows with at least one named printing',len(lines),'Equal release weighting, descriptive interquartile envelope')
    f,(a,b)=panels(['Observed interval coverage','Distribution of interval widths'])
    for folder,style,label in [(V,'o--','Validation'),(A,'s-','Held-out')]:
        a.plot(range(5),[100*float(r['coverage']) for r in rows(folder/'calibration.csv')],style,label=label)
    a.axhline(80,c=GRAY,ls=':',label='Nominal');a.legend(loc='lower right');a.set(ylabel='Date-weighted coverage (%)',ylim=(75,83))
    widthrows=[]
    for h in H:
        ta=pq.read_table(A/f'test_{h}d.parquet',columns=['actual','price','upper80','lower80'])
        valid=np.isfinite(ta['actual'].to_numpy())
        wid=ta['price'].to_numpy()[valid]*(np.exp(ta['upper80'].to_numpy()[valid])-np.exp(ta['lower80'].to_numpy()[valid]))
        widthrows.append([*np.quantile(wid,[.5,.95,.99]),wid.max(),int((wid>1e4).sum())])
    old=rows(Path('output/interval_tails.csv'))
    np.testing.assert_allclose(widthrows,[[float(r[k]) for k in ('median','p95','p99','maximum','over_10000')] for r in old])
    for j,lab in enumerate(['Median','95th','99th']):b.plot(range(5),np.array(widthrows)[:,j],['o-','D--','^:'][j],label=lab)
    b.set_yscale('log');b.set_ylabel('Width in USD (log scale)');b.legend()
    for ax in [a,b]:ax.set_xticks(range(5),H);ax.set_xlabel('Calendar days ahead')
    finish(f,'09_calibration','Historical RHM uncertainty',
       f'Date-weighted nominal 80% ranges across five horizons. Validation includes 11,416,442 cases and testing {sum(n):,}, with repeated printings. Dollar width percentiles use pooled test cases. They measure dispersion, not uncertainty in estimated coverage. Extreme widths exceed the 99th percentile.',
       [A/'calibration.csv',V/'calibration.csv',*[A/f'test_{h}d.parquet' for h in H]],'2026-01-01 to 2026-12-16','All available targets by horizon',n,'Coverage and pooled width percentiles')
    curves=rows(O/'equity.csv');sims=rows(O/'simulation.csv')
    f,(a,b)=panels(['Validation','Held-out'])
    for ax,period,begin,end in [(a,'validation','2026-01-01','2026-06-30'),(b,'test','2026-07-01','2026-12-16')]:
        for name,style in zip(['XGB','RHM','OU','Cash'],['--','-',':','-.']):
            flow=[z for z in curves if z['split']==period and z['scenario']=='central' and z['policy']==name]
            xs=[begin]+[z['day'] for z in flow]+[end];ys=[1000]+[float(z['cash']) for z in flow]
            ax.step([dt.date.fromisoformat(t) for t in xs],ys+[ys[-1]],where='post',label=name,ls=style)
        ax.set_ylabel('Cycle-end wealth (USD)');fmt_time(ax);ax.legend(loc='lower left',ncol=2)
    finish(f,'10_economics','Scenario-based settlement wealth',
         'Seven-day rankings under central costs. Cash is marked at completed cycles, starting from $1,000 in each period. Test RHM completed 150 positions over 15 cycles. Flat segments are accounting conventions. No intracycle marks, executable bids or uncertainty bands are implied.',
         [V/'trades.csv',A/'trades.csv',O/'equity.csv'],'2026-01-01 to 2026-12-16','Central costs, four policies',150,'Archived payment and recovery replay')
    f,(a,b)=panels(['Terminal wealth','Filled positions'])
    costs=['low','central','stress']
    for method,style in zip(['XGB','RHM','OU','LightGBM'],['o--','x-','D:','^-.']):
        sub=[next(z for z in sims if z['split']=='test' and z['scenario']==sc and z['policy']==method) for sc in costs]
        a.plot(costs,[float(z['cash']) for z in sub],style,label=method);b.plot(costs,[float(z['positions']) for z in sub],style,label=method)
    a.axhline(1000,c=GRAY,ls='--',lw=.75);a.legend();a.set_ylabel('Terminal balance (USD)');b.set_ylabel('Purchases (copies)')
    for ax in (a,b):ax.set_xlabel('Joint execution scenario')
    finish(f,'11_costs','Cost and liquidity sensitivity',
       'Twelve held-out policy–scenario runs with seven-day signals. Sale fees increase from 5 to 15%, each spread from 1 to 5%, shipping from $1 to $3, exit delays from zero to seven days and required changes from one to eight. Changes in trading opportunities confound fee effects. Deterministic scenarios have no confidence interval.',
       [O/'simulation.csv',A/'trades.csv','confirmatory.lock.json'],test,'Three cost bundles × four policies',12,'Scheduled execution and quote-activity proxy')
    subgroup=[r for r in rows(O/'subgroups.csv') if r['period']=='test' and r['model']=='RHM']
    f,ax=panels(['Price (USD)','Age since set date','Largest rarity groups'],3.7,w=9)
    for axis,factor in zip(ax,['price','age','rarity']):
        rec=[r for r in subgroup if int(r['h'])==7 and r['factor']==factor]
        if factor=='rarity':rec=sorted(rec,key=lambda r:-int(r['cases']))[:7]
        tags=[r['group'] for r in rec]
        ar=np.array([[float(next(r['skill'] for r in subgroup if r['group']==g and r['factor']==factor and int(r['h'])==h))*100 for h in H] for g in tags])
        axis.grid(False)
        im=axis.imshow(ar,aspect='auto',cmap='BrBG',vmin=-6,vmax=6)
        axis.set_xticks(range(5),H);axis.set_xlabel('Days ahead')
        axis.set_yticks(range(len(tags)),tags,fontsize=8)
        for (i,j),value in np.ndenumerate(ar):axis.text(j,i,f'{value:.1f}',ha='center',va='center',fontsize=7.1,color='white' if abs(value)>3.9 else '#111111')
    f.colorbar(im,ax=ax,label='Skill (%)',shrink=.8,extend='both')
    finish(f,'12_subgroups','Performance across printing categories',
       f'RHM skill relative to persistence across {sum(n):,} pooled test pairs over five horizons. Price uses origin USD and age uses catalog publication. Rarities are the seven largest by seven-day sample. Boundaries are lower inclusive. Colors saturate at ±6%, while cells give actual percentages. Descriptive, post-hoc comparisons without multiplicity-adjusted intervals.',
       [O/'subgroups.csv'],test,'Scored cases within each bin',n,'Ratio of case-weighted MAEs in each subgroup')
    for rec in DOC:
        rec['script']='study_visuals/generate.py'
        rec['label']='Experiment A only'
    save(TARGET/'manifest.json',DOC)
    preview=Image.new('RGB',(1500,4*282),'#ddd')
    for j,r in enumerate(DOC):
        with Image.open(r['outputs'][-1]) as img:
            img.thumbnail((498,280));preview.paste(img,((j%3)*500,(j//3)*282))
    preview.save(TARGET/'proof.png')
if __name__=='__main__':main()
